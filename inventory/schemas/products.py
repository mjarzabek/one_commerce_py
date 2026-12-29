"""Schematy produktów i wariantów: lista, karta, historia, akcje."""

import re
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from ninja import Field, Schema
from pydantic import BeforeValidator, ConfigDict, ValidationError, WithJsonSchema, model_validator

from core.money import MoneyIn, MoneyOut, to_cents
from core.schemas import BlankAsNone, OptionalId, error_message

from ..models import Movement, Product
from .settings import Option, PriceGroupOption

# --- Zapis karty --------------------------------------------------------------------------------

MAX_STOCK = 1_000_000_000  # z zapasem na rezerwacje - kolumny ze stanem to IntegerField
MAX_DIMENSION = 1_000_000  # cm albo kg

ShortText = Annotated[str, Field(max_length=255), error_message("Wpisz najwyżej 255 znaków")]
TaxRate = Annotated[int, Field(ge=0, le=100), error_message("Stawka VAT musi być w zakresie 0-100")]
Dimension = Annotated[Decimal, Field(ge=0, le=MAX_DIMENSION), error_message("Podaj liczbę, np. 12,5")]
Stock = Annotated[int, Field(ge=0, le=MAX_STOCK), error_message("Podaj stan (0 lub więcej)")]


class ParameterIn(Schema):
    name: str = ""
    value: str = ""


class CardIn(Schema):
    """Karta produktu albo wariantu. Pola pominięte nie są zmieniane;
    u wariantu null w polu dziedziczonym = wartość z produktu głównego."""

    name: ShortText | None = None
    sku: ShortText | None = None
    ean: ShortText | None = None
    manufacturer: ShortText | None = None
    category_id: int | None = None
    description: str | None = None
    description_extra_1: str | None = None
    description_extra_2: str | None = None
    description_extra_3: str | None = None
    status: Product.Status | None = None
    tax_rate: TaxRate | None = None
    length_cm: Dimension | None = None
    width_cm: Dimension | None = None
    height_cm: Dimension | None = None
    weight_kg: Dimension | None = None
    parameters: list[ParameterIn] | None = None
    # {price_group_id: cena}, null usuwa cenę z grupy
    prices: dict[int, MoneyIn | None] = {}
    # {warehouse_id: sztuki „na stanie”}
    stock: dict[int, Stock] = {}


class ProductCreateIn(CardIn):
    catalog_id: int | None = None


# --- Parametry listy ----------------------------------------------------------------------------


def _filter_text(value):
    return (value.strip() or None) if isinstance(value, str) else value


def _filter_cents(value):
    """Kwota wpisana w filtr może mieć odstępy i przecinek („1 299,90”), bo trafia do adresu bez zmian."""
    if isinstance(value, str):
        value = re.sub(r"\s", "", value).replace(",", ".")
    return None if value in (None, "") else to_cents(value)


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
    """Parametry z adresu. Adres może być stary albo wpisany ręcznie, więc nieprawidłowa wartość to nie błąd,
    tylko wartość domyślna (akcje masowe - BulkIn - są ścisłe)."""

    # „all” - świadomie wszystkie magazyny; pominięty - magazyn z zapamiętanego widoku.
    warehouse_id: Annotated[int | Literal["all"] | None, BlankAsNone] = None
    page: int = Field(1, ge=1)

    @model_validator(mode="wrap")
    @classmethod
    def _defaults_for_invalid(cls, data, handler):
        try:
            return handler(data)
        except ValidationError as error:
            invalid = {e["loc"][0] for e in error.errors()}
            return handler(data | {name: cls.model_fields[name].default for name in invalid})


class BulkIn(ProductListing):
    """Akcja na zaznaczonych (`ids`) albo wszystkich pasujących do listy (`all` + parametry listy).

    Nieznane pole to błąd: pominięty filtr objąłby akcją więcej produktów, niż widać na liście."""

    model_config = ConfigDict(extra="forbid")

    operation: Literal["delete", "status"]
    new_status: Product.Status | None = None
    ids: list[int] = []
    all: bool = False
    excluded_ids: list[int] = []


class BulkOut(Schema):
    count: int


# --- Edycja z listy i pojedyncze akcje ----------------------------------------------------------


class PriceIn(Schema):
    price_group_id: int
    price: MoneyIn | None  # null usuwa cenę z grupy


class PriceOut(Schema):
    price_group_id: int
    price: MoneyOut | None


class AvailableIn(Schema):
    warehouse_id: int
    available: Stock


class StockLevelOut(Schema):
    warehouse_id: int
    on_hand: int
    reserved: int
    available: int


class ImagePositionIn(Schema):
    position: int


class ReservationStatusOut(Schema):
    id: int
    # Nie Reservation.Status: w OpenAPI typ o nazwie „Status” to już status produktu.
    status: Literal["active", "fulfilled", "released"]


# --- Lista --------------------------------------------------------------------------------------


class VariantRowOut(Schema):
    """`price_min` i `price_max` - najniższa i najwyższa cena wariantów; przy jednym produkcie takie same."""

    id: int
    name: str
    sku: str | None
    ean: str | None
    price_min: MoneyOut | None
    price_max: MoneyOut | None
    stock: int
    reserved: int
    sellable: bool


class ProductRowOut(VariantRowOut):
    status: Product.Status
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
    filters: dict[str, str]
    view: ListViewOut
    catalogs: list[Option]
    catalog: Option
    warehouses: list[ListWarehouse]
    price_groups: list[PriceGroupOption]
    currency: str  # waluta grupy, z której są ceny


# --- Karta --------------------------------------------------------------------------------------


class ParameterOut(Schema):
    name: str
    value: str


class ImageOut(Schema):
    id: int
    url: str
    name: str


class ImagesAddedOut(Schema):
    """`errors` - odrzucone pliki („plik.jpg: jest za duży…”)."""

    images: list[ImageOut]
    added: int
    errors: list[str]


class FormPriceGroup(PriceGroupOption):
    default: bool


class CategoryOption(Schema):
    id: int
    path: str
    catalog_id: int | None


class InheritableFields(Schema):
    """Pola, które wariant dziedziczy; null = wartość z produktu głównego."""

    tax_rate: int | None
    parameters: list[ParameterOut]
    manufacturer: str | None
    category_id: int | None
    description: str | None
    description_extra_1: str | None
    description_extra_2: str | None
    description_extra_3: str | None
    length_cm: str | None
    width_cm: str | None
    height_cm: str | None
    weight_kg: str | None


class CardOut(InheritableFields):
    """Wartości pól formularza. Nowy produkt i wariant nie mają jeszcze `id`."""

    id: int | None
    catalog_id: int
    name: str
    sku: str | None
    ean: str | None
    status: Product.Status
    prices: dict[int, MoneyOut | None]
    has_variants: bool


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
    reason: Movement.Reason
    warehouse: str | None
    description: str | None
    user: str | None
    created_at: datetime


class PriceChangeOut(Schema):
    """`before` = null - ceny nie było, `after` = null - cena usunięta."""

    id: int
    product: str | None
    price_group: str
    currency: str
    before: MoneyOut | None
    after: MoneyOut | None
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
    price_changes: list[PriceChangeOut]
    reservations: list[ReservationOut]
    limit: int


class SummaryOut(Schema):
    """Wartości wyliczone z wariantów albo produktu prostego; ceny z domyślnej grupy katalogu."""

    available: int
    price_min: MoneyOut | None
    price_max: MoneyOut | None
    price_group: PriceGroupOption


class LevelOut(Schema):
    on_hand: int
    reserved: int


class CardVariantOut(Schema):
    id: int
    name: str
    sku: str | None
    ean: str | None
    price: MoneyOut | None
    available: int
    levels: dict[int, LevelOut]


class FormOut(Schema):
    """Wspólne dane formularza produktu i wariantu."""

    catalog: Option
    categories: list[CategoryOption]
    price_groups: list[FormPriceGroup]
    tax_rates: list[int]


class ProductFormOut(FormOut):
    product: CardOut
    catalogs: list[Option]
    catalog_price_groups: dict[int, list[int]]


class ProductCardOut(ProductFormOut):
    """Produkt z wariantami nie ma własnego stanu (`stock` = null), za to listę wariantów i ich stanów
    w magazynach (`warehouses`)."""

    images: list[ImageOut]
    activity: ActivityOut
    reservations_enabled: bool
    summary: SummaryOut
    stock: StockOut | None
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
    reservations_enabled: bool
    siblings: list[Option]
