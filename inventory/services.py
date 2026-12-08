"""Operacje Inventory (Rails: app/models/inventory.rb + walidacje z app/models/inventory/*.rb).

Etap 1a: konfiguracja konta i ustawienia - magazyny, katalogi, grupy cenowe, kategorie, źródła zamówień.
Produkty, ceny i stany dochodzą w etapie 1b.

Błędy dla użytkownika:
  - FormError({"pole": ["komunikat"]}) - błąd pola formularza (422), pokazywany pod polem,
  - ActionError("komunikat") - akcja niedozwolona (409), pokazywana jako czerwony toast.
"""

from django.db import IntegrityError, transaction
from django.db.models import Q

from core.errors import ActionError, FormError

from .models import (
    Catalog,
    CatalogPriceGroup,
    CatalogWarehouse,
    Category,
    Movement,
    PriceGroup,
    Product,
    SourceSetting,
    StockItem,
    Warehouse,
)

RESERVATION_SOURCES = SourceSetting.SOURCES

NAME_REQUIRED = "Podaj nazwę"
NAME_TAKEN = "Ta nazwa jest już zajęta"


# --- Konfiguracja konta -------------------------------------------------------------------------


def ensure_setup(account):
    """Magazyn główny, domyślny katalog i domyślna grupa cenowa. Idempotentne (Rails: ensure_setup!)."""
    try:
        with transaction.atomic():
            if not PriceGroup.objects.filter(account=account, default=True).exists():
                first = PriceGroup.objects.filter(account=account).first()
                if first:
                    make_default(first)
                else:
                    PriceGroup.objects.create(account=account, name="Detal", currency="PLN", default=True)
            if not Warehouse.objects.filter(account=account).exists():
                Warehouse.objects.create(account=account, name="Magazyn główny")
            if not Catalog.objects.filter(account=account).exists():
                catalog = Catalog.objects.create(account=account, name="Domyślny")
                catalog.warehouses.set(Warehouse.objects.filter(account=account)[:1])
                catalog.price_groups.set(PriceGroup.objects.filter(account=account, default=True))
    except IntegrityError:
        # Równoległe żądanie założyło to samo - wystarczy sprawdzić jeszcze raz.
        ensure_setup(account)


def catalogs(account):
    return Catalog.objects.filter(account=account)


def default_catalog(account):
    ensure_setup(account)
    return catalogs(account).first()


def price_groups(account, catalog=None):
    """Grupy cenowe konta albo - z `catalog` - grupy, z których korzysta katalog."""
    scope = PriceGroup.objects.filter(account=account)
    return scope.filter(catalogs=catalog) if catalog else scope


def default_price_group(account, catalog=None):
    ensure_setup(account)
    if catalog is not None:
        group = price_groups(account, catalog).first()
        if group:
            return group
    return PriceGroup.objects.get(account=account, default=True)


def warehouses(account, catalog=None):
    """Magazyny konta albo - z `catalog` - magazyny, z których korzysta katalog."""
    scope = Warehouse.objects.filter(account=account)
    return scope.filter(catalogs=catalog) if catalog else scope


# --- Źródła zamówień (live / ecommerce / manual) ------------------------------------------------


def source_settings(account):
    """{"live": {"enabled": True, "warehouse_id": 1}, …} - z wartościami domyślnymi dla nieustawionych źródeł."""
    stored = {s.source: s for s in SourceSetting.objects.filter(account=account)}
    first = warehouses(account).first()
    result = {}
    for source in RESERVATION_SOURCES:
        setting = stored.get(source)
        result[source] = {
            "enabled": setting.enabled if setting else True,
            "warehouse_id": (setting.warehouse_id if setting else None) or (first.id if first else None),
        }
    return result


def update_source_setting(account, source, *, enabled=None, warehouse=None):
    if source not in RESERVATION_SOURCES:
        raise FormError({"source": ["Nieznane źródło zamówień"]})
    setting, _ = SourceSetting.objects.get_or_create(account=account, source=source)
    if enabled is not None:
        setting.enabled = enabled
    if warehouse is not None:
        setting.warehouse = warehouse
    setting.save()
    return setting


# --- Pomocnicze ---------------------------------------------------------------------------------


def _clean_name(name):
    name = " ".join((name or "").split())
    if not name:
        raise FormError({"name": [NAME_REQUIRED]})
    return name


def _save_unique(instance):
    """Zapis z zamianą naruszenia unikalności nazwy (w bazie) na błąd pola."""
    try:
        with transaction.atomic():
            instance.save()
    except IntegrityError as error:
        raise FormError({"name": [NAME_TAKEN]}) from error


# --- Magazyny -----------------------------------------------------------------------------------


def create_warehouse(account, name):
    last = Warehouse.objects.filter(account=account).order_by("-position").first()
    warehouse = Warehouse(account=account, name=_clean_name(name), position=(last.position + 1) if last else 0)
    _save_unique(warehouse)
    return warehouse


def rename_warehouse(warehouse, name):
    warehouse.name = _clean_name(name)
    _save_unique(warehouse)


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

    if any(s["warehouse_id"] == warehouse.id for s in source_settings(account).values()):
        raise ActionError("Magazyn jest ustawiony dla źródła zamówień - najpierw wybierz inny w Ustawieniach → Ogólne.")

    StockItem.objects.filter(warehouse=warehouse).delete()
    CatalogWarehouse.objects.filter(warehouse=warehouse).delete()
    warehouse.delete()


# --- Grupy cenowe -------------------------------------------------------------------------------


def _clean_currency(currency):
    currency = currency or "PLN"
    if currency not in PriceGroup.CURRENCIES:
        raise FormError({"currency": ["Nieobsługiwana waluta"]})
    return currency


def create_price_group(account, name, currency):
    group = PriceGroup(
        account=account,
        name=_clean_name(name),
        currency=_clean_currency(currency),
        position=PriceGroup.objects.filter(account=account).count(),
    )
    _save_unique(group)
    return group


def update_price_group(group, name, currency):
    group.name = _clean_name(name)
    group.currency = _clean_currency(currency)
    _save_unique(group)


@transaction.atomic
def make_default(group):
    """Jedna grupa domyślna w koncie (Rails: PriceGroup#make_default!)."""
    PriceGroup.objects.filter(account_id=group.account_id).exclude(pk=group.pk).update(default=False)
    group.default = True
    group.save(update_fields=["default", "updated_at"])


@transaction.atomic
def delete_price_group(group):
    if group.default:
        raise ActionError("Nie można usunąć domyślnej grupy cenowej.")
    only_in = [c.name for c in group.catalogs.all() if list(c.price_groups.values_list("id", flat=True)) == [group.id]]
    if only_in:
        raise ActionError(f"To jedyna grupa cenowa katalogu „{'”, „'.join(only_in)}” - najpierw zaznacz tam inną.")
    group.delete()


# --- Katalogi -----------------------------------------------------------------------------------


@transaction.atomic
def save_catalog(account, catalog, *, name, warehouse_ids, price_group_ids):
    """Tworzy (catalog=None) albo zapisuje katalog z wybranymi magazynami i grupami cenowymi."""
    warehouse_ids = list(dict.fromkeys(int(i) for i in warehouse_ids))
    price_group_ids = list(dict.fromkeys(int(i) for i in price_group_ids))

    errors = {}
    try:
        name = _clean_name(name)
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
        catalog = Catalog(account=account, position=catalogs(account).count())
    catalog.name = name
    _save_unique(catalog)
    catalog.warehouses.set(warehouse_ids)
    catalog.price_groups.set(price_group_ids)
    return catalog


@transaction.atomic
def delete_catalog(account, catalog):
    if catalogs(account).count() == 1:
        raise ActionError("Konto musi mieć co najmniej jeden katalog.")
    if Product.objects.filter(catalog=catalog).exists():
        raise ActionError("Nie można usunąć katalogu z produktami.")
    CatalogPriceGroup.objects.filter(catalog=catalog).delete()
    catalog.delete()


# --- Kategorie ----------------------------------------------------------------------------------


@transaction.atomic
def save_category(account, category, *, name, catalog, parent):
    """Tworzy (category=None) albo zapisuje kategorię. `catalog=None` - ogólna, `parent=None` - główna."""
    errors = {}
    try:
        name = _clean_name(name)
    except FormError as error:
        errors |= error.errors

    is_new = category is None
    if is_new:
        category = Category(account=account)
    catalog_id = catalog.id if catalog else None

    if parent is not None:
        if not is_new and category.is_ancestor_of(parent):
            errors["parent_id"] = ["Kategoria nie może być nadrzędną samej siebie ani swojej podkategorii"]
        elif not parent.is_general and parent.catalog_id != catalog_id:
            errors["parent_id"] = [
                "Kategoria ogólna może mieć tylko ogólną kategorię nadrzędną"
                if catalog_id is None
                else "Kategoria nadrzędna musi być ogólna albo z tego samego katalogu"
            ]

    # Przejście do katalogu: podkategorie i produkty muszą pasować do nowego katalogu.
    if not is_new and catalog_id is not None and catalog_id != category.catalog_id:
        if category.children.exclude(catalog_id=catalog_id).exists():
            errors["catalog_id"] = ["Kategoria ma podkategorie ogólne albo z innego katalogu"]
        elif category.products.exclude(catalog_id=catalog_id).exists():
            errors["catalog_id"] = ["Kategorię mają produkty z innego katalogu"]

    if errors:
        raise FormError(errors)

    category.name, category.catalog, category.parent = name, catalog, parent
    _save_unique(category)
    return category


def delete_category(category):
    if category.children.exists():
        raise ActionError("Nie można usunąć kategorii z podkategoriami - najpierw usuń albo przenieś podkategorie.")
    # Produkty zostają bez kategorii (on_delete=SET_NULL).
    category.delete()


def categories_with_paths(account):
    """Kategorie konta z pełną ścieżką („Odzież › Sukienki”), posortowane po ścieżce."""
    all_categories = list(Category.objects.filter(account=account))
    index = {c.id: c for c in all_categories}
    return sorted(((c, c.path(index)) for c in all_categories), key=lambda pair: pair[1].lower())


def warehouse_for_source(account, source):
    """Magazyn, z którego schodzi towar zamówień ze źródła. Domyślnie pierwszy magazyn konta."""
    ensure_setup(account)
    setting = SourceSetting.objects.filter(account=account, source=source).first()
    return (setting.warehouse_id if setting else None) or warehouses(account).first().id
