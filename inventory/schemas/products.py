"""Schematy produktów i wariantów: lista, karta, historia, akcje."""

from datetime import datetime
from typing import Literal

from ninja import Schema
from pydantic import ConfigDict

from .settings import Option, PriceGroupOption

Text = str | int | float | None


class ParameterIn(Schema):
    name: str | None = ""
    value: str | None = ""


class CardIn(Schema):
    """Pola karty produktu albo wariantu. Pola pominięte nie są zmieniane;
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


# --- Lista --------------------------------------------------------------------------------------


class ProductRowBase(Schema):
    id: int
    name: str
    sku: str | None
    ean: str | None
    price: str | None
    stock: int
    sellable: bool
    reserved: int
    priceInput: str | None


class VariantRowOut(ProductRowBase):
    pass


class ProductRowOut(ProductRowBase):
    status: str
    image: str | None
    variants: list[VariantRowOut]


class PaginationOut(Schema):
    page: int
    pages: int
    per: int
    total: int


class ListViewOut(Schema):
    """Sposób wyświetlania listy, z którym policzono odpowiedź."""

    q: str
    catalog_id: int
    warehouse_id: int | None
    price_group_id: int
    sort: str
    dir: Literal["asc", "desc"]
    per: int


class ListWarehouse(Option):
    strict_control: bool


class ProductListOut(Schema):
    products: list[ProductRowOut]
    pagination: PaginationOut
    filterSchema: list[dict]
    filters: dict[str, str]
    view: ListViewOut
    catalogs: list[Option]
    catalog: Option
    warehouses: list[ListWarehouse]
    statuses: dict[str, str]
    priceGroups: list[PriceGroupOption]


# --- Karta --------------------------------------------------------------------------------------


class ParameterOut(Schema):
    name: str
    value: str


class ImageOut(Schema):
    id: int
    url: str
    name: str


class FormPriceGroup(PriceGroupOption):
    default: bool


class CategoryOption(Schema):
    id: int
    path: str
    catalog_id: int | None


class InheritableFields(Schema):
    """Pola, które wariant dziedziczy; null = wartość z produktu głównego."""

    tax_rate: str
    parameters: list[ParameterOut]
    manufacturer: str
    category_id: str
    description: str | None
    description_extra_1: str | None
    description_extra_2: str | None
    description_extra_3: str | None
    length_cm: str
    width_cm: str
    height_cm: str
    weight_kg: str


class CardOut(InheritableFields):
    """Wartości pól formularza. Nowy produkt i wariant nie mają jeszcze `id`."""

    id: int | None
    catalog_id: int
    name: str
    sku: str
    ean: str
    status: str
    prices: dict[str, str | None]
    hasVariants: bool


class InheritedOut(InheritableFields):
    images: list[ImageOut]


class StockWarehouse(Option):
    on_hand: int
    reserved: int
    strict_control: bool


class StockOut(Schema):
    warehouses: list[StockWarehouse]


class MovementOut(Schema):
    id: int
    product: str | None
    quantity: int
    before: int
    after: int
    reason: str
    warehouse: str | None
    description: str | None
    user: str | None
    created_at: datetime


class PriceChangeOut(Schema):
    id: int
    product: str | None
    priceGroup: str
    before: str | None
    after: str
    direction: Literal["set", "up", "down"]
    user: str | None
    created_at: datetime


class ReservationOut(Schema):
    id: int
    product: str | None
    quantity: int
    warehouse: str | None
    holder: str
    created_at: datetime


class ActivityOut(Schema):
    """Historia i rezerwacje; `product` - nazwa wariantu, gdy to karta produktu z wariantami."""

    movements: list[MovementOut]
    priceChanges: list[PriceChangeOut]
    reservations: list[ReservationOut]
    limit: int


class SummaryOut(Schema):
    available: int
    price: str | None
    priceGroup: str


class LevelOut(Schema):
    on_hand: int
    reserved: int


class CardVariantOut(Schema):
    id: int
    name: str
    sku: str | None
    ean: str | None
    price: str | None
    available: int
    levels: dict[str, LevelOut]


class FormOut(Schema):
    """Wspólne dane formularza produktu i wariantu."""

    catalog: Option
    categories: list[CategoryOption]
    priceGroups: list[FormPriceGroup]
    statuses: dict[str, str]
    taxRates: list[str]


class ProductFormOut(FormOut):
    product: CardOut
    catalogs: list[Option]
    catalogPriceGroups: dict[str, list[int]]


class ProductCardOut(ProductFormOut):
    images: list[ImageOut]
    activity: ActivityOut
    reservationsEnabled: bool
    summary: SummaryOut


class SimpleProductCardOut(ProductCardOut):
    stock: StockOut


class VariantProductCardOut(ProductCardOut):
    """Produkt z wariantami: bez własnego stanu, za to z listą wariantów i ich stanami w magazynach."""

    variants: list[CardVariantOut]
    warehouses: list[Option]


class ParentOut(Schema):
    id: int
    name: str
    sku: str | None


class VariantFormOut(FormOut):
    variant: CardOut
    parent: ParentOut
    inherited: InheritedOut


class VariantCardOut(VariantFormOut):
    images: list[ImageOut]
    stock: StockOut
    activity: ActivityOut
    reservationsEnabled: bool
    siblings: list[Option]
