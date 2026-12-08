"""Lista produktów katalogu (produkty główne): wyszukiwanie, filtry, sortowanie i strony (Rails: ProductSearch).

FILTERS opisują też pola formularza - frontend rysuje je i chipy ze `schema`. Typy:
  text        - parametr `key`, „zawiera”
  select      - parametr `key`, wartość z `options`
  range       - parametry `key_min` / `key_max`, liczby całkowite
  money_range - parametry `key_min` / `key_max`, kwoty („99,90”) w groszach

Produkt wariantowy pasuje, gdy pasuje on albo którykolwiek wariant; stan i cena liczone są dla całej rodziny.
"""

import math
import re
from dataclasses import dataclass, field

from django.db.models import F, Func, IntegerField, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce, Lower

from .models import Price, Product, StockItem
from .money import format_money_input, parse_money


@dataclass(frozen=True)
class Filter:
    key: str
    label: str
    type: str
    options: dict = field(default_factory=dict)
    unit: str | None = None

    @property
    def is_range(self):
        return self.type in ("range", "money_range")

    @property
    def params(self):
        return [f"{self.key}_min", f"{self.key}_max"] if self.is_range else [self.key]

    def schema(self, currency):
        result = {"key": self.key, "label": self.label, "type": self.type, "params": self.params}
        if self.options:
            result["options"] = [{"value": v, "label": label} for v, label in self.options.items()]
        if self.unit:
            result["unit"] = currency if self.unit == "currency" else self.unit
        return result


FILTERS = [
    Filter("sku", "SKU", "text"),
    Filter("ean", "EAN", "text"),
    Filter("price", "Cena", "money_range", unit="currency"),
    Filter("stock", "Stan", "range", unit="szt."),
    Filter("status", "Status", "select", options=dict(Product.Status.choices)),
    Filter("kind", "Typ", "select", options={"simple": "Prosty", "variants": "Z wariantami"}),
]

SORT_COLUMNS = {
    "id": F("id"),
    "name": Lower("name"),
    "sku": F("sku"),
    "price": F("min_price"),
    "stock": F("stock_value"),
    "created_at": F("created_at"),
}
PER_PAGE = [25, 50, 100]
DEFAULT_PER = 50


def _family(outer="pk"):
    """Warunek „produkt albo jego wariant” dla podzapytania po tabeli z kolumną product_id."""
    return Q(product_id=OuterRef(outer)) | Q(product__parent_id=OuterRef(outer))


def _family_of(products):
    """Produkty główne rodzin, w których pasuje którykolwiek produkt z `products`."""
    return Q(pk__in=products.values(main_id=Coalesce("parent_id", "id")))


class ProductSearch:
    def __init__(self, *, account, catalog, warehouse_ids, price_group, params):
        self.account, self.catalog, self.warehouse_ids, self.price_group = account, catalog, warehouse_ids, price_group
        self.params = params
        self.query = (params.get("q") or "").strip()
        self.values = {f.key: v for f in FILTERS if (v := self._parse(f)) is not None}
        self.sort = params.get("sort") if params.get("sort") in SORT_COLUMNS else "name"
        self.direction = "desc" if params.get("dir") == "desc" else "asc"
        self._scope = None

    def schema(self):
        return [f.schema(self.price_group.currency) for f in FILTERS]

    @property
    def per(self):
        try:
            per = int(self.params.get("per") or 0)
        except ValueError:
            per = 0
        return per if per in PER_PAGE else DEFAULT_PER

    def page(self):
        """Bieżąca strona: (rekordy, {page, pages, per, total}). Strona spoza zakresu → ostatnia."""
        total = self.scope().count()
        pages = max(1, math.ceil(total / self.per))
        try:
            page = int(self.params.get("page") or 1)
        except ValueError:
            page = 1
        page = min(max(page, 1), pages)
        order = SORT_COLUMNS[self.sort]
        order = order.desc(nulls_last=True) if self.direction == "desc" else order.asc(nulls_last=True)
        offset = (page - 1) * self.per
        records = list(
            self.scope()
            .order_by(order, "id")
            .prefetch_related("prices", "variants__prices", "images")[offset : offset + self.per]
        )
        return records, {"page": page, "pages": pages, "per": self.per, "total": total}

    def ids(self):
        """Id wszystkich pasujących produktów (akcje masowe na „wszystkich stronach”)."""
        return list(self.scope().values_list("id", flat=True))

    def param_values(self):
        """Wartości filtrów do formularza: {"sku": "LENA", "price_min": "99,90", "price_max": "", …}."""
        result = {}
        for f in FILTERS:
            value = self.values.get(f.key)
            if f.is_range:
                low, high = value or (None, None)
                result[f"{f.key}_min"] = self._format_bound(f, low)
                result[f"{f.key}_max"] = self._format_bound(f, high)
            else:
                result[f.key] = value or ""
        return result

    # --- Zapytanie ------------------------------------------------------------------------------

    def scope(self):
        if self._scope is None:
            scope = self._base_scope()
            for key, value in self.values.items():
                scope = self._apply(scope, key, value)
            self._scope = scope
        return self._scope

    def _base_scope(self):
        stock = (
            StockItem.objects.filter(_family(), warehouse_id__in=self.warehouse_ids)
            .order_by()
            .values(total=Func(F("on_hand") - F("reserved"), function="SUM"))
        )
        price = (
            Price.objects.filter(_family(), price_group=self.price_group)
            .order_by()
            .values(min=Func(F("amount_cents"), function="MIN"))
        )
        scope = (
            Product.objects.main()
            .filter(account=self.account, catalog=self.catalog)
            .annotate(
                stock_value=Coalesce(Subquery(stock, output_field=IntegerField()), Value(0)),
                min_price=Subquery(price, output_field=IntegerField()),
            )
        )
        if self.query:
            matches = Q(name__icontains=self.query)
            digits = re.sub(r"\s", "", self.query)
            if re.fullmatch(r"\d{1,19}", digits):
                # ID zaczyna się od wpisanych cyfr.
                matches |= Q(id_text__startswith=digits)
            family = Product.objects.annotate(
                id_text=Func(F("id"), function="CAST", template="CAST(%(expressions)s AS text)")
            ).filter(matches)
            scope = scope.filter(_family_of(family))
        return scope

    def _apply(self, scope, key, value):
        if key in ("sku", "ean"):
            return scope.filter(_family_of(Product.objects.filter(**{f"{key}__icontains": value})))
        if key == "price":
            low, high = value
            prices = Price.objects.filter(price_group=self.price_group)
            if low is not None:
                prices = prices.filter(amount_cents__gte=low)
            if high is not None:
                prices = prices.filter(amount_cents__lte=high)
            return scope.filter(_family_of(Product.objects.filter(pk__in=prices.values("product_id"))))
        if key == "stock":
            low, high = value
            if low is not None:
                scope = scope.filter(stock_value__gte=low)
            if high is not None:
                scope = scope.filter(stock_value__lte=high)
            return scope
        if key == "status":
            return scope.filter(status=value)
        if key == "kind":
            with_variants = Product.objects.filter(parent__isnull=False).values("parent_id")
            return scope.filter(pk__in=with_variants) if value == "variants" else scope.exclude(pk__in=with_variants)
        return scope

    # --- Parametry ------------------------------------------------------------------------------

    def _parse(self, f):
        if f.type == "text":
            return (self.params.get(f.key) or "").strip() or None
        if f.type == "select":
            raw = (self.params.get(f.key) or "").strip()
            return raw if raw in f.options else None
        low, high = (self._parse_number(f, self.params.get(f"{f.key}_{end}")) for end in ("min", "max"))
        return (low, high) if low is not None or high is not None else None

    @staticmethod
    def _parse_number(f, raw):
        raw = (raw or "").strip()
        if not raw:
            return None
        if f.type == "money_range":
            return parse_money(raw)
        return int(raw) if re.fullmatch(r"-?\d+", raw) else None

    @staticmethod
    def _format_bound(f, value):
        if value is None:
            return ""
        return format_money_input(value) if f.type == "money_range" else str(value)
