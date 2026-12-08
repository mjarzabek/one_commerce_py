"""Lista zamówień w panelu: status albo grupa (lista po lewej), wyszukiwanie, filtry, sortowanie i strony
(Rails: Orders::OrderSearch). Filtry opisują też pola formularza (jak w inventory/search.py)."""

import math
import re

from django.db.models import F, Func, Q, Value
from django.db.models.functions import Lower

from inventory.money import format_money_input, parse_money
from inventory.search import Filter

from . import services
from .models import Status, StatusGroup

# Filtr „Płatność”: status płatności, a pobranie osobno (nic nie wpłacono, ale klient płaci kurierowi).
PAYMENT_OPTIONS = {
    "unpaid": "Nieopłacone",
    "partial": "Częściowo",
    "paid": "Opłacone",
    "overpaid": "Nadpłata",
    "cod": "Za pobraniem",
}

SORT_COLUMNS = {
    "placed_at": F("placed_at"),
    "number": F("number"),
    "customer": Lower("customer_name"),
    "total": F("total_cents"),
}
PER_PAGE = [25, 50, 100]
DEFAULT_PER = 50


def _int(value):
    try:
        return int(value)
    except TypeError, ValueError:
        return None


class OrderSearch:
    """`scope` - zamówienia widoczne dla osoby. Filtr konta jest nakładany zawsze."""

    def __init__(self, *, account, params, scope):
        self.account, self.params = account, params
        self.orders = scope.filter(account=account)
        self.query = (params.get("q") or "").strip()
        self.status_id = None
        self.status_group_id = None
        if params.get("status"):
            self.status_id = (
                Status.objects.filter(account=account, pk=_int(params["status"]) or 0)
                .values_list("id", flat=True)
                .first()
            )
        if params.get("group") and not self.status_id:
            self.status_group_id = (
                StatusGroup.objects.filter(account=account, pk=_int(params["group"]) or 0)
                .values_list("id", flat=True)
                .first()
            )
        self.filters = [
            Filter("source", "Źródło", "select", options=services.SOURCE_LABELS),
            Filter("payment", "Płatność", "select", options=PAYMENT_OPTIONS),
            Filter("shipping", "Dostawa", "select", options={m: m for m in services.shipping_methods(account)}),
            Filter("total", "Wartość", "money_range", unit="PLN"),
        ]
        self.values = {f.key: v for f in self.filters if (v := self._parse(f)) is not None}
        self.sort = params.get("sort") if params.get("sort") in SORT_COLUMNS else "placed_at"
        self.direction = "asc" if params.get("dir") == "asc" else "desc"
        self._scope = None

    def schema(self):
        return [f.schema("PLN") for f in self.filters]

    @property
    def per(self):
        per = _int(self.params.get("per"))
        return per if per in PER_PAGE else DEFAULT_PER

    def _ordering(self):
        column = SORT_COLUMNS[self.sort]
        if self.direction == "desc":
            return [column.desc(nulls_last=True), F("id").desc()]
        return [column.asc(nulls_last=True), F("id").asc()]

    def page(self):
        """(rekordy, {page, pages, per, total}). Strona spoza zakresu → ostatnia."""
        total = self.scope().count()
        pages = max(1, math.ceil(total / self.per))
        page = min(max(_int(self.params.get("page")) or 1, 1), pages)
        offset = (page - 1) * self.per
        records = list(
            self.scope()
            .order_by(*self._ordering())
            .select_related("status")
            .prefetch_related("items")[offset : offset + self.per]
        )
        return records, {"page": page, "pages": pages, "per": self.per, "total": total}

    def ids(self):
        return list(self.scope().values_list("id", flat=True))

    def neighbors(self, order_id):
        """Poprzednie i następne zamówienie na liście - strzałki na karcie. (None, None), gdy go nie ma na liście."""
        ids = list(self.scope().order_by(*self._ordering()).values_list("id", flat=True))
        if order_id not in ids:
            return None, None
        index = ids.index(order_id)
        return (ids[index - 1] if index > 0 else None), (ids[index + 1] if index + 1 < len(ids) else None)

    def param_values(self):
        result = {}
        for f in self.filters:
            value = self.values.get(f.key)
            if f.is_range:
                low, high = value or (None, None)
                result[f"{f.key}_min"] = format_money_input(low) or ""
                result[f"{f.key}_max"] = format_money_input(high) or ""
            else:
                result[f.key] = value or ""
        return result

    # --- Zapytanie ------------------------------------------------------------------------------

    def scope(self):
        if self._scope is None:
            scope = self.orders
            if self.status_id:
                scope = scope.filter(status_id=self.status_id)
            if self.status_group_id:
                scope = scope.filter(status__status_group_id=self.status_group_id)
            if self.query:
                scope = self._search(scope)
            for key, value in self.values.items():
                scope = self._apply(scope, key, value)
            self._scope = scope
        return self._scope

    def _search(self, scope):
        q = self.query
        condition = (
            Q(number__icontains=q)
            | Q(customer_name__icontains=q)
            | Q(customer_email__icontains=q)
            | Q(external_id__icontains=q)
        )
        digits = re.sub(r"\D", "", q)
        if len(digits) >= 3:
            scope = scope.annotate(
                phone_digits=Func(F("customer_phone"), Value(r"\D"), Value(""), Value("g"), function="regexp_replace")
            )
            condition |= Q(phone_digits__contains=digits)
        return scope.filter(condition)

    def _apply(self, scope, key, value):
        if key == "source":
            return scope.filter(source=value)
        if key == "shipping":
            return scope.filter(shipping_method=value)
        if key == "total":
            low, high = value
            if low is not None:
                scope = scope.filter(total_cents__gte=low)
            if high is not None:
                scope = scope.filter(total_cents__lte=high)
            return scope
        if key == "payment":
            # Nieopłacone za pobraniem to osobna pozycja; opłacone pobranie jest wśród opłaconych.
            if value == "cod":
                return scope.filter(payment_method="cod", payment_status="unpaid")
            if value == "unpaid":
                return scope.filter(payment_status="unpaid").exclude(payment_method="cod")
            return scope.filter(payment_status=value)
        return scope

    def _parse(self, f):
        if f.is_range:
            low, high = (
                parse_money(self.params.get(f"{f.key}_{end}")) if self.params.get(f"{f.key}_{end}") else None
                for end in ("min", "max")
            )
            return (low, high) if low is not None or high is not None else None
        raw = (self.params.get(f.key) or "").strip()
        return raw if raw in f.options else None
