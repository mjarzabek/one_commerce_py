"""Lista produktów katalogu (produkty główne): filtry, sortowanie, strony i wiersze tabeli."""

import math
import re
from dataclasses import dataclass

from django.db.models import F, Func, IntegerField, OuterRef, Q, Subquery, TextField
from django.db.models.functions import Cast, Coalesce, Lower

from .. import services, stock
from ..models import Catalog, Price, PriceGroup, Product, StockItem, Warehouse
from ..money import format_money_input, price_range
from ..schemas.products import ProductFilters, ProductListing, ProductPageQuery

SORT_COLUMNS = {
    "id": F("id"),
    "name": Lower("name"),
    "sku": F("sku"),
    "price": F("min_price"),
    "stock": F("stock_value"),
    "created_at": F("created_at"),
}


@dataclass(frozen=True)
class ListContext:
    """Katalog oraz magazyn i grupa cenowa, z których liczone są „Stan” i „Cena”."""

    catalog: Catalog
    warehouses: list[Warehouse]
    warehouse: Warehouse | None  # None = łącznie we wszystkich magazynach katalogu
    price_groups: list[PriceGroup]
    price_group: PriceGroup

    @classmethod
    def build(cls, account, catalog, listing: ProductListing):
        """Magazyn spoza katalogu → wszystkie; grupa cenowa spoza katalogu → pierwsza grupa katalogu."""
        warehouses = list(services.warehouses(account, catalog))
        groups = list(services.price_groups(account, catalog))
        group = next((g for g in groups if g.id == listing.price_group_id), None)
        return cls(
            catalog=catalog,
            warehouses=warehouses,
            warehouse=next((w for w in warehouses if w.id == listing.warehouse_id), None),
            price_groups=groups,
            price_group=group or (groups[0] if groups else services.default_price_group(account)),
        )

    def matches(self, listing: ProductListing):
        """Czy lista jest liczona dokładnie z wybranego magazynu i grupy (a nie z wartości domyślnych)."""
        warehouse_id = self.warehouse.id if self.warehouse else None
        return listing.warehouse_id == warehouse_id and listing.price_group_id in (None, self.price_group.id)

    @property
    def warehouse_ids(self):
        return [self.warehouse.id] if self.warehouse else [w.id for w in self.warehouses]


# --- Zapytanie ----------------------------------------------------------------------------------


def product_page(context: ListContext, query: ProductPageQuery):
    """Strona listy: (produkty, paginacja). Strona spoza zakresu → ostatnia."""
    products = filter_products(context, query)
    total = products.count()
    pages = max(1, math.ceil(total / query.per))
    page = min(query.page, pages)
    offset = (page - 1) * query.per

    column = SORT_COLUMNS[query.sort]
    order = column.desc(nulls_last=True) if query.dir == "desc" else column.asc(nulls_last=True)
    records = products.order_by(order, "id").prefetch_related("prices", "variants__prices", "images")
    return list(records[offset : offset + query.per]), {"page": page, "pages": pages, "per": query.per, "total": total}


def product_ids(context: ListContext, filters: ProductFilters):
    """Id wszystkich pasujących produktów (akcje masowe na „wszystkich stronach”)."""
    return list(filter_products(context, filters).values_list("id", flat=True))


def filter_products(context: ListContext, filters: ProductFilters):
    """Produkty główne katalogu pasujące do filtrów, ze stanem (`stock_value`) i najniższą ceną (`min_price`)."""
    products = _with_metrics(Product.objects.main().filter(catalog=context.catalog), context)
    if filters.q:
        products = products.filter(_family_of(_search(filters.q)))
    if filters.sku:
        products = products.filter(_family_of(Product.objects.filter(sku__icontains=filters.sku)))
    if filters.ean:
        products = products.filter(_family_of(Product.objects.filter(ean__icontains=filters.ean)))
    if filters.price_min is not None or filters.price_max is not None:
        products = products.filter(_family_of(_priced(context.price_group, filters.price_min, filters.price_max)))
    if filters.stock_min is not None:
        products = products.filter(stock_value__gte=filters.stock_min)
    if filters.stock_max is not None:
        products = products.filter(stock_value__lte=filters.stock_max)
    if filters.status:
        products = products.filter(status=filters.status)
    if filters.kind:
        with_variants = Q(pk__in=Product.objects.filter(parent__isnull=False).values("parent_id"))
        products = products.filter(with_variants if filters.kind == "variants" else ~with_variants)
    return products


def _with_metrics(products, context):
    """Stan i najniższa cena całej rodziny: produktu głównego i jego wariantów."""
    family = Q(product_id=OuterRef("pk")) | Q(product__parent_id=OuterRef("pk"))
    # Func zamiast Sum / Min: agregat Django dodałby GROUP BY, a podzapytanie ma zwrócić jeden wiersz.
    stock_value = (
        StockItem.objects.filter(family, warehouse_id__in=context.warehouse_ids)
        .order_by()
        .values(total=Func(F("on_hand") - F("reserved"), function="SUM"))
    )
    min_price = (
        Price.objects.filter(family, price_group=context.price_group)
        .order_by()
        .values(lowest=Func(F("amount_cents"), function="MIN"))
    )
    return products.annotate(
        stock_value=Coalesce(Subquery(stock_value, output_field=IntegerField()), 0),
        min_price=Subquery(min_price, output_field=IntegerField()),
    )


def _family_of(products):
    """Warunek na produkty główne rodzin, do których należy którykolwiek z `products`."""
    return Q(pk__in=products.values(main_id=Coalesce("parent_id", "id")))


def _search(text):
    """Produkty i warianty z tekstem w nazwie albo z ID zaczynającym się od wpisanych cyfr."""
    condition = Q(name__icontains=text)
    digits = re.sub(r"\s", "", text)
    if re.fullmatch(r"[0-9]{1,19}", digits):
        condition |= Q(id_text__startswith=digits)
    return Product.objects.alias(id_text=Cast("id", TextField())).filter(condition)


def _priced(price_group, low, high):
    """Produkty i warianty z ceną w grupie z podanego zakresu (grosze)."""
    prices = Price.objects.filter(price_group=price_group)
    if low is not None:
        prices = prices.filter(amount_cents__gte=low)
    if high is not None:
        prices = prices.filter(amount_cents__lte=high)
    return Product.objects.filter(pk__in=prices.values("product_id"))


# --- Formularz filtrów --------------------------------------------------------------------------


def filter_schema(currency):
    """Pola formularza - frontend rysuje z nich panel filtrów i chipy. `params` to nazwy pól ProductFilters."""
    return [
        {"key": "sku", "label": "SKU", "type": "text", "params": ["sku"]},
        {"key": "ean", "label": "EAN", "type": "text", "params": ["ean"]},
        {
            "key": "price",
            "label": "Cena",
            "type": "money_range",
            "params": ["price_min", "price_max"],
            "unit": currency,
        },
        {"key": "stock", "label": "Stan", "type": "range", "params": ["stock_min", "stock_max"], "unit": "szt."},
        {
            "key": "status",
            "label": "Status",
            "type": "select",
            "params": ["status"],
            "options": [{"value": value, "label": label} for value, label in Product.Status.choices],
        },
        {
            "key": "kind",
            "label": "Typ",
            "type": "select",
            "params": ["kind"],
            "options": [{"value": "simple", "label": "Prosty"}, {"value": "variants", "label": "Z wariantami"}],
        },
    ]


def filter_values(filters: ProductFilters):
    """Wartości pól formularza: {"sku": "LENA", "price_min": "99.90", "price_max": "", …}."""
    values = {
        "sku": filters.sku,
        "ean": filters.ean,
        "price_min": format_money_input(filters.price_min),
        "price_max": format_money_input(filters.price_max),
        "stock_min": filters.stock_min,
        "stock_max": filters.stock_max,
        "status": filters.status,
        "kind": filters.kind,
    }
    return {key: "" if value is None else str(value) for key, value in values.items()}


# --- Wiersze tabeli -----------------------------------------------------------------------------


def product_rows(account, records, warehouse, warehouses, group):
    variant_ids = [v.id for p in records for v in p.variants.all()]
    variant_stock = stock.available(account, variant_ids, warehouse_id=warehouse.id if warehouse else None)
    # Rezerwacje w tych samych magazynach co kolumna „Stan” (wybrany albo wszystkie z katalogu).
    reserved = {}
    for product_id, count in StockItem.objects.filter(
        account=account,
        product_id__in=[p.id for p in records] + variant_ids,
        warehouse_id__in=[warehouse.id] if warehouse else [w.id for w in warehouses],
    ).values_list("product_id", "reserved"):
        reserved[product_id] = reserved.get(product_id, 0) + count

    def price_input(product):
        return format_money_input(product.price_cents_in(group.id))

    rows = []
    for product in records:
        variants = list(product.variants.all())
        images = list(product.images.all())
        own_prices = [v.price_cents_in(group.id) for v in variants] if variants else [product.price_cents_in(group.id)]
        rows.append(
            {
                "id": product.id,
                "name": product.name,
                "sku": product.sku,
                "ean": product.ean,
                "status": product.status,
                "image": images[0].file.url if images else None,
                "price": price_range(own_prices, group.currency),
                "stock": product.stock_value,
                "sellable": not variants,
                "reserved": sum(reserved.get(v.id, 0) for v in variants) if variants else reserved.get(product.id, 0),
                "priceInput": None if variants else price_input(product),
                "variants": [
                    {
                        "id": v.id,
                        "name": v.name,
                        "sku": v.sku,
                        "ean": v.ean,
                        "price": price_range([v.price_cents_in(group.id)], group.currency),
                        "stock": variant_stock[v.id],
                        "sellable": True,
                        "reserved": reserved.get(v.id, 0),
                        "priceInput": price_input(v),
                    }
                    for v in variants
                ],
            }
        )
    return rows
