"""Schematy produktów i wariantów: lista, karta, historia, akcje."""

from datetime import datetime
from typing import Annotated, Literal

from ninja import Field, Schema
from pydantic import BeforeValidator, ConfigDict, WithJsonSchema
from pydantic_core import PydanticCustomError

from core.schemas import BlankAsNone, OptionalId

from ..models import Product
from ..money import parse_money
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
    category_id: OptionalId = None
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
    price_inputs: dict[int, Text] | None = None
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


# --- Parametry listy ----------------------------------------------------------------------------


def _filter_text(value):
    return (value.strip() or None) if isinstance(value, str) else value


def _filter_cents(value):
    """Filtr ceny przyjmuje też zapis „1 299,90”, dlatego nie jest to MoneyIn."""
    if value is None or value == "":
        return None
    cents = parse_money(value)
    if cents is None:
        raise PydanticCustomError("money", "Podaj kwotę, np. 99.90")
    return cents


def _digits_to_int(value):
    """Literal nie zamienia tekstu z adresu („25”) na liczbę."""
    return int(value) if isinstance(value, str) and value.isdecimal() else value


FilterText = Annotated[str | None, BeforeValidator(_filter_text)]
FilterCents = Annotated[
    int | None,
    BeforeValidator(_filter_cents),
    WithJsonSchema({"anyOf": [{"type": "string", "example": "99.90"}, {"type": "null"}]}),
]
FilterNumber = Annotated[int | None, BlankAsNone]


class ProductFilters(Schema):
    """Które produkty. Produkt wariantowy pasuje, gdy pasuje on albo którykolwiek wariant."""

    q: FilterText = None
    sku: FilterText = None
    ean: FilterText = None
    price_min: FilterCents = None
    price_max: FilterCents = None
    stock_min: FilterNumber = None
    stock_max: FilterNumber = None
    status: Annotated[Product.Status | None, BlankAsNone] = None
    kind: Annotated[Literal["simple", "variants"] | None, BlankAsNone] = None


class ProductListing(ProductFilters):
    """Które produkty i jak pokazane. Magazyn i grupa cenowa decydują, z czego liczone są „Stan” i „Cena”."""

    catalog_id: OptionalId = None
    warehouse_id: OptionalId = None
    price_group_id: OptionalId = None
    sort: Literal["id", "name", "sku", "price", "stock", "created_at"] = "name"
    dir: Literal["asc", "desc"] = "asc"
    per: Annotated[Literal[25, 50, 100], BeforeValidator(_digits_to_int)] = 50


class ProductPageQuery(ProductListing):
    page: int = Field(1, ge=1)


class BulkIn(ProductListing):
    """Akcja na zaznaczonych (`ids`) albo wszystkich pasujących do listy (`all` + parametry listy).

    Nieznane pole to błąd: pominięty filtr objąłby akcją więcej produktów, niż widać na liście."""

    model_config = ConfigDict(extra="forbid")

    operation: str
    new_status: str | None = None
    ids: list[int] = []
    all: bool = False
    excluded_ids: list[int] = []


# --- Edycja z listy -----------------------------------------------------------------------------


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
