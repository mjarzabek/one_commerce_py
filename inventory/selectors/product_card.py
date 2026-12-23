"""Karta produktu i wariantu: pola formularza, zdjęcia, stany, historia, rezerwacje."""

from django.contrib.auth import get_user_model

from .. import services, stock
from ..models import (
    DESCRIPTIONS,
    DIMENSIONS,
    TAX_RATES,
    Movement,
    PriceChange,
    PriceGroup,
    Product,
    Reservation,
    StockItem,
    Warehouse,
)
from ..money import format_money_input, format_price, price_range

HISTORY_LIMIT = 50


def product_card(product):
    """Karta istniejącego produktu. Produkt z wariantami pokazuje tylko wartości wyliczone z wariantów (`summary`)."""
    account = product.account
    group = services.default_price_group(account, product.catalog)
    props = product_form(account, product) | {
        "images": _images(product),
        "activity": _activity(product),
        "reservationsEnabled": _reservations_enabled(account),
    }
    if product.has_variants:
        variants = list(product.variants.all())
        ids = [v.id for v in variants]
        warehouses = list(services.warehouses(account, product.catalog))
        levels = stock.stock_levels(account, ids)
        available = stock.available(account, ids)
        props["variants"] = [
            {
                "id": v.id,
                "name": v.name,
                "sku": v.sku,
                "ean": v.ean,
                "price": format_price(v.price_cents_in(group.id), group.currency),
                "available": available[v.id],
                "levels": {
                    str(w.id): {
                        "on_hand": getattr(levels.get(v.id, {}).get(w.id), "on_hand", 0),
                        "reserved": getattr(levels.get(v.id, {}).get(w.id), "reserved", 0),
                    }
                    for w in warehouses
                },
            }
            for v in variants
        ]
        props["warehouses"] = [{"id": w.id, "name": w.name} for w in warehouses]
        prices = [v.price_cents_in(group.id) for v in variants]
    else:
        props["stock"] = _stock(product)
        prices = [product.price_cents_in(group.id)]
    props["summary"] = {
        "available": stock.available(account, [product.id])[product.id],
        "price": price_range(prices, group.currency),
        "priceGroup": group.name,
    }
    return props


def variant_card(variant):
    return variant_form(variant.account, variant) | {
        "images": _images(variant),
        "stock": _stock(variant),
        "activity": _activity(variant),
        "reservationsEnabled": _reservations_enabled(variant.account),
        "siblings": [{"id": v.id, "name": v.name} for v in variant.parent.variants.all()],
    }


def product_form(account, product):
    catalogs = list(services.catalogs(account).prefetch_related("price_groups"))
    return {
        "product": _card(account, product),
        "catalog": {"id": product.catalog.id, "name": product.catalog.name},
        "catalogs": [{"id": c.id, "name": c.name} for c in catalogs],
        "categories": _categories(account, product.catalog if product.pk else None),
        # Formularz pokazuje ceny tylko w grupach katalogu produktu (przy nowym - wybranego katalogu).
        "priceGroups": _price_groups(account),
        "catalogPriceGroups": {str(c.id): [g.id for g in c.price_groups.all()] for c in catalogs},
        "statuses": dict(Product.Status.choices),
        "taxRates": [str(r) for r in TAX_RATES],
    }


def variant_form(account, variant, prices_from=None):
    parent = variant.parent
    return {
        "variant": _card(account, variant) | {"prices": _price_inputs(account, prices_from or variant)},
        "parent": {"id": parent.id, "name": parent.name, "sku": parent.sku},
        "inherited": _inherited(parent),
        "catalog": {"id": parent.catalog.id, "name": parent.catalog.name},
        "categories": _categories(account, parent.catalog),
        "priceGroups": _price_groups(account, parent.catalog),
        "statuses": dict(Product.Status.choices),
        "taxRates": [str(r) for r in TAX_RATES],
    }


def catalog_options(account):
    return [{"id": c.id, "name": c.name} for c in services.catalogs(account)]


def _card(account, product):
    """Pola karty. U wariantu pola z dziedziczeniem przychodzą jako null (= wartość z produktu głównego)."""
    variant = product.is_variant

    def own(value):
        return value if variant else (value or "")

    return {
        "id": product.id,
        "catalog_id": product.catalog_id,
        "name": product.name or "",
        "sku": product.sku or "",
        "ean": product.ean or "",
        "status": product.status,
        "parameters": product.parameters,
        "manufacturer": product.manufacturer or "",
        "category_id": str(product.category_id or ""),
        **{field: own(getattr(product, field)) for field in DESCRIPTIONS},
        "tax_rate": _tax_rate_text(product.tax_rate),
        **{name: _dimension_input(product, name) for name in DIMENSIONS},
        "prices": _price_inputs(account, product),
        "hasVariants": product.pk is not None and product.has_variants,
    }


def _inherited(parent):
    """Wartości produktu głównego, które wariant dziedziczy (podpowiedzi i podglądy na karcie wariantu)."""
    return {
        "tax_rate": _tax_rate_text(parent.tax_rate),
        "parameters": parent.parameters,
        "manufacturer": parent.manufacturer or "",
        "category_id": str(parent.category_id or ""),
        **{field: getattr(parent, field) or "" for field in DESCRIPTIONS},
        **{name: _dimension_input(parent, name) for name in DIMENSIONS},
        "images": _images(parent),
    }


def _price_groups(account, catalog=None):
    return [
        {"id": g.id, "name": g.name, "currency": g.currency, "default": g.default}
        for g in services.price_groups(account, catalog)
    ]


def _price_inputs(account, product):
    """Ceny do pól formularza: {"price_group_id": "199.90"} - wszystkie grupy konta."""
    return {str(g.id): format_money_input(product.price_cents_in(g.id)) for g in services.price_groups(account)}


def _dimension_input(product, input_name):
    column, factor = DIMENSIONS[input_name]
    value = getattr(product, column)
    if value is None:
        return ""
    text = f"{value / factor:.3f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _tax_rate_text(value):
    return "" if value is None else str(int(value))


def _categories(account, catalog=None):
    """Kategorie do wyboru: ogólne i katalogu `catalog` (bez - wszystkie, żeby nowy produkt mógł zmienić katalog)."""
    return [
        {"id": c.id, "path": path, "catalog_id": c.catalog_id}
        for c, path in services.categories_with_paths(account)
        if catalog is None or c.catalog_id is None or c.catalog_id == catalog.id
    ]


def _images(product):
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
            for w in services.warehouses(product.account, product.catalog)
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
                "reason": m.get_reason_display(),
                "warehouse": warehouses.get(m.warehouse_id),
                "description": " · ".join(x for x in (m.holder_label, m.reference) if x) or None,
                "user": users.get(m.user_id),
                "created_at": m.created_at,
            }
            for m in movements
        ],
        "priceChanges": [
            {
                "id": c.id,
                "product": labels.get(c.product_id),
                "priceGroup": groups[c.price_group_id].name,
                "before": format_price(c.amount_cents_before, groups[c.price_group_id].currency),
                "after": format_price(c.amount_cents_after or 0, groups[c.price_group_id].currency),
                "direction": _price_direction(c),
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


def _price_direction(change):
    """Ustawienie (wcześniej nie było ceny), podwyżka albo obniżka - także usunięcie ceny (do 0)."""
    before, after = change.amount_cents_before, change.amount_cents_after or 0
    if before is None:
        return "set"
    return "up" if after > before else "down"


def _reservations_enabled(account):
    """Czy któreś źródło zamówień rezerwuje towar (zakładka „Rezerwacje” na karcie)."""
    return any(s["enabled"] for s in services.source_settings(account).values())
