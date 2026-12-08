"""API panelu zamówień (Rails: Orders::{Orders,Items,Statuses,StatusGroups,CustomFields}Controller).

Dostęp: zalogowany, konto z panelem zamówień; lista i karta - zakładka „Zamówienia”, ustawienia - „Ustawienia
zamówień”. Osoba widzi tylko zamówienia w dozwolonych statusach (services.visible_orders).
"""

from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.db.models import Count
from django.http import Http404
from django.shortcuts import get_object_or_404
from ninja import Router, Schema
from pydantic import ConfigDict

from core.auth import panel
from core.errors import ActionError
from core.schemas import MessageOut, message
from inventory import products as inventory_products
from inventory import services as inventory
from inventory import stock
from inventory.money import format_money_input, format_price, parse_money

from . import services
from .models import CustomField, Order, Status, StatusGroup
from .search import OrderSearch

orders_router = Router(auth=panel(orders_panel=True, section="orders", setup=services.ensure_setup), tags=["orders"])
settings_router = Router(
    auth=panel(orders_panel=True, section="orders_settings", setup=services.ensure_setup), tags=["orders: ustawienia"]
)

# Zapamiętany sposób wyświetlania listy (w sesji, osobno dla konta). Status, filtry, wyszukiwanie i strona - nie.
VIEW_KEYS = ["sort", "dir", "per"]
# Parametry listy, które karta zamówienia przenosi dalej (strzałki, powrót).
LIST_PARAMS = ["q", "status", "group", "sort", "dir", "source", "payment", "shipping", "total_min", "total_max"]
ADDRESS_NOTICES = {
    "shipping": "Zapisano adres dostawy.",
    "billing": "Zapisano dane do faktury.",
    "pickup": "Zapisano punkt odbioru.",
}

Text = str | int | float | None


# --- Schematy wejścia ---------------------------------------------------------------------------


class BulkIn(Schema):
    model_config = ConfigDict(extra="allow")

    operation: str
    status_id: int | None = None
    ids: list[int] = []
    all: bool = False
    excluded_ids: list[int] = []


class NotesIn(Schema):
    notes: str | None = None


class StatusChangeIn(Schema):
    status_id: int
    note: str | None = None


class PaymentIn(Schema):
    paid: Text = None
    payment_method: str | None = None


class ShippingIn(Schema):
    method: str | None = None
    price: Text = None


class AddressIn(Schema):
    kind: str
    address: dict[str, Text] = {}
    wants_invoice: bool | None = None


class CustomerIn(Schema):
    name: str | None = None
    email: str | None = None
    phone: str | None = None


class FieldsIn(Schema):
    values: dict[str, Text | bool] = {}


class ItemIn(Schema):
    product_id: int | None = None
    quantity: Text = None
    unit_price: Text = None
    name: str | None = None
    sku: str | None = None
    tax_rate: Text = None


class StatusIn(Schema):
    name: str = ""
    color: str | None = None
    status_group_id: int | None = None


class NameIn(Schema):
    name: str = ""


class SectionIn(Schema):
    status_group_id: int | None = None
    statuses: list[int] = []


class ReorderStatusesIn(Schema):
    groups: list[int] = []
    sections: list[SectionIn] = []


class FieldIn(Schema):
    name: str = ""
    kind: str | None = None
    options: str = ""


class ReorderIn(Schema):
    ids: list[int] = []


# --- Lista i karta zamówienia -------------------------------------------------------------------


def _visible(request):
    return services.visible_orders(request.membership)


def _search(request, params):
    return OrderSearch(account=request.account, params=params, scope=_visible(request))


def _params(request):
    """Parametry z adresu + zapamiętany sposób wyświetlania (sortowanie, liczba na stronę)."""
    params = dict(request.GET.items())
    saved = request.session.get(f"orders_view_{request.account.id}")
    if isinstance(saved, dict):
        for key in VIEW_KEYS:
            if key in saved:
                params.setdefault(key, str(saved[key]))
    return params


def _list_query(params):
    return urlencode({k: params[k] for k in LIST_PARAMS if params.get(k)})


@orders_router.get("")
def list_orders(request):
    params = _params(request)
    search = _search(request, params)
    request.session[f"orders_view_{request.account.id}"] = {
        "sort": search.sort,
        "dir": search.direction,
        "per": search.per,
    }
    records, pagination = search.page()
    counts = dict(_visible(request).values("status_id").annotate(n=Count("id")).values_list("status_id", "n"))
    return {
        "orders": [_order_row(o) for o in records],
        "pagination": pagination,
        "statusTree": _status_tree(request, counts=counts),
        "totalCount": sum(counts.values()),
        "filterSchema": search.schema(),
        "filters": search.param_values(),
        "view": {
            "q": search.query,
            "status": search.status_id,
            "group": search.status_group_id,
            "sort": search.sort,
            "dir": search.direction,
            "per": search.per,
        },
        "listQuery": _list_query(request.GET),
    }


@orders_router.post("/bulk", response=MessageOut)
def bulk(request, payload: BulkIn):
    """Zmiana statusu zaznaczonych (`ids`) albo wszystkich pasujących (`all` + parametry listy)."""
    if payload.all:
        params = {k: str(v) for k, v in (payload.model_extra or {}).items() if isinstance(v, str | int)}
        excluded = set(payload.excluded_ids)
        ids = [i for i in _search(request, params).ids() if i not in excluded]
    else:
        ids = list(_visible(request).filter(pk__in=payload.ids).values_list("id", flat=True))
    if not ids:
        raise ActionError("Nie zaznaczono zamówień.")
    if payload.operation != "status":
        raise ActionError("Nieznana akcja.")
    status = services.visible_statuses(request.membership).filter(pk=payload.status_id).first()
    if status is None:
        raise ActionError("Nieznany status.")
    count = services.change_statuses(_visible(request).filter(pk__in=ids), status, user=request.user)
    word = "zamówienia" if count == 1 else "zamówień"
    return message(f"Zmieniono status {count} {word} na „{status.name}”.")


@orders_router.get("/{int:order_id}")
def show_order(request, order_id: int):
    """Karta zamówienia. Parametry listy, z której przyszliśmy, wyznaczają poprzednie i następne zamówienie."""
    order = _order(request, order_id)
    params = _params(request)
    previous_id, next_id = _search(request, params).neighbors(order.id)
    query = _list_query(request.GET)  # tylko parametry z adresu (bez zapamiętanego widoku)

    def with_query(path):
        return f"{path}?{query}" if query else path

    return {
        "order": _order_json(request, order),
        "statusTree": _status_tree(request),
        "customFields": [
            {"id": f.id, "name": f.name, "kind": f.kind, "options": f.options}
            for f in services.custom_fields(request.account)
        ],
        "shippingMethods": services.shipping_methods(request.account),
        "navigation": {
            "list": with_query("/orders"),
            "previous": previous_id and with_query(f"/orders/{previous_id}"),
            "next": next_id and with_query(f"/orders/{next_id}"),
        },
    }


@orders_router.patch("/{int:order_id}", response=MessageOut)
def update_notes(request, order_id: int, payload: NotesIn):
    services.update_notes(_order(request, order_id), payload.notes)
    return message("Zapisano notatkę.")


@orders_router.patch("/{int:order_id}/status", response=MessageOut)
def change_status(request, order_id: int, payload: StatusChangeIn):
    order = _order(request, order_id)
    status = get_object_or_404(services.visible_statuses(request.membership), pk=payload.status_id)
    services.change_status(order, status, user=request.user, note=payload.note)
    return message(f"Zmieniono status na „{status.name}”.")


@orders_router.patch("/{int:order_id}/payment", response=MessageOut)
def update_payment(request, order_id: int, payload: PaymentIn):
    order = _order(request, order_id)
    method = payload.payment_method if "payment_method" in payload.model_fields_set else order.payment_method
    services.update_payment(order, paid_cents=parse_money(payload.paid), payment_method=method or None)
    return message(f"Zapisano płatność: {services.PAYMENT_STATUS_LABELS[order.payment_status].lower()}.")


@orders_router.patch("/{int:order_id}/shipping", response=MessageOut)
def update_shipping(request, order_id: int, payload: ShippingIn):
    services.update_shipping(_order(request, order_id), method=payload.method, price_cents=parse_money(payload.price))
    return message("Zapisano dostawę.")


@orders_router.patch("/{int:order_id}/address", response=MessageOut)
def update_address(request, order_id: int, payload: AddressIn):
    wants_invoice = payload.wants_invoice if payload.kind == "billing" else None
    services.update_address(_order(request, order_id), payload.kind, payload.address, wants_invoice=wants_invoice)
    return message(ADDRESS_NOTICES[payload.kind])


@orders_router.patch("/{int:order_id}/customer", response=MessageOut)
def update_customer(request, order_id: int, payload: CustomerIn):
    services.update_customer(_order(request, order_id), name=payload.name, email=payload.email, phone=payload.phone)
    return message("Zapisano dane klienta.")


@orders_router.patch("/{int:order_id}/fields", response=MessageOut)
def update_fields(request, order_id: int, payload: FieldsIn):
    services.update_custom_fields(_order(request, order_id), payload.values)
    return message("Zapisano pola dodatkowe.")


# --- Pozycje ------------------------------------------------------------------------------------


@orders_router.get("/{int:order_id}/items/products")
def item_products(request, order_id: int, q: str = ""):
    """Produkty sprzedawalne z ceną w grupie cenowej zamówienia i dostępnymi sztukami w jego magazynie."""
    order = _order(request, order_id)
    group = _price_group(order)
    found = inventory_products.search_sellable(request.account, q, price_group=group)
    available = stock.available(request.account, [p.id for p in found], warehouse_id=order.warehouse_id)
    return [
        {
            "id": p.id,
            "name": p.name,
            "sku": p.sku,
            "tax_rate": int(p.tax_rate or 0),
            "price": format_price(p.price_cents, order.currency),
            "priceInput": format_money_input(p.price_cents),
            "available": available[p.id],
        }
        for p in found
    ]


@orders_router.post("/{int:order_id}/items", response=MessageOut)
def add_item(request, order_id: int, payload: ItemIn):
    attrs = _item_attrs(payload)
    if payload.product_id:
        attrs["product_id"] = payload.product_id
    services.add_item(_order(request, order_id), attrs)
    return message("Dodano pozycję.")


@orders_router.patch("/{int:order_id}/items/{int:item_id}", response=MessageOut)
def update_item(request, order_id: int, item_id: int, payload: ItemIn):
    order = _order(request, order_id)
    get_object_or_404(order.items, pk=item_id)
    services.update_item(order, item_id, _item_attrs(payload))
    return message("Zapisano pozycję.")


@orders_router.delete("/{int:order_id}/items/{int:item_id}", response=MessageOut)
def remove_item(request, order_id: int, item_id: int):
    order = _order(request, order_id)
    get_object_or_404(order.items, pk=item_id)
    services.remove_item(order, item_id)
    return message("Usunięto pozycję.")


def _item_attrs(payload):
    """Pola formularza → atrybuty pozycji. Pusta cena przy produkcie z katalogu = cena z grupy cenowej."""
    sent = payload.model_fields_set
    attrs = {}
    if "quantity" in sent:
        text = str(payload.quantity if payload.quantity is not None else "").strip()
        attrs["quantity"] = int(text) if text.lstrip("-").isdigit() else None
    if "unit_price" in sent and not (str(payload.unit_price or "").strip() == "" and payload.product_id):
        attrs["unit_price_cents"] = parse_money(payload.unit_price)
    if "name" in sent:
        attrs["name"] = (payload.name or "").strip()
    if "sku" in sent:
        attrs["sku"] = (payload.sku or "").strip()
    if "tax_rate" in sent:
        try:
            attrs["tax_rate"] = float(str(payload.tax_rate).replace(",", "."))
        except ValueError:
            attrs["tax_rate"] = None
    return attrs


def _price_group(order):
    return inventory.price_groups(order.account).filter(
        pk=order.price_group_id
    ).first() or inventory.default_price_group(order.account)


# --- Dane ekranów -------------------------------------------------------------------------------


def _order(request, order_id):
    try:
        return (
            _visible(request)
            .select_related("status", "account")
            .prefetch_related("items", "status_changes")
            .get(pk=order_id)
        )
    except Order.DoesNotExist as error:
        raise Http404 from error


def _status_json(status):
    return {"id": status.id, "name": status.name, "color": status.color}


def _status_tree(request, *, counts=None, all_statuses=False):
    """Grupy ze statusami i statusy bez grupy - lista po lewej, selecty statusu, ustawienia. Domyślnie tylko statusy
    dostępne dla osoby (puste grupy znikają), z `all_statuses` - wszystkie statusy konta (ustawienia)."""
    scope = (
        Status.objects.filter(account=request.account)
        if all_statuses
        else services.visible_statuses(request.membership)
    )
    statuses = list(scope)

    def as_json(status):
        result = {
            "id": status.id,
            "name": status.name,
            "color": status.color,
            "default": status.default,
            "status_group_id": status.status_group_id,
        }
        if counts is not None:
            result["count"] = counts.get(status.id, 0)
        return result

    groups = []
    for group in StatusGroup.objects.filter(account=request.account):
        members = [s for s in statuses if s.status_group_id == group.id]
        if members or all_statuses:
            groups.append({"id": group.id, "name": group.name, "statuses": [as_json(s) for s in members]})
    return {"groups": groups, "ungrouped": [as_json(s) for s in statuses if s.status_group_id is None]}


def _payment_json(order):
    def money(cents):
        return format_price(cents, order.currency)

    return {
        "status": order.payment_status,
        "method": order.payment_method,
        "cod": order.cod_pending,
        "label": services.PAYMENT_STATUS_LABELS[order.payment_status],
        "methodLabel": services.PAYMENT_METHOD_LABELS.get(order.payment_method),
        "paid": money(order.paid_cents),
        "total": money(order.total_cents),
        "remaining": money(order.remaining_cents),
        "overpaid": money(order.overpaid_cents),
        "paidInput": format_money_input(order.paid_cents),
        "totalInput": format_money_input(order.total_cents),
    }


def _order_row(order):
    items = list(order.items.all())
    return {
        "id": order.id,
        "number": order.number,
        "placed_at": order.placed_at.isoformat(),
        "source": services.SOURCE_LABELS[order.source],
        "source_channel": order.source_channel,
        "customer": {"name": order.customer_name, "email": order.customer_email, "phone": order.customer_phone},
        "items": {
            "count": sum(i.quantity for i in items),
            "first": items[0].name if items else None,
            "more": max(len(items) - 1, 0),
        },
        "total": format_price(order.total_cents, order.currency),
        "payment": _payment_json(order),
        "status": _status_json(order.status),
    }


def _order_json(request, order):
    account = request.account
    items = list(order.items.all())
    changes = list(order.status_changes.all())
    product_ids = [i.product_id for i in items if i.product_id]
    found = {p.id: p for p in inventory_products.find_products(account, ids=product_ids)}
    images = inventory_products.main_images(account, product_ids)
    users = dict(
        get_user_model().objects.filter(pk__in=[c.user_id for c in changes if c.user_id]).values_list("id", "name")
    )
    colors = dict(Status.objects.filter(account=account).values_list("id", "color"))
    inventory_access = request.membership.has_section("inventory")
    warehouse = inventory.warehouses(account).filter(pk=order.warehouse_id).first() if order.warehouse_id else None

    def money(cents):
        return format_price(cents, order.currency)

    def item_href(item):
        product = found.get(item.product_id)
        if not (product and inventory_access):
            return None
        return (
            f"/inventory/variants/{product.id}/edit" if product.parent_id else f"/inventory/products/{product.id}/edit"
        )

    stock_info = None
    if product_ids:
        state = stock.stock_state(order)
        stock_info = {"state": state, "label": services.STOCK_STATE_LABELS[state]}

    return {
        "id": order.id,
        "number": order.number,
        "placed_at": order.placed_at.isoformat(),
        "source": services.SOURCE_LABELS[order.source],
        "source_channel": order.source_channel,
        "external_id": order.external_id,
        "warehouse": warehouse.name if warehouse else None,
        "stock": stock_info,
        "status": _status_json(order.status),
        "payment": _payment_json(order),
        "customer": {"name": order.customer_name, "email": order.customer_email, "phone": order.customer_phone},
        "shipping_method": order.shipping_method,
        "addresses": {
            "shipping": order.shipping_address,
            "billing": order.billing_address,
            "pickup": order.pickup_point,
        },
        "wants_invoice": order.wants_invoice,
        "custom_fields": order.custom_fields,
        "notes": order.notes or "",
        "customer_message": order.customer_message,
        "status_since": (changes[-1].created_at if changes else order.placed_at).isoformat(),
        "totals": {
            "subtotal": money(order.subtotal_cents),
            "shipping": money(order.shipping_cents),
            "total": money(order.total_cents),
            "quantity": sum(i.quantity for i in items),
            "shippingInput": format_money_input(order.shipping_cents),
        },
        "items": [
            {
                "id": i.id,
                "name": i.name,
                "sku": i.sku,
                "quantity": i.quantity,
                "tax_rate": int(i.tax_rate),
                "unit_price": money(i.unit_price_cents),
                "total": money(i.total_cents),
                "unitPriceInput": format_money_input(i.unit_price_cents),
                "catalog": i.product_id is not None,
                "image": images[i.product_id].file.url if i.product_id in images else None,
                "href": item_href(i),
            }
            for i in items
        ],
        "history": [
            {
                "id": c.id,
                "created_at": c.created_at.isoformat(),
                "user": users.get(c.user_id),
                "note": c.note,
                "from": c.from_status and {"name": c.from_status, "color": colors.get(c.from_status_ref_id, "gray")},
                "to": {"name": c.to_status, "color": colors.get(c.to_status_ref_id, "gray")},
            }
            for c in reversed(changes)
        ],
    }


# --- Ustawienia: statusy i grupy ----------------------------------------------------------------


@settings_router.get("/statuses")
def list_statuses(request):
    counts = dict(
        Order.objects.filter(account=request.account)
        .values("status_id")
        .annotate(n=Count("id"))
        .values_list("status_id", "n")
    )
    return {"tree": _status_tree(request, counts=counts, all_statuses=True), "colors": Status.COLORS}


@settings_router.post("/statuses", response=MessageOut)
def create_status(request, payload: StatusIn):
    status = services.create_status(
        request.account, name=payload.name, color=payload.color, status_group_id=payload.status_group_id
    )
    return message(f"Dodano status „{status.name}”.")


@settings_router.patch("/statuses/reorder", response=MessageOut)
def reorder_statuses(request, payload: ReorderStatusesIn):
    services.reorder_statuses(
        request.account, groups=payload.groups, sections=[s.model_dump() for s in payload.sections]
    )
    return message("")  # bez komunikatu - jak w Railsach


@settings_router.patch("/statuses/{int:status_id}", response=MessageOut)
def update_status(request, status_id: int, payload: StatusIn):
    status = get_object_or_404(Status, account=request.account, pk=status_id)
    services.update_status(status, name=payload.name, color=payload.color, status_group_id=payload.status_group_id)
    return message("Zapisano status.")


@settings_router.patch("/statuses/{int:status_id}/default", response=MessageOut)
def make_default(request, status_id: int):
    status = get_object_or_404(Status, account=request.account, pk=status_id)
    services.make_default(status)
    return message(f"Nowe zamówienia dostaną status „{status.name}”.")


@settings_router.delete("/statuses/{int:status_id}", response=MessageOut)
def delete_status(request, status_id: int):
    status = get_object_or_404(Status, account=request.account, pk=status_id)
    services.delete_status(status)
    return message(f"Usunięto status „{status.name}”.")


@settings_router.post("/groups", response=MessageOut)
def create_group(request, payload: NameIn):
    group = services.create_status_group(request.account, payload.name)
    return message(f"Dodano grupę „{group.name}”.")


@settings_router.patch("/groups/{int:group_id}", response=MessageOut)
def update_group(request, group_id: int, payload: NameIn):
    group = get_object_or_404(StatusGroup, account=request.account, pk=group_id)
    services.rename_status_group(group, payload.name)
    return message("Zapisano grupę.")


@settings_router.delete("/groups/{int:group_id}", response=MessageOut)
def delete_group(request, group_id: int):
    group = get_object_or_404(StatusGroup, account=request.account, pk=group_id)
    group.delete()  # statusy grupy zostają bez grupy (on_delete=SET_NULL)
    return message(f"Usunięto grupę „{group.name}”.")


# --- Ustawienia: pola dodatkowe -----------------------------------------------------------------


@settings_router.get("/fields")
def list_fields(request):
    orders = Order.objects.filter(account=request.account)
    return {
        "fields": [
            {
                "id": f.id,
                "name": f.name,
                "kind": f.kind,
                "options": f.options,
                "orders": orders.filter(custom_fields__has_key=str(f.id)).count(),
            }
            for f in services.custom_fields(request.account)
        ],
        "kinds": CustomField.KINDS,
    }


@settings_router.post("/fields", response=MessageOut)
def create_field(request, payload: FieldIn):
    field = services.create_custom_field(
        request.account, name=payload.name, kind=payload.kind or "", options=payload.options.split("\n")
    )
    return message(f"Dodano pole „{field.name}”.")


@settings_router.patch("/fields/reorder", response=MessageOut)
def reorder_fields(request, payload: ReorderIn):
    services.apply_order(CustomField.objects.filter(account=request.account), payload.ids)
    return message("")  # bez komunikatu - jak w Railsach


@settings_router.patch("/fields/{int:field_id}", response=MessageOut)
def update_field(request, field_id: int, payload: FieldIn):
    field = get_object_or_404(CustomField, account=request.account, pk=field_id)
    services.update_custom_field(field, name=payload.name, options=payload.options.split("\n"))
    return message("Zapisano pole.")


@settings_router.delete("/fields/{int:field_id}", response=MessageOut)
def delete_field(request, field_id: int):
    field = get_object_or_404(CustomField, account=request.account, pk=field_id)
    services.delete_custom_field(field)
    return message(f"Usunięto pole „{field.name}”.")
