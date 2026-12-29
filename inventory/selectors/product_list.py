"""Lista produktów katalogu (produkty główne): filtry, sortowanie, strony i wiersze tabeli."""

import math
import re
from dataclasses import dataclass

from django.db.models import F, Func, IntegerField, OuterRef, Q, Subquery, TextField
from django.db.models.functions import Cast, Coalesce, Lower

from core.money import to_amount

from .. import stock
from ..models import Catalog, Price, PriceGroup, Product, StockItem, Warehouse
from ..schemas.products import ProductFilters, ProductListing, ProductPageQuery
from . import config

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
        warehouses = list(config.warehouses(account, catalog))
        groups = list(config.price_groups(account, catalog))
        group = next((g for g in groups if g.id == listing.price_group_id), None)
        return cls(
            catalog=catalog,
            warehouses=warehouses,
            warehouse=next((w for w in warehouses if w.id == listing.warehouse_id), None),
            price_groups=groups,
            price_group=group or (groups[0] if groups else config.default_price_group(account)),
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


def filter_values(filters: ProductFilters):
    """Wartości pól formularza: {"sku": "LENA", "price_min": "99.90", "price_max": "", …}."""
    values = {
        "sku": filters.sku,
        "ean": filters.ean,
        "price_min": None if filters.price_min is None else to_amount(filters.price_min),
        "price_max": None if filters.price_max is None else to_amount(filters.price_max),
        "stock_min": filters.stock_min,
        "stock_max": filters.stock_max,
        "status": filters.status,
        "kind": filters.kind,
    }
    return {key: "" if value is None else str(value) for key, value in values.items()}


# --- Wiersze tabeli -----------------------------------------------------------------------------


def product_rows(account, records, context: ListContext):
    """Wiersze produktów z wariantami. Stan i rezerwacje są z magazynów listy, ceny - z jej grupy cenowej."""
    warehouse, group = context.warehouse, context.price_group
    variant_ids = [v.id for p in records for v in p.variants.all()]
    variant_stock = stock.available(account, variant_ids, warehouse_id=warehouse.id if warehouse else None)
    reserved = {}
    for product_id, count in StockItem.objects.filter(
        account=account,
        product_id__in=[p.id for p in records] + variant_ids,
        warehouse_id__in=context.warehouse_ids,
    ).values_list("product_id", "reserved"):
        reserved[product_id] = reserved.get(product_id, 0) + count

    def row(product, *, variants=()):
        prices = [p.price_cents_in(group.id) for p in variants or [product]]
        price_min, price_max = price_range(prices)
        return {
            "id": product.id,
            "name": product.name,
            "sku": product.sku,
            "ean": product.ean,
            "price_min": price_min,
            "price_max": price_max,
            "reserved": sum(reserved.get(p.id, 0) for p in variants or [product]),
            "sellable": not variants,
        }

    rows = []
    for product in records:
        variants = list(product.variants.all())
        images = list(product.images.all())
        rows.append(
            row(product, variants=variants)
            | {
                "stock": product.stock_value,
                "status": product.status,
                "image": images[0].file.url if images else None,
                "variants": [row(v) | {"stock": variant_stock[v.id]} for v in variants],
            }
        )
    return rows


def price_range(cents):
    """Najniższa i najwyższa z podanych cen; (None, None) bez cen."""
    values = [c for c in cents if c is not None]
    return (min(values), max(values)) if values else (None, None)
