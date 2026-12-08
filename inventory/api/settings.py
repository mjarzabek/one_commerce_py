"""API ustawień sekcji „Produkty” (Rails: Inventory::{Settings,Catalogs,Warehouses,PriceGroups,Categories}Controller).

Wszystkie endpointy: zalogowany, konto z panelem zamówień, zakładka „Ustawienia produktów”,
a przed akcją zakładana jest domyślna konfiguracja konta (magazyn, katalog, grupa cenowa).

GET zwraca dane ekranu (w Railsach: propsy Inertii), akcje zwracają {"message": "…"} (w Railsach: `notice:`).
"""

from django.db.models import Count, Sum
from django.shortcuts import get_object_or_404
from ninja import Router

from core.auth import panel
from core.schemas import MessageOut, message

from .. import services
from ..models import Category, Price, PriceGroup, Product, StockItem, Warehouse
from ..schemas import (
    CatalogIn,
    CatalogsOut,
    CategoriesOut,
    CategoryIn,
    GeneralOut,
    NameIn,
    PriceGroupIn,
    PriceGroupsOut,
    PriceGroupUpdateIn,
    SourceIn,
    WarehousesOut,
    WarehouseUpdateIn,
)

router = Router(
    auth=panel(orders_panel=True, section="inventory_settings", setup=services.ensure_setup),
    tags=["inventory: ustawienia"],
)


def options(queryset):
    return [{"id": obj.id, "name": obj.name} for obj in queryset]


# --- Ogólne (źródła zamówień) -------------------------------------------------------------------


@router.get("/general", response=GeneralOut)
def general(request):
    return {
        "warehouses": options(services.warehouses(request.account)),
        "sources": services.source_settings(request.account),
    }


@router.patch("/sources", response=MessageOut)
def update_source(request, payload: SourceIn):
    warehouse = (
        get_object_or_404(Warehouse, account=request.account, pk=payload.warehouse_id) if payload.warehouse_id else None
    )
    services.update_source_setting(request.account, payload.source, enabled=payload.enabled, warehouse=warehouse)
    if warehouse:
        return message("Zapisano ustawienia.")
    return message("Włączono rezerwacje." if payload.enabled else "Wyłączono rezerwacje.")


# --- Katalogi -----------------------------------------------------------------------------------


@router.get("/catalogs", response=CatalogsOut)
def list_catalogs(request):
    account = request.account
    products = dict(
        Product.objects.main()
        .filter(account=account)
        .values("catalog_id")
        .annotate(n=Count("id"))
        .values_list("catalog_id", "n")
    )
    catalogs = services.catalogs(account).prefetch_related("warehouses", "price_groups")
    return {
        "catalogs": [
            {
                "id": c.id,
                "name": c.name,
                "products": products.get(c.id, 0),
                "warehouse_ids": [w.id for w in c.warehouses.all()],
                "price_group_ids": [g.id for g in c.price_groups.all()],
            }
            for c in catalogs
        ],
        "warehouses": options(services.warehouses(account)),
        "priceGroups": [{"id": g.id, "name": g.name, "currency": g.currency} for g in services.price_groups(account)],
    }


@router.post("/catalogs", response=MessageOut)
def create_catalog(request, payload: CatalogIn):
    services.save_catalog(request.account, None, **payload.dict())
    return message("Dodano katalog.")


@router.patch("/catalogs/{catalog_id}", response=MessageOut)
def update_catalog(request, catalog_id: int, payload: CatalogIn):
    catalog = get_object_or_404(services.catalogs(request.account), pk=catalog_id)
    services.save_catalog(request.account, catalog, **payload.dict())
    return message("Zapisano katalog.")


@router.delete("/catalogs/{catalog_id}", response=MessageOut)
def delete_catalog(request, catalog_id: int):
    catalog = get_object_or_404(services.catalogs(request.account), pk=catalog_id)
    services.delete_catalog(request.account, catalog)
    return message(f"Usunięto katalog „{catalog.name}”.")


# --- Magazyny -----------------------------------------------------------------------------------


@router.get("/warehouses", response=WarehousesOut)
def list_warehouses(request):
    warehouses = list(services.warehouses(request.account).prefetch_related("catalogs"))
    units = dict(
        StockItem.objects.filter(warehouse__in=warehouses)
        .values("warehouse_id")
        .annotate(n=Sum("on_hand"))
        .values_list("warehouse_id", "n")
    )
    return {
        "warehouses": [
            {
                "id": w.id,
                "name": w.name,
                "units": units.get(w.id, 0),
                "strict_control": w.strict_control,
                "catalogs": options(sorted(w.catalogs.all(), key=lambda c: (c.position, c.id))),
            }
            for w in warehouses
        ]
    }


@router.post("/warehouses", response=MessageOut)
def create_warehouse(request, payload: NameIn):
    services.create_warehouse(request.account, payload.name)
    return message("Dodano magazyn.")


@router.patch("/warehouses/{warehouse_id}", response=MessageOut)
def update_warehouse(request, warehouse_id: int, payload: WarehouseUpdateIn):
    warehouse = get_object_or_404(Warehouse, account=request.account, pk=warehouse_id)
    if payload.strict_control is not None:
        services.set_strict_control(warehouse, payload.strict_control)
        return message("Włączono ścisłą kontrolę." if payload.strict_control else "Wyłączono ścisłą kontrolę.")
    services.rename_warehouse(warehouse, payload.name)
    return message("Zapisano nazwę magazynu.")


@router.delete("/warehouses/{warehouse_id}", response=MessageOut)
def delete_warehouse(request, warehouse_id: int):
    warehouse = get_object_or_404(Warehouse, account=request.account, pk=warehouse_id)
    services.delete_warehouse(request.account, warehouse)
    return message(f"Usunięto magazyn „{warehouse.name}”.")


# --- Grupy cenowe (w panelu: „Ceny”) ------------------------------------------------------------


@router.get("/prices", response=PriceGroupsOut)
def list_price_groups(request):
    account = request.account
    priced = dict(
        Price.objects.filter(account=account)
        .values("price_group_id")
        .annotate(n=Count("id"))
        .values_list("price_group_id", "n")
    )
    groups = services.price_groups(account).prefetch_related("catalogs")
    return {
        "priceGroups": [
            {
                "id": g.id,
                "name": g.name,
                "currency": g.currency,
                "default": g.default,
                "priced": priced.get(g.id, 0),
                "catalogs": options(sorted(g.catalogs.all(), key=lambda c: (c.position, c.id))),
            }
            for g in groups
        ],
        "sellable": Product.objects.sellable().filter(account=account).count(),
        "currencies": PriceGroup.CURRENCIES,
    }


@router.post("/prices", response=MessageOut)
def create_price_group(request, payload: PriceGroupIn):
    services.create_price_group(request.account, payload.name, payload.currency)
    return message("Dodano grupę cenową.")


@router.patch("/prices/{group_id}", response=MessageOut)
def update_price_group(request, group_id: int, payload: PriceGroupUpdateIn):
    group = get_object_or_404(services.price_groups(request.account), pk=group_id)
    if payload.default:
        services.make_default(group)
        return message("Ustawiono domyślną grupę cenową.")
    services.update_price_group(group, payload.name, payload.currency)
    return message("Zapisano grupę cenową.")


@router.delete("/prices/{group_id}", response=MessageOut)
def delete_price_group(request, group_id: int):
    group = get_object_or_404(services.price_groups(request.account), pk=group_id)
    services.delete_price_group(group)
    return message(f"Usunięto grupę cenową „{group.name}”.")


# --- Kategorie ----------------------------------------------------------------------------------


@router.get("/categories", response=CategoriesOut)
def list_categories(request):
    account = request.account
    rows = services.categories_with_paths(account)
    products = dict(
        Product.objects.filter(account=account, category__isnull=False)
        .values("category_id")
        .annotate(n=Count("id"))
        .values_list("category_id", "n")
    )
    return {
        "categories": [
            {
                "id": c.id,
                "name": c.name,
                "path": path,
                "catalog_id": c.catalog_id,
                "parent_id": c.parent_id,
                "source": Category.SOURCE_LABELS.get(c.source, c.source.title()),
                "products": products.get(c.id, 0),
            }
            for c, path in rows
        ],
        "catalogs": options(services.catalogs(account)),
    }


def _category_refs(request, payload: CategoryIn):
    catalog = (
        get_object_or_404(services.catalogs(request.account), pk=payload.catalog_id) if payload.catalog_id else None
    )
    parent = get_object_or_404(Category, account=request.account, pk=payload.parent_id) if payload.parent_id else None
    return catalog, parent


@router.post("/categories", response=MessageOut)
def create_category(request, payload: CategoryIn):
    catalog, parent = _category_refs(request, payload)
    services.save_category(request.account, None, name=payload.name, catalog=catalog, parent=parent)
    return message("Dodano kategorię.")


@router.patch("/categories/{category_id}", response=MessageOut)
def update_category(request, category_id: int, payload: CategoryIn):
    category = get_object_or_404(Category, account=request.account, pk=category_id)
    catalog, parent = _category_refs(request, payload)
    services.save_category(request.account, category, name=payload.name, catalog=catalog, parent=parent)
    return message("Zapisano kategorię.")


@router.delete("/categories/{category_id}", response=MessageOut)
def delete_category(request, category_id: int):
    category = get_object_or_404(Category, account=request.account, pk=category_id)
    services.delete_category(category)
    return message(f"Usunięto kategorię „{category.name}”.")
