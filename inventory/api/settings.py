"""Ustawienia sekcji „Produkty”: źródła zamówień, katalogi, magazyny, grupy cenowe i kategorie."""

from django.shortcuts import get_object_or_404
from ninja import Router, Status

from core.schemas import NameIn
from panel.auth import panel

from .. import selectors, services
from ..models import Category, PriceGroup, Product, Warehouse
from ..schemas.settings import (
    CatalogIn,
    CatalogRow,
    CatalogsOut,
    CatalogUpdateIn,
    CategoriesOut,
    CategoryIn,
    CategoryRow,
    CategoryUpdateIn,
    GeneralOut,
    PriceGroupIn,
    PriceGroupRow,
    PriceGroupsOut,
    PriceGroupUpdateIn,
    SourceIn,
    SourceSettingOut,
    WarehouseRow,
    WarehousesOut,
    WarehouseUpdateIn,
)
from ..selectors import settings as rows

router = Router(
    auth=panel(orders_panel=True, section="inventory_settings"),
    tags=["inventory: ustawienia"],
)


# --- Ogólne (źródła zamówień) -------------------------------------------------------------------


@router.get("/general", response=GeneralOut)
def general(request):
    return {
        "warehouses": selectors.warehouses(request.account),
        "sources": selectors.source_settings(request.account),
    }


@router.patch("/sources", response=SourceSettingOut)
def update_source(request, payload: SourceIn):
    warehouse = (
        get_object_or_404(Warehouse, account=request.account, pk=payload.warehouse_id) if payload.warehouse_id else None
    )
    services.update_source_setting(request.account, payload.source, enabled=payload.enabled, warehouse=warehouse)
    return selectors.source_settings(request.account)[payload.source]


# --- Katalogi -----------------------------------------------------------------------------------


@router.get("/catalogs", response=CatalogsOut)
def list_catalogs(request):
    return {
        "catalogs": rows.catalog_rows(request.account),
        "warehouses": selectors.warehouses(request.account),
        "price_groups": selectors.price_groups(request.account),
    }


@router.post("/catalogs", response=CatalogRow)
def create_catalog(request, payload: CatalogIn):
    catalog = services.save_catalog(request.account, None, **payload.dict())
    return rows.catalog_rows(request.account).get(pk=catalog.pk)


@router.patch("/catalogs/{catalog_id}", response=CatalogRow)
def update_catalog(request, catalog_id: int, payload: CatalogUpdateIn):
    catalog = get_object_or_404(selectors.catalogs(request.account), pk=catalog_id)
    current = {
        "name": catalog.name,
        "warehouse_ids": list(catalog.warehouses.values_list("id", flat=True)),
        "price_group_ids": list(catalog.price_groups.values_list("id", flat=True)),
    }
    services.save_catalog(request.account, catalog, **current | payload.dict(exclude_unset=True))
    return rows.catalog_rows(request.account).get(pk=catalog.pk)


@router.delete("/catalogs/{catalog_id}", response={204: None})
def delete_catalog(request, catalog_id: int):
    catalog = get_object_or_404(selectors.catalogs(request.account), pk=catalog_id)
    services.delete_catalog(request.account, catalog)
    return Status(204, None)


# --- Magazyny -----------------------------------------------------------------------------------


@router.get("/warehouses", response=WarehousesOut)
def list_warehouses(request):
    return {"warehouses": rows.warehouse_rows(request.account)}


@router.post("/warehouses", response=WarehouseRow)
def create_warehouse(request, payload: NameIn):
    warehouse = services.create_warehouse(request.account, payload.name)
    return rows.warehouse_rows(request.account).get(pk=warehouse.pk)


@router.patch("/warehouses/{warehouse_id}", response=WarehouseRow)
def update_warehouse(request, warehouse_id: int, payload: WarehouseUpdateIn):
    warehouse = get_object_or_404(Warehouse, account=request.account, pk=warehouse_id)
    if payload.name is not None:
        services.rename_warehouse(warehouse, payload.name)
    if payload.strict_control is not None:
        services.set_strict_control(warehouse, payload.strict_control)
    return rows.warehouse_rows(request.account).get(pk=warehouse.pk)


@router.delete("/warehouses/{warehouse_id}", response={204: None})
def delete_warehouse(request, warehouse_id: int):
    warehouse = get_object_or_404(Warehouse, account=request.account, pk=warehouse_id)
    services.delete_warehouse(request.account, warehouse)
    return Status(204, None)


# --- Grupy cenowe (w panelu: „Ceny”) ------------------------------------------------------------


@router.get("/prices", response=PriceGroupsOut)
def list_price_groups(request):
    return {
        "price_groups": rows.price_group_rows(request.account),
        "sellable": Product.objects.sellable().filter(account=request.account).count(),
        "currencies": PriceGroup.CURRENCIES,
    }


@router.post("/prices", response=PriceGroupRow)
def create_price_group(request, payload: PriceGroupIn):
    group = services.create_price_group(request.account, payload.name, payload.currency)
    return rows.price_group_rows(request.account).get(pk=group.pk)


@router.patch("/prices/{group_id}", response=PriceGroupRow)
def update_price_group(request, group_id: int, payload: PriceGroupUpdateIn):
    group = get_object_or_404(selectors.price_groups(request.account), pk=group_id)
    services.update_price_group(group, name=payload.name, currency=payload.currency)
    if payload.default:
        services.make_default(group)
    return rows.price_group_rows(request.account).get(pk=group.pk)


@router.delete("/prices/{group_id}", response={204: None})
def delete_price_group(request, group_id: int):
    services.delete_price_group(get_object_or_404(selectors.price_groups(request.account), pk=group_id))
    return Status(204, None)


# --- Kategorie ----------------------------------------------------------------------------------


@router.get("/categories", response=CategoriesOut)
def list_categories(request):
    return {
        "categories": rows.category_rows(request.account),
        "catalogs": selectors.catalogs(request.account),
    }


def _category_refs(request, catalog_id, parent_id):
    catalog = get_object_or_404(selectors.catalogs(request.account), pk=catalog_id) if catalog_id else None
    parent = get_object_or_404(Category, account=request.account, pk=parent_id) if parent_id else None
    return catalog, parent


@router.post("/categories", response=CategoryRow)
def create_category(request, payload: CategoryIn):
    catalog, parent = _category_refs(request, payload.catalog_id, payload.parent_id)
    category = services.save_category(request.account, None, name=payload.name, catalog=catalog, parent=parent)
    return rows.category_row(request.account, category.pk)


@router.patch("/categories/{category_id}", response=CategoryRow)
def update_category(request, category_id: int, payload: CategoryUpdateIn):
    category = get_object_or_404(Category, account=request.account, pk=category_id)
    current = {"name": category.name, "catalog_id": category.catalog_id, "parent_id": category.parent_id}
    fields = current | payload.dict(exclude_unset=True)
    catalog, parent = _category_refs(request, fields["catalog_id"], fields["parent_id"])
    services.save_category(request.account, category, name=fields["name"], catalog=catalog, parent=parent)
    return rows.category_row(request.account, category.pk)


@router.delete("/categories/{category_id}", response={204: None})
def delete_category(request, category_id: int):
    services.delete_category(get_object_or_404(Category, account=request.account, pk=category_id))
    return Status(204, None)
