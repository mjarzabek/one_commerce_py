"""Operacje na stanach (Rails: spec/models/inventory_spec.rb - część o stanach)."""

import pytest

from inventory import services, stock
from inventory.models import Catalog, Movement, Product, Reservation, StockItem, Warehouse


class Order:
    """Posiadacz rezerwacji w testach (zamówień jeszcze nie ma)."""

    def __init__(self, pk):
        self.pk = pk

    def inventory_label(self):
        return f"Zamówienie {self.pk}"


@pytest.fixture
def product(account):
    services.ensure_setup(account)
    catalog = Catalog.objects.get(account=account)
    return Product.objects.create(account=account, catalog=catalog, name="Kubek", sku="KUBEK", tax_rate=23)


@pytest.fixture
def warehouse(account):
    return Warehouse.objects.get(account=account)


def test_receive_and_available(account, product, warehouse):
    stock.receive(account, product.id, 5)
    assert stock.available(account, [product.id]) == {product.id: 5}
    movement = Movement.objects.get(product=product)
    assert (movement.quantity, movement.on_hand_before, movement.on_hand_after) == (5, 0, 5)


def test_available_sums_variants_and_ignores_other_warehouses(account, product, warehouse):
    variant = Product.objects.create(account=account, catalog=product.catalog, parent=product, name="M", sku="KUBEK-M")
    other = Warehouse.objects.create(account=account, name="Poza katalogiem")
    stock.receive(account, variant.id, 3)
    StockItem.objects.create(account=account, warehouse=other, product=variant, on_hand=100)
    assert stock.available(account, [product.id, variant.id]) == {product.id: 3, variant.id: 3}
    assert stock.available(account, [variant.id], warehouse_id=other.id) == {variant.id: 100}


def test_reserve_commit_and_restock(account, product, warehouse):
    stock.receive(account, product.id, 5)
    order = Order(7)
    stock.reserve(account, product.id, 2, holder=order, warehouse_id=warehouse.id)
    assert stock.available(account, [product.id])[product.id] == 3
    assert stock.stock_state(order) == "reserved"

    stock.commit(order)
    item = StockItem.objects.get(product=product)
    assert (item.on_hand, item.reserved) == (3, 0)
    assert stock.stock_state(order) == "deducted"
    assert stock.sold_quantity(order, product.id) == 2

    stock.restock(order)
    assert StockItem.objects.get(product=product).on_hand == 5
    assert stock.stock_state(order) == "returned"


def test_release(account, product, warehouse):
    stock.receive(account, product.id, 1)
    order = Order(8)
    stock.reserve(account, product.id, 1, holder=order, warehouse_id=warehouse.id)
    stock.release(order)
    assert Reservation.objects.get().status == Reservation.Status.RELEASED
    assert stock.available(account, [product.id])[product.id] == 1
    assert stock.stock_state(order) == "cancelled"


def test_insufficient_stock(account, product, warehouse):
    with pytest.raises(stock.InsufficientStock):
        stock.deduct(account, product.id, 1, holder=Order(1), warehouse_id=warehouse.id)


def test_strict_control_blocks_manual_changes(account, product, warehouse):
    warehouse.strict_control = True
    warehouse.save()
    with pytest.raises(stock.StrictControl):
        stock.set_on_hand(account, product.id, 4)


def test_main_product_with_variants_is_not_sellable(account, product):
    Product.objects.create(account=account, catalog=product.catalog, parent=product, name="M", sku="KUBEK-M")
    with pytest.raises(stock.NotSellable):
        stock.receive(account, product.id, 1)
