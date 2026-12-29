"""Konfiguracja konta: magazyny, katalogi, grupy cenowe, źródła zamówień, kategorie."""

from ..models import Catalog, Category, PriceGroup, SourceSetting, Warehouse


def catalogs(account):
    return Catalog.objects.filter(account=account)


def default_catalog(account):
    return catalogs(account)[0]


def price_groups(account, catalog=None):
    """Grupy cenowe konta albo - z `catalog` - grupy, z których korzysta katalog."""
    scope = PriceGroup.objects.filter(account=account)
    return scope.filter(catalogs=catalog) if catalog else scope


def default_price_group(account, catalog=None):
    if catalog is not None:
        group = price_groups(account, catalog).first()
        if group:
            return group
    return PriceGroup.objects.get(account=account, default=True)


def warehouses(account, catalog=None):
    """Magazyny konta albo - z `catalog` - magazyny, z których korzysta katalog."""
    scope = Warehouse.objects.filter(account=account)
    return scope.filter(catalogs=catalog) if catalog else scope


def source_settings(account):
    """{"live": {"enabled": True, "warehouse_id": 1}, …} - z wartościami domyślnymi dla nieustawionych źródeł."""
    stored = {s.source: s for s in SourceSetting.objects.filter(account=account)}
    first = warehouses(account).first()
    result = {}
    for source in SourceSetting.SOURCES:
        setting = stored.get(source)
        result[source] = {
            "enabled": setting.enabled if setting else True,
            "warehouse_id": (setting.warehouse_id if setting else None) or (first.id if first else None),
        }
    return result


def warehouse_for_source(account, source):
    """Magazyn, z którego schodzi towar zamówień ze źródła. Domyślnie pierwszy magazyn konta."""
    setting = SourceSetting.objects.filter(account=account, source=source).first()
    return (setting.warehouse_id if setting else None) or warehouses(account)[0].id


def categories_with_paths(account):
    """Kategorie konta z pełną ścieżką („Odzież › Sukienki”), posortowane po ścieżce."""
    all_categories = list(Category.objects.filter(account=account))
    index = {c.id: c for c in all_categories}
    return sorted(((c, c.path(index)) for c in all_categories), key=lambda pair: pair[1].lower())
