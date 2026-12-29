"""Schematy ustawień produktów: źródła, katalogi, magazyny, grupy cenowe, kategorie."""

from typing import Literal

from ninja import Field, Schema

from core.schemas import OptionalId


class Option(Schema):
    id: int
    name: str


# --- Ogólne -------------------------------------------------------------------------------------


class SourceSettingOut(Schema):
    enabled: bool
    warehouse_id: int | None


class GeneralOut(Schema):
    warehouses: list[Option]
    sources: dict[str, SourceSettingOut]


class SourceIn(Schema):
    source: Literal["live", "ecommerce", "manual"]
    enabled: bool | None = None
    warehouse_id: OptionalId = None


# --- Katalogi -----------------------------------------------------------------------------------


class CatalogRow(Schema):
    id: int
    name: str
    products: int = Field(validation_alias="product_count")
    warehouse_ids: list[int]
    price_group_ids: list[int]

    @staticmethod
    def resolve_warehouse_ids(catalog):
        return [w.id for w in catalog.warehouses.all()]

    @staticmethod
    def resolve_price_group_ids(catalog):
        return [g.id for g in catalog.price_groups.all()]


class PriceGroupOption(Option):
    currency: str


class CatalogsOut(Schema):
    catalogs: list[CatalogRow]
    warehouses: list[Option]
    price_groups: list[PriceGroupOption]


class CatalogIn(Schema):
    name: str = ""
    warehouse_ids: list[int] = []
    price_group_ids: list[int] = []


# --- Magazyny -----------------------------------------------------------------------------------


class WarehouseRow(Schema):
    id: int
    name: str
    units: int
    strict_control: bool
    catalogs: list[Option]


class WarehousesOut(Schema):
    warehouses: list[WarehouseRow]


class WarehouseUpdateIn(Schema):
    """PATCH: `name` (zmiana nazwy) albo `strict_control` (ścisła kontrola magazynowa)."""

    name: str | None = None
    strict_control: bool | None = None


# --- Grupy cenowe -------------------------------------------------------------------------------


class PriceGroupRow(Schema):
    id: int
    name: str
    currency: str
    default: bool
    priced: int
    catalogs: list[Option]


class PriceGroupsOut(Schema):
    price_groups: list[PriceGroupRow]
    sellable: int
    currencies: list[str]


class PriceGroupIn(Schema):
    name: str = ""
    currency: str = "PLN"


class PriceGroupUpdateIn(Schema):
    """PATCH: `default=true` (ustaw jako domyślną) albo nazwa i waluta."""

    name: str | None = None
    currency: str | None = None
    default: bool | None = None


# --- Kategorie ----------------------------------------------------------------------------------


class CategoryRow(Schema):
    id: int
    name: str
    path: str
    catalog_id: int | None
    parent_id: int | None
    source: str  # "manual" albo kanał, z którego pochodzi, np. "allegro"
    products: int


class CategoriesOut(Schema):
    categories: list[CategoryRow]
    catalogs: list[Option]


class CategoryIn(Schema):
    name: str = ""
    catalog_id: OptionalId = None
    parent_id: OptionalId = None
