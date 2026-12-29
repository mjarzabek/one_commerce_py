"""Migawki produktów sprzedawalnych dla innych aplikacji (zamówienia)."""

from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Q

from ..models import Product
from . import config


@dataclass(frozen=True)
class ProductInfo:
    """Migawka produktu sprzedawalnego (prosty albo wariant). `name` to pełna nazwa („Sukienka Lena - M”),
    cena z wybranej grupy cenowej (None, gdy produkt nie ma w niej ceny)."""

    id: int
    parent_id: int | None
    catalog_id: int
    sku: str | None
    ean: str | None
    name: str
    tax_rate: Decimal
    price_group_id: int
    price_cents: int | None
    currency: str


def product_info(product, price_group):
    return ProductInfo(
        id=product.id,
        parent_id=product.parent_id,
        catalog_id=product.catalog_id,
        sku=product.sku,
        ean=product.ean,
        name=product.display_name,
        tax_rate=product.effective_tax_rate,
        price_group_id=price_group.id,
        price_cents=product.price_cents_in(price_group.id),
        currency=price_group.currency,
    )


def _with_family(queryset):
    return queryset.select_related("parent").prefetch_related("prices", "variants")


def find_products(account, *, ids=None, skus=None, catalog=None, price_group=None):
    """Migawki produktów sprzedawalnych po id lub SKU, z ceną z grupy (domyślnie - domyślnej).
    Produkty główne wariantowe są pomijane."""
    price_group = price_group or config.default_price_group(account)
    scope = Product.objects.filter(account=account)
    if ids is not None:
        scope = scope.filter(pk__in=ids)
    if skus is not None:
        scope = scope.filter(sku__in=skus)
    if catalog is not None:
        scope = scope.filter(catalog=catalog)
    return [product_info(p, price_group) for p in _with_family(scope) if p.is_sellable]


def search_sellable(account, query, *, price_group, limit=20):
    """Produkty sprzedawalne po nazwie (także produktu głównego), SKU i EAN - np. do dodawania pozycji zamówienia."""
    scope = Product.objects.sellable().filter(account=account)
    query = (query or "").strip()
    if query:
        scope = scope.filter(
            Q(name__icontains=query)
            | Q(sku__icontains=query)
            | Q(ean__icontains=query)
            | Q(parent__name__icontains=query)
        )
    products = list(_with_family(scope.order_by("name", "id"))[:limit])
    return [product_info(p, price_group) for p in sorted(products, key=lambda p: p.display_name)]


def default_price_group_for(account, product_ids):
    """Domyślna grupa cenowa dla produktów (wg katalogu pierwszego z nich) - np. dla zamówienia."""
    catalog_id = (
        Product.objects.filter(account=account, pk__in=[i for i in product_ids if i])
        .order_by("id")
        .values_list("catalog_id", flat=True)
        .first()
    )
    catalog = config.catalogs(account).filter(pk=catalog_id).first() if catalog_id else None
    return config.default_price_group(account, catalog)
