"""Schematy listy i karty zamówienia. Kwoty to tekst z kropką („99.90”, core/money.py), w walucie
zamówienia (`currency`)."""

from datetime import datetime
from typing import Annotated, Literal

from ninja import Field, Schema
from pydantic import WithJsonSchema, WrapValidator
from pydantic_core import PydanticCustomError

from core.money import MoneyIn, MoneyOut
from inventory import stock

from ..models import FieldKind, Order, StatusColor

StockState = Literal["deducted", "returned", "reserved", "cancelled", "none"]


# --- Parametry listy ----------------------------------------------------------------------------


class OrderFilters(Schema):
    """Które zamówienia. `cod` w płatności to pobranie, na które nic jeszcze nie wpłacono."""

    q: str = ""
    status: int | None = None
    group: int | None = None
    source: Order.Source | None = None
    payment: Literal["unpaid", "partial", "paid", "overpaid", "cod"] | None = None
    shipping: str | None = None
    total_min: MoneyIn | None = None
    total_max: MoneyIn | None = None


class OrderListing(OrderFilters):
    """Które zamówienia i w jakiej kolejności."""

    sort: Literal["placed_at", "number", "customer", "total"] = "placed_at"
    dir: Literal["asc", "desc"] = "desc"


class OrderPageQuery(OrderListing):
    page: int = Field(1, ge=1)
    per: int = Field(50, ge=1, le=100)


# --- Statusy ------------------------------------------------------------------------------------


class StatusOut(Schema):
    id: int
    name: str
    color: StatusColor


class StatusNodeOut(StatusOut):
    default: bool
    status_group_id: int | None
    count: int


class StatusGroupOut(Schema):
    id: int
    name: str
    statuses: list[StatusNodeOut]


class StatusTreeOut(Schema):
    """Grupy ze statusami w kolejności z ustawień i statusy bez grupy. `count` - liczba zamówień."""

    groups: list[StatusGroupOut]
    ungrouped: list[StatusNodeOut]


# --- Zamówienie ---------------------------------------------------------------------------------


class OrderBaseOut(Schema):
    id: int
    number: str
    placed_at: datetime
    source: Order.Source
    source_channel: str | None
    customer_name: str | None
    customer_email: str | None
    customer_phone: str | None
    status: StatusOut
    currency: str
    total: MoneyOut = Field(validation_alias="total_cents")
    paid: MoneyOut = Field(validation_alias="paid_cents")
    overpaid: MoneyOut = Field(validation_alias="overpaid_cents")
    payment_status: Order.PaymentStatus
    payment_method: Order.PaymentMethod | None
    cod_pending: bool


class OrderRowOut(OrderBaseOut):
    items_count: int
    items_quantity: int
    first_item_name: str | None

    @staticmethod
    def resolve_items_count(order):
        return len(order.items.all())

    @staticmethod
    def resolve_items_quantity(order):
        return sum(item.quantity for item in order.items.all())

    @staticmethod
    def resolve_first_item_name(order):
        items = order.items.all()
        return items[0].name if items else None


class OrderPageOut(Schema):
    items: list[OrderRowOut]
    total: int
    page: int
    pages: int
    per: int


class ItemProductOut(Schema):
    """Produkt z katalogu, z którego powstała pozycja. `parent_id` - produkt główny, gdy to wariant."""

    id: int
    parent_id: int | None
    image_url: str | None

    @staticmethod
    def resolve_image_url(product):
        images = product.images.all() or (product.parent.images.all() if product.parent else [])
        return images[0].file.url if images else None


class ItemOut(Schema):
    id: int
    name: str
    sku: str | None
    quantity: int
    tax_rate: float
    unit_price: MoneyOut = Field(validation_alias="unit_price_cents")
    total: MoneyOut = Field(validation_alias="total_cents")
    product: ItemProductOut | None


class StatusSnapshotOut(Schema):
    """Nazwa z chwili zmiany i obecny kolor statusu (szary, gdy status już usunięto)."""

    name: str
    color: StatusColor


class StatusChangeOut(Schema):
    id: int
    created_at: datetime
    note: str | None
    user_name: str | None
    from_status: StatusSnapshotOut | None
    to_status: StatusSnapshotOut

    @staticmethod
    def resolve_user_name(change):
        return change.user.name if change.user else None

    @staticmethod
    def resolve_from_status(change):
        return _snapshot(change.from_status, change.from_status_ref) if change.from_status else None

    @staticmethod
    def resolve_to_status(change):
        return _snapshot(change.to_status, change.to_status_ref)


def _snapshot(name, status):
    return {"name": name, "color": status.color if status else "gray"}


class AddressOut(Schema):
    name: str | None = None
    company: str | None = None
    nip: str | None = None
    code: str | None = None
    street: str | None = None
    postal_code: str | None = None
    city: str | None = None
    country: str | None = None
    phone: str | None = None


class WarehouseOut(Schema):
    id: int
    name: str


class OrderDetailOut(OrderBaseOut):
    external_id: str | None
    warehouse: WarehouseOut | None
    stock_state: StockState | None = Field(description="null - zamówienie bez produktów z katalogu")
    status_changed_at: datetime
    shipping_method: str | None
    shipping_price: MoneyOut = Field(validation_alias="shipping_cents")
    subtotal: MoneyOut = Field(validation_alias="subtotal_cents")
    shipping_address: AddressOut
    billing_address: AddressOut
    pickup_point: AddressOut
    wants_invoice: bool
    custom_fields: dict[str, str | bool]
    notes: str | None
    customer_message: str | None
    items: list[ItemOut]
    status_changes: list[StatusChangeOut] = Field(description="Od najstarszej")

    @staticmethod
    def resolve_stock_state(order):
        return stock.stock_state(order) if any(item.product_id for item in order.items.all()) else None

    @staticmethod
    def resolve_status_changed_at(order):
        changes = order.status_changes.all()
        return changes[len(changes) - 1].created_at if changes else order.placed_at


class NeighborsOut(Schema):
    previous_id: int | None
    next_id: int | None


class CustomFieldOut(Schema):
    id: int
    name: str
    kind: FieldKind
    options: list[str]


class ProductHitOut(Schema):
    """Produkt do dodania: cena w grupie cenowej zamówienia i dostępne sztuki w jego magazynie."""

    id: int
    name: str
    sku: str | None
    price: MoneyOut | None = Field(validation_alias="price_cents")
    currency: str
    available: int


# --- Akcje --------------------------------------------------------------------------------------


class BulkStatusIn(Schema):
    """Zaznaczone zamówienia (`ids`) albo - z `all` - wszystkie pasujące do `filters` bez `excluded_ids`."""

    status_id: int
    ids: list[int] = []
    all: bool = False
    filters: OrderFilters = OrderFilters()
    excluded_ids: list[int] = []


class BulkStatusOut(Schema):
    updated: int


class NotesIn(Schema):
    notes: str | None  # null albo pusty tekst usuwa notatkę


class StatusChangeIn(Schema):
    status_id: int
    note: str | None = None


class PaymentIn(Schema):
    """Pominięta metoda płatności zostaje bez zmian, null ją usuwa."""

    paid: MoneyIn
    payment_method: Order.PaymentMethod | None = None


class ShippingIn(Schema):
    """Tylko zmieniane pola; `method` = null usuwa sposób dostawy."""

    method: str | None = None
    price: MoneyIn = Field(None)  # pyright: ignore[reportAssignmentType]


class AddressIn(Schema):
    """Adres jest zapisywany w całości - pominięte pola adresu są czyszczone."""

    kind: Literal["shipping", "billing", "pickup"]
    address: dict[str, str | None]
    wants_invoice: bool | None = None


class CustomerIn(Schema):
    """Tylko zmieniane pola; null czyści pole."""

    name: str | None = None
    email: str | None = None
    phone: str | None = None


class FieldsIn(Schema):
    values: dict[str, str | bool | None] = {}


def _quantity(value, handler):
    try:
        quantity = handler(value)
    except ValueError:
        quantity = 0
    if not 1 <= quantity <= 1_000_000:
        raise PydanticCustomError("quantity", "Podaj liczbę sztuk (co najmniej 1)")
    return quantity


Quantity = Annotated[int, WrapValidator(_quantity), WithJsonSchema({"type": "integer", "minimum": 1})]


class ItemCreateIn(Schema):
    """Produkt z katalogu (`product_id`; bez `unit_price` - cena z grupy cenowej zamówienia) albo pozycja spoza
    katalogu (`name`, `unit_price`, opcjonalnie `sku` i `tax_rate`)."""

    product_id: int | None = None
    quantity: Quantity
    unit_price: MoneyIn | None = None
    name: str | None = None
    sku: str | None = None
    tax_rate: float | None = Field(None, ge=0, le=100)


class ItemUpdateIn(Schema):
    """Tylko zmieniane pola. Nazwę, SKU i VAT można zmienić w pozycji spoza katalogu.
    Pole można pominąć, ale nie wysłać null - stąd typy bez `| None`."""

    quantity: Quantity = Field(None)  # pyright: ignore[reportAssignmentType]
    unit_price: MoneyIn = Field(None)  # pyright: ignore[reportAssignmentType]
    name: str = Field(None)  # pyright: ignore[reportAssignmentType]
    sku: str | None = None
    tax_rate: float = Field(None, ge=0, le=100)  # pyright: ignore[reportAssignmentType]
