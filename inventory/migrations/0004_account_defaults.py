"""Domyślny magazyn, katalog i grupa cenowa dla kont sprzed sygnału `inventory.signals` (wcześniej powstawały przy
pierwszym wejściu do panelu)."""

from django.db import migrations


def create_defaults(apps, schema_editor):
    Account = apps.get_model("accounts", "Account")
    Catalog = apps.get_model("inventory", "Catalog")
    CatalogPriceGroup = apps.get_model("inventory", "CatalogPriceGroup")
    CatalogWarehouse = apps.get_model("inventory", "CatalogWarehouse")
    PriceGroup = apps.get_model("inventory", "PriceGroup")
    Warehouse = apps.get_model("inventory", "Warehouse")
    for account in Account.objects.all():
        groups = PriceGroup.objects.filter(account=account).order_by("-default", "position", "id")
        group = groups.first() or PriceGroup.objects.create(account=account, name="Detal", currency="PLN")
        if not group.default:
            PriceGroup.objects.filter(pk=group.pk).update(default=True)
        warehouse = Warehouse.objects.filter(account=account).order_by("position", "id").first()
        warehouse = warehouse or Warehouse.objects.create(account=account, name="Magazyn główny")
        if not Catalog.objects.filter(account=account).exists():
            catalog = Catalog.objects.create(account=account, name="Domyślny")
            CatalogWarehouse.objects.create(catalog=catalog, warehouse=warehouse)
            CatalogPriceGroup.objects.create(catalog=catalog, price_group=group)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial"), ("inventory", "0003_alter_product_options")]
    operations = [migrations.RunPython(create_defaults, migrations.RunPython.noop)]
