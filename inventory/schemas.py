"""Schematy wejścia i wyjścia API ustawień inventory (Rails: parametry i propsy Inertii w kontrolerach)."""

from typing import Literal

from ninja import Schema
from pydantic import ConfigDict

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
    products: int
    warehouse_ids: list[int]
    price_group_ids: list[int]


class PriceGroupOption(Option):
    currency: str


class CatalogsOut(Schema):
    catalogs: list[CatalogRow]
    warehouses: list[Option]
    priceGroups: list[PriceGroupOption]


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


class NameIn(Schema):
    name: str = ""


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
    priceGroups: list[PriceGroupRow]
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
    source: str
    products: int


class CategoriesOut(Schema):
    categories: list[CategoryRow]
    catalogs: list[Option]


class CategoryIn(Schema):
    name: str = ""
    catalog_id: OptionalId = None
    parent_id: OptionalId = None


# --- Produkty i warianty ------------------------------------------------------------------------

Text = str | int | float | None


class ParameterIn(Schema):
    name: str | None = ""
    value: str | None = ""


class CardIn(Schema):
    """Pola karty produktu albo wariantu (Rails: CARD_PARAMS). Pola pominięte nie są zmieniane;
    u wariantu null w polu dziedziczonym = wartość z produktu głównego."""

    name: str | None = None
    sku: str | None = None
    ean: str | None = None
    manufacturer: str | None = None
    category_id: Text = None
    description: str | None = None
    description_extra_1: str | None = None
    description_extra_2: str | None = None
    description_extra_3: str | None = None
    status: str | None = None
    tax_rate: Text = None
    length_cm: Text = None
    width_cm: Text = None
    height_cm: Text = None
    weight_kg: Text = None
    price_inputs: dict[str, Text] | None = None
    parameters: list[ParameterIn] | None = None
    catalog_id: int | None = None


class ProductIn(Schema):
    product: CardIn
    stock: dict[str, Text] | None = None


class VariantIn(Schema):
    variant: CardIn
    stock: dict[str, Text] | None = None


class CreatedOut(Schema):
    message: str
    id: int


class BulkIn(Schema):
    """Akcja na zaznaczonych (`ids`) albo wszystkich pasujących do listy (`all` + parametry listy jako pola extra)."""

    model_config = ConfigDict(extra="allow")

    operation: str
    new_status: str | None = None
    ids: list[int] = []
    all: bool = False
    excluded_ids: list[int] = []


class PriceIn(Schema):
    price_group_id: int
    price: Text = None


class AvailableIn(Schema):
    warehouse_id: int
    available: Text = None


class ImagePositionIn(Schema):
    position: int
