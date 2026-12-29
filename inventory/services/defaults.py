"""Domyślna konfiguracja nowego konta."""

from django.db import transaction

from ..models import Catalog, PriceGroup, Warehouse


@transaction.atomic
def create_defaults(account):
    """Magazyn główny, domyślny katalog i domyślna grupa cenowa. Wołane raz, przy utworzeniu konta
    (inventory/signals.py) - ostatniego katalogu, magazynu katalogu i domyślnej grupy nie da się potem usunąć."""
    group = PriceGroup.objects.create(account=account, name="Detal", currency="PLN", default=True)
    warehouse = Warehouse.objects.create(account=account, name="Magazyn główny")
    catalog = Catalog.objects.create(account=account, name="Domyślny")
    catalog.warehouses.add(warehouse)
    catalog.price_groups.add(group)
