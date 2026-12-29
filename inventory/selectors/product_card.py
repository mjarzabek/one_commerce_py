"""Karta produktu i wariantu: pola formularza, zdjęcia, stany, historia, rezerwacje."""

from decimal import Decimal

from django.contrib.auth import get_user_model

from .. import stock
from ..models import (
    DESCRIPTIONS,
    DIMENSIONS,
    TAX_RATES,
    Movement,
    PriceChange,
    PriceGroup,
    Reservation,
    StockItem,
    Warehouse,
)
from . import config
from .product_list import price_range

HISTORY_LIMIT = 50


def product_card(product):
    """Karta istniejącego produktu. Produkt z wariantami nie ma własnego stanu ani cen - pokazuje je z wariantów."""
    account = product.account
    group = config.default_price_group(account, product.catalog)
    variants = list(product.variants.all()) if product.has_variants else []
    warehouses = list(config.warehouses(account, product.catalog)) if variants else []
    price_min, price_max = price_range([p.price_cents_in(group.id) for p in variants or [product]])
    return product_form(account, product) | {
        "images": product_images(product),
        "activity": _activity(product),
        "reservations_enabled": _reservations_enabled(account),
        "stock": None if variants else _stock(product),
        "variants": _variants(account, variants, warehouses, group),
        "warehouses": warehouses,
        "summary": {
            "available": stock.available(account, [product.id])[product.id],
            "price_min": price_min,
            "price_max": price_max,
            "price_group": group,
        },
    }


def _variants(account, variants, warehouses, group):
    ids = [v.id for v in variants]
    levels = stock.stock_levels(account, ids)
    available = stock.available(account, ids)
    empty = StockItem(on_hand=0, reserved=0)
    return [
        {
            "id": v.id,
            "name": v.name,
            "sku": v.sku,
            "ean": v.ean,
            "price": v.price_cents_in(group.id),
            "available": available[v.id],
            "levels": {w.id: levels.get(v.id, {}).get(w.id, empty) for w in warehouses},
        }
        for v in variants
    ]


def variant_card(variant):
    return variant_form(variant.account, variant) | {
        "images": product_images(variant),
        "stock": _stock(variant),
        "activity": _activity(variant),
        "reservations_enabled": _reservations_enabled(variant.account),
        "siblings": variant.parent.variants.all(),
    }


def product_form(account, product):
    catalogs = list(config.catalogs(account).prefetch_related("price_groups"))
    return {
        "product": _card(account, product),
        "catalog": product.catalog,
        "catalogs": catalogs,
        "categories": _categories(account, product.catalog if product.pk else None),
        # Formularz pokazuje ceny tylko w grupach katalogu produktu (przy nowym - wybranego katalogu).
        "price_groups": config.price_groups(account),
        "catalog_price_groups": {c.id: [g.id for g in c.price_groups.all()] for c in catalogs},
        "tax_rates": TAX_RATES,
    }


def variant_form(account, variant, prices_from=None):
    parent = variant.parent
    return {
        "variant": _card(account, variant) | {"prices": _prices(account, prices_from or variant)},
        "parent": parent,
        "inherited": _inheritable(parent) | {"images": product_images(parent)},
        "catalog": parent.catalog,
        "categories": _categories(account, parent.catalog),
        "price_groups": config.price_groups(account, parent.catalog),
        "tax_rates": TAX_RATES,
    }


def _card(account, product):
    """Pola karty. U wariantu pola z dziedziczeniem to null, dopóki nie ma własnej wartości."""
    return _inheritable(product) | {
        "id": product.id,
        "catalog_id": product.catalog_id,
        "name": product.name or "",
        "sku": product.sku,
        "ean": product.ean,
        "status": product.status,
        "prices": _prices(account, product),
        "has_variants": product.has_variants,
    }


def _inheritable(product):
    return {
        "tax_rate": None if product.tax_rate is None else int(product.tax_rate),
        "parameters": product.parameters,
        "manufacturer": product.manufacturer,
        "category_id": product.category_id,
        **{field: getattr(product, field) for field in DESCRIPTIONS},
        **{field: _dimension(getattr(product, column), factor) for field, (column, factor) in DIMENSIONS.items()},
    }


def _prices(account, product):
    """{price_group_id: grosze | None} - wszystkie grupy konta."""
    return {g.id: product.price_cents_in(g.id) for g in config.price_groups(account)}


def _dimension(value, factor):
    """125 mm → „12.5”."""
    return None if value is None else format((Decimal(value) / factor).normalize(), "f")


def _categories(account, catalog=None):
    """Kategorie do wyboru: ogólne i katalogu `catalog` (bez - wszystkie, żeby nowy produkt mógł zmienić katalog)."""
    return [
        {"id": c.id, "path": path, "catalog_id": c.catalog_id}
        for c, path in config.categories_with_paths(account)
        if catalog is None or c.catalog_id is None or c.catalog_id == catalog.id
    ]


def product_images(product):
    return [{"id": i.id, "url": i.file.url, "name": i.file.name.rsplit("/", 1)[-1]} for i in product.images.all()]


def _stock(product):
    """Stan produktu sprzedawalnego w magazynach katalogu."""
    items = {i.warehouse_id: i for i in StockItem.objects.filter(product=product)}
    return {
        "warehouses": [
            {
                "id": w.id,
                "name": w.name,
                "on_hand": items[w.id].on_hand if w.id in items else 0,
                "reserved": items[w.id].reserved if w.id in items else 0,
                "strict_control": w.strict_control,
            }
            for w in config.warehouses(product.account, product.catalog)
        ]
    }


def _activity(product):
    """Historia stanów i cen oraz aktywne rezerwacje produktu sprzedawalnego albo wszystkich wariantów produktu
    głównego (wtedy każdy wpis ma nazwę wariantu w `product`)."""
    members = list(product.variants.all()) if product.has_variants else [product]
    labels = {m.id: m.name for m in members} if product.has_variants else {}
    warehouses = dict(Warehouse.objects.filter(account_id=product.account_id).values_list("id", "name"))
    groups = {g.id: g for g in PriceGroup.objects.filter(account_id=product.account_id)}
    movements = list(Movement.objects.filter(product__in=members).order_by("-id")[:HISTORY_LIMIT])
    changes = list(PriceChange.objects.filter(product__in=members).order_by("-id")[:HISTORY_LIMIT])
    user_ids = {r.user_id for r in [*movements, *changes] if r.user_id}
    users = dict(get_user_model().objects.filter(pk__in=user_ids).values_list("id", "name"))

    return {
        "movements": [
            {
                "id": m.id,
                "product": labels.get(m.product_id),
                "quantity": m.quantity,
                "before": m.on_hand_before,
                "after": m.on_hand_after,
                "reason": m.reason,
                "warehouse": warehouses.get(m.warehouse_id),
                "description": " · ".join(x for x in (m.holder_label, m.reference) if x) or None,
                "user": users.get(m.user_id),
                "created_at": m.created_at,
            }
            for m in movements
        ],
        "price_changes": [
            {
                "id": c.id,
                "product": labels.get(c.product_id),
                "price_group": groups[c.price_group_id].name,
                "currency": groups[c.price_group_id].currency,
                "before": c.amount_cents_before,
                "after": c.amount_cents_after,
                "user": users.get(c.user_id),
                "created_at": c.created_at,
            }
            for c in changes
        ],
        "reservations": [
            {
                "id": r.id,
                "product": labels.get(r.product_id),
                "quantity": r.quantity,
                "warehouse": warehouses.get(r.warehouse_id),
                "holder": r.holder_label or f"{r.holder_type} {r.holder_id}",
                "created_at": r.created_at,
            }
            for r in Reservation.objects.filter(product__in=members, status=Reservation.Status.ACTIVE).order_by("id")
        ],
        "limit": HISTORY_LIMIT,
    }


def _reservations_enabled(account):
    """Czy któreś źródło zamówień rezerwuje towar (zakładka „Rezerwacje” na karcie)."""
    return any(s["enabled"] for s in config.source_settings(account).values())
