"""API panelu zamówień i ustawień (Rails: spec/requests/orders/*)."""

import pytest

from accounts.tests.factories import MembershipFactory
from inventory import products, stock
from inventory import services as inventory
from licensing import services as licensing
from orders import services
from orders.models import Status

BASE = "/api/orders"


def send(client, method, url, data=None):
    return getattr(client, method)(url, data or {}, content_type="application/json")


@pytest.fixture
def order(account):
    inventory.ensure_setup(account)
    group = inventory.default_price_group(account)
    product = products.create_product(account, {"name": "Kubek", "sku": "KUBEK", "prices": {group.id: 4900}})
    stock.receive(account, product.id, 5)
    return services.create_from(
        account, source="manual", items=[{"product_id": product.id, "quantity": 1}], customer={"name": "Jan Nowak"}
    )


def test_list_and_show(panel_client, order):
    data = panel_client.get(BASE).json()
    assert [o["number"] for o in data["orders"]] == [order.number]
    assert data["totalCount"] == 1
    assert data["statusTree"]["groups"][0]["statuses"][0]["count"] == 1
    assert [o["number"] for o in panel_client.get(BASE, {"q": "nowak"}).json()["orders"]] == [order.number]
    assert panel_client.get(BASE, {"payment": "paid"}).json()["orders"] == []

    card = panel_client.get(f"{BASE}/{order.id}").json()
    assert card["order"]["items"][0]["name"] == "Kubek"
    assert card["order"]["stock"]["state"] == "reserved"
    assert card["navigation"]["list"] == "/orders"


def test_actions(panel_client, account, order):
    sent = Status.objects.get(account=account, name="Wysłane")
    assert send(panel_client, "patch", f"{BASE}/{order.id}/status", {"status_id": sent.id}).json()["message"] == (
        "Zmieniono status na „Wysłane”."
    )
    response = send(panel_client, "patch", f"{BASE}/{order.id}/payment", {"paid": "49,00", "payment_method": "cash"})
    assert response.json()["message"] == "Zapisano płatność: opłacone."
    response = send(panel_client, "patch", f"{BASE}/{order.id}/shipping", {"method": "DPD", "price": "abc"})
    assert response.status_code == 422 and "price" in response.json()["errors"]
    item_id = order.items.get().id
    response = send(panel_client, "patch", f"{BASE}/{order.id}/items/{item_id}", {"quantity": "2", "unit_price": "40"})
    assert response.status_code == 200
    order.refresh_from_db()
    assert order.subtotal_cents == 8000
    assert send(panel_client, "delete", f"{BASE}/{order.id}/items/{item_id}").status_code == 409
    products_found = panel_client.get(f"{BASE}/{order.id}/items/products", {"q": "kub"}).json()
    assert products_found[0]["available"] == 3


def test_bulk_status(panel_client, account, order):
    done = Status.objects.get(account=account, name="Dostarczone")
    response = send(panel_client, "post", f"{BASE}/bulk", {"operation": "status", "status_id": done.id, "all": True})
    assert response.json()["message"] == "Zmieniono status 1 zamówienia na „Dostarczone”."


def test_member_sees_only_allowed_statuses(client, account, order):
    licensing.grant(account, "live")
    sent = Status.objects.get(account=account, name="Wysłane")
    member = MembershipFactory(account=account, allowed_sections=["orders"], allowed_status_ids=[sent.id]).user
    client.force_login(member)
    assert client.get(BASE).json()["orders"] == []
    assert client.get(f"{BASE}/{order.id}").status_code == 404
    assert client.get(f"{BASE}/settings/statuses").status_code == 403


def test_settings(panel_client, account):
    services.ensure_setup(account)
    url = f"{BASE}/settings"
    assert send(panel_client, "post", f"{url}/statuses", {"name": "Nowe"}).json()["errors"]["name"] == [
        "Ta nazwa jest już zajęta"
    ]
    assert send(panel_client, "post", f"{url}/statuses", {"name": "Pakowane", "color": "pink"}).status_code == 200
    packed = Status.objects.get(account=account, name="Pakowane")
    assert send(panel_client, "patch", f"{url}/statuses/{packed.id}/default").status_code == 200
    assert send(panel_client, "delete", f"{url}/statuses/{packed.id}").status_code == 409
    tree = panel_client.get(f"{url}/statuses").json()["tree"]
    group = tree["groups"][0]
    send(
        panel_client,
        "patch",
        f"{url}/statuses/reorder",
        {"groups": [group["id"]], "sections": [{"status_group_id": group["id"], "statuses": [packed.id]}]},
    )
    packed.refresh_from_db()
    assert (packed.status_group_id, packed.position) == (group["id"], 0)

    response = send(panel_client, "post", f"{url}/fields", {"name": "Priorytet", "kind": "select", "options": ""})
    assert response.json()["errors"] == {"options": ["Podaj co najmniej jedną wartość listy"]}
    send(panel_client, "post", f"{url}/fields", {"name": "Priorytet", "kind": "select", "options": "A\nB\n"})
    assert panel_client.get(f"{url}/fields").json()["fields"][0]["options"] == ["A", "B"]
