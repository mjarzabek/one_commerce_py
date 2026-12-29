"""Logika zamówień (Rails: spec/models/orders_spec.rb)."""

import pytest

from core.errors import FormError
from inventory import selectors as inventory_selectors
from inventory import services as inventory
from inventory import stock
from inventory.models import SourceSetting, StockItem
from orders import selectors, services
from orders.models import Order, Status, StatusGroup


@pytest.fixture
def kubek(account):
    group = inventory_selectors.default_price_group(account)
    product = inventory.create_product(account, {"name": "Kubek", "sku": "KUBEK", "prices": {group.id: 4900}})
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


def test_first_catalog_item_is_reserved(account, kubek):
    custom = {"name": "Usługa", "quantity": 1, "unit_price_cents": 100}
    order = services.create_from(account, source="manual", items=[custom])
    services.add_item(order, {"product_id": kubek.id, "quantity": 2})
    assert stock.available(account, [kubek.id])[kubek.id] == 3
    # Po usunięciu jedynego produktu i dodaniu go ponownie - znowu rezerwacja.
    services.remove_item(order, order.items.get(product=kubek).id)
    assert stock.available(account, [kubek.id])[kubek.id] == 5
    services.add_item(order, {"product_id": kubek.id, "quantity": 1})
    assert stock.available(account, [kubek.id])[kubek.id] == 4
    with pytest.raises(FormError) as error:
        services.add_item(order, {"product_id": kubek.id, "quantity": 9})
    assert "quantity" in error.value.errors
    assert order.items.count() == 2


def test_cancelled_or_unreserved_order_does_not_reserve(account, kubek):
    order = create(account, kubek)
    services.release_stock(order)
    services.add_item(order, {"product_id": kubek.id, "quantity": 1})
    assert stock.available(account, [kubek.id])[kubek.id] == 5

    inventory.update_source_setting(account, "manual", enabled=False)
    custom = {"name": "Usługa", "quantity": 1, "unit_price_cents": 100}
    order = services.create_from(account, source="manual", items=[custom])
    services.add_item(order, {"product_id": kubek.id, "quantity": 1})
    assert stock.available(account, [kubek.id])[kubek.id] == 5


def test_add_item_from_catalog_without_order_warehouse(account, kubek):
    order = create(account, kubek)
    group = inventory_selectors.default_price_group(account)
    warehouse = inventory.create_warehouse(account, "Drugi")
    catalog = inventory.save_catalog(
        account, None, name="Drugi", warehouse_ids=[warehouse.id], price_group_ids=[group.id]
    )
    other = inventory.create_product(
        account, {"name": "Lampa", "sku": "LAMPA", "prices": {group.id: 100}}, catalog=catalog
    )
    with pytest.raises(FormError) as error:
        services.add_item(order, {"product_id": other.id, "quantity": 1})
    assert "product_id" in error.value.errors


def test_add_item_never_takes_price_in_other_currency(account, kubek):
    euro = inventory.create_price_group(account, "Euro", "EUR")
    custom = {"name": "Usługa", "quantity": 1, "unit_price_cents": 100}
    order = services.create_from(account, source="manual", price_group=euro, items=[custom])
    inventory.delete_price_group(euro)
    order.refresh_from_db()
    assert [hit["price_cents"] for hit in selectors.item_products(order, "KUBEK")] == [None]
    with pytest.raises(FormError) as error:
        services.add_item(order, {"product_id": kubek.id, "quantity": 1})
    assert "unit_price" in error.value.errors
    services.add_item(order, {"product_id": kubek.id, "quantity": 1, "unit_price_cents": 1200})
    assert order.subtotal_cents == 1300
