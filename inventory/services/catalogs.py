"""Katalogi: ich magazyny i grupy cenowe."""

from django.db import transaction
from django.db.models import Q

from core.errors import ActionError, FormError
from core.names import clean_name, save_unique
from core.ordering import next_position

from ..models import Catalog, CatalogPriceGroup, PriceGroup, Product, StockItem, Warehouse
from ..selectors import config


@transaction.atomic
def save_catalog(account, catalog, *, name, warehouse_ids, price_group_ids):
    """Tworzy (catalog=None) albo zapisuje katalog z wybranymi magazynami i grupami cenowymi."""
    warehouse_ids = list(dict.fromkeys(int(i) for i in warehouse_ids))
    price_group_ids = list(dict.fromkeys(int(i) for i in price_group_ids))

    errors = {}
    try:
        name = clean_name(name)
    except FormError as error:
        errors |= error.errors

    if not warehouse_ids:
        errors["warehouse_ids"] = ["Wybierz co najmniej jeden magazyn"]
    elif Warehouse.objects.filter(account=account, id__in=warehouse_ids).count() != len(warehouse_ids):
        errors["warehouse_ids"] = ["Magazyn nie należy do konta"]
    elif catalog is not None:
        # Nie odpinamy magazynu, w którym produkty z katalogu mają towar - stan zniknąłby ze stanu łącznego.
        removed = set(catalog.warehouses.values_list("id", flat=True)) - set(warehouse_ids)
        busy = (
            StockItem.objects.filter(warehouse_id__in=removed, product__catalog=catalog)
            .filter(Q(on_hand__gt=0) | Q(reserved__gt=0))
            .values_list("warehouse__name", flat=True)
            .distinct()
        )
        if busy:
            errors["warehouse_ids"] = [
                f"Nie można odznaczyć magazynu z towarem produktów z tego katalogu: {', '.join(busy)}"
            ]

    if not price_group_ids:
        errors["price_group_ids"] = ["Wybierz co najmniej jedną grupę cenową"]
    elif PriceGroup.objects.filter(account=account, id__in=price_group_ids).count() != len(price_group_ids):
        errors["price_group_ids"] = ["Grupa cenowa nie należy do konta"]

    if errors:
        raise FormError(errors)

    if catalog is None:
        catalog = Catalog(account=account, position=next_position(config.catalogs(account)))
    catalog.name = name
    save_unique(catalog)
    catalog.warehouses.set(warehouse_ids)
    catalog.price_groups.set(price_group_ids)
    return catalog


@transaction.atomic
def delete_catalog(account, catalog):
    if config.catalogs(account).count() == 1:
        raise ActionError("Konto musi mieć co najmniej jeden katalog.")
    if Product.objects.filter(catalog=catalog).exists():
        raise ActionError("Nie można usunąć katalogu z produktami.")
    CatalogPriceGroup.objects.filter(catalog=catalog).delete()
    catalog.delete()
