"""Logika zamówień (Rails: spec/models/orders_spec.rb)."""

import pytest

from core.errors import FormError
from inventory import products, stock
from inventory import services as inventory
from inventory.models import SourceSetting, StockItem
from orders import services
from orders.models import Order, Status, StatusGroup


@pytest.fixture
def kubek(account):
    inventory.ensure_setup(account)
    group = inventory.default_price_group(account)
    product = products.create_product(account, {"name": "Kubek", "sku": "KUBEK", "prices": {group.id: 4900}})
    stock.receive(account, product.id, 5)
    return product


def create(account, kubek, quantity=2, **kwargs):
    return services.create_from(
        account,
        source="live",
        items=[{"product_id": kubek.id, "quantity": quantity}],
        customer={"channel": "facebook", "external_id": "fb-1", "name": "Anna"},
        shipping={"method": "InPost", "price_cents": 1499},
        **kwargs,
    )


def test_default_statuses(account):
    services.ensure_setup(account)
    assert [s.name for s in Status.objects.filter(account=account)][:3] == ["Nowe", "Potwierdzone", "W realizacji"]
    assert Status.objects.get(account=account, default=True).name == "Nowe"
    assert StatusGroup.objects.filter(account=account).count() == 2


def test_create_from_reserves_stock_and_numbers(account, kubek):
    order = create(account, kubek, external_id="cart-1")
    assert order.number.endswith("/000001")
    assert (order.subtotal_cents, order.total_cents) == (9800, 11299)
    assert order.customer.name == "Anna" and order.customer_name == "Anna"
    assert order.status.name == "Nowe" and order.status_changes.count() == 1
    assert stock.available(account, [kubek.id])[kubek.id] == 3
    assert stock.stock_state(order) == "reserved"
    # Ten sam external_id - to samo zamówienie.
    assert create(account, kubek, external_id="cart-1") == order
    assert create(account, kubek).number.endswith("/000002")


def test_create_without_reservations(account, kubek):
    SourceSetting.objects.create(account=account, source="live", enabled=False)
    order = create(account, kubek)
    assert not order.stock_reserved
    assert stock.available(account, [kubek.id])[kubek.id] == 5


def test_insufficient_stock_rolls_back(account, kubek):
    with pytest.raises(stock.InsufficientStock):
        create(account, kubek, quantity=10)
    assert not Order.objects.exists()


def test_payment_status_derived(account, kubek):
    order = create(account, kubek, payment_status="paid")
    assert order.payment_status == "paid"
    services.update_payment(order, paid_cents=100, payment_method="transfer")
    assert order.payment_status == "partial"
    with pytest.raises(FormError):
        services.update_payment(order, paid_cents=None, payment_method=None)


def test_items_follow_reservation(account, kubek):
    order = create(account, kubek)
    item = order.items.get()
    services.update_item(order, item.id, {"quantity": 4})
    order.refresh_from_db()
    assert order.subtotal_cents == 4 * 4900
    assert stock.available(account, [kubek.id])[kubek.id] == 1
    with pytest.raises(FormError) as error:
        services.update_item(order, item.id, {"quantity": 9})
    assert "quantity" in error.value.errors
    services.add_item(order, {"name": "Gratis", "quantity": 1, "unit_price_cents": 0})
    assert order.items.count() == 2


def test_fulfill_and_release(account, kubek):
    order = create(account, kubek)
    services.fulfill_stock(order)
    assert StockItem.objects.get(product=kubek).on_hand == 3
    assert stock.stock_state(order) == "deducted"
    with pytest.raises(FormError):
        services.update_item(order, order.items.get().id, {"quantity": 1})
    services.release_stock(order)
    assert StockItem.objects.get(product=kubek).on_hand == 5


def test_change_status_history(account, kubek, owner):
    order = create(account, kubek)
    sent = Status.objects.get(account=account, name="Wysłane")
    services.change_status(order, sent, user=owner, note="Paczka nadana")
    services.change_status(order, sent, user=owner)  # ten sam status - bez wpisu
    last = order.status_changes.last()
    assert (last.from_status, last.to_status, last.note, last.user) == ("Nowe", "Wysłane", "Paczka nadana", owner)
    assert order.status_changes.count() == 2


def test_custom_fields_and_address(account, kubek):
    order = create(account, kubek)
    field = services.create_custom_field(account, name="Priorytet", kind="select", options=["Normalny", "Pilny"])
    number = services.create_custom_field(account, name="Waga", kind="number", options=[])
    services.update_custom_fields(order, {field.id: "Pilny", number.id: "1,50"})
    assert order.custom_fields == {str(field.id): "Pilny", str(number.id): "1.5"}
    with pytest.raises(FormError) as error:
        services.update_custom_fields(order, {field.id: "Inny"})
    assert error.value.errors == {f"values.{field.id}": ["Wybierz wartość z listy"]}
    services.delete_custom_field(field)
    order.refresh_from_db()
    assert str(field.id) not in order.custom_fields

    with pytest.raises(FormError):
        services.update_address(order, "billing", {"nip": "123"})
    services.update_address(order, "billing", {"nip": "525-281-23-45", "city": " Kraków "}, wants_invoice=True)
    assert order.billing_address == {"nip": "5252812345", "city": "Kraków"}


def test_delete_status_rules(account, kubek):
    order = create(account, kubek)
    with pytest.raises(Exception, match="domyślnego"):
        services.delete_status(order.status)
    services.make_default(Status.objects.get(account=account, name="Potwierdzone"))
    with pytest.raises(Exception, match="mają zamówienia"):
        services.delete_status(Status.objects.get(pk=order.status_id))


def test_payment_and_shipping_use_fresh_totals(account, kubek):
    """Zapis na nieaktualnym obiekcie (równoczesna edycja) liczy status płatności z bieżącej wartości."""
    order = create(account, kubek)
    stale = Order.objects.get(pk=order.pk)
    services.update_shipping(order, method="DPD", price_cents=0)
    services.update_payment(stale, paid_cents=9800, payment_method=None)
    order.refresh_from_db()
    assert (order.total_cents, order.payment_status) == (9800, "paid")


def test_new_custom_fields_get_consecutive_positions(account):
    fields = [services.create_custom_field(account, name=n, kind="text", options=[]) for n in "ABC"]
    assert [f.position for f in fields] == [0, 1, 2]
