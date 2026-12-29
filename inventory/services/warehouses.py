"""Magazyny."""

from django.db import transaction

from core.errors import ActionError
from core.names import clean_name, save_unique
from core.ordering import next_position

from ..models import CatalogWarehouse, Movement, StockItem, Warehouse
from ..selectors import config


def create_warehouse(account, name):
    warehouse = Warehouse(account=account, name=clean_name(name), position=next_position(config.warehouses(account)))
    save_unique(warehouse)
    return warehouse


def rename_warehouse(warehouse, name):
    warehouse.name = clean_name(name)
    save_unique(warehouse)


def set_strict_control(warehouse, strict):
    warehouse.strict_control = strict
    warehouse.save(update_fields=["strict_control", "updated_at"])


@transaction.atomic
def delete_warehouse(account, warehouse):
    if (
        StockItem.objects.filter(warehouse=warehouse, on_hand__gt=0).exists()
        or Movement.objects.filter(warehouse=warehouse).exists()
    ):
        raise ActionError("Nie można usunąć magazynu, który ma towar lub historię ruchów.")

    only_in = [
        c.name for c in warehouse.catalogs.all() if list(c.warehouses.values_list("id", flat=True)) == [warehouse.id]
    ]
    if only_in:
        raise ActionError(f"To jedyny magazyn katalogu „{'”, „'.join(only_in)}” - najpierw zaznacz tam inny magazyn.")

    if any(s["warehouse_id"] == warehouse.id for s in config.source_settings(account).values()):
        raise ActionError("Magazyn jest ustawiony dla źródła zamówień - najpierw wybierz inny w Ustawieniach → Ogólne.")

    StockItem.objects.filter(warehouse=warehouse).delete()
    CatalogWarehouse.objects.filter(warehouse=warehouse).delete()
    warehouse.delete()
