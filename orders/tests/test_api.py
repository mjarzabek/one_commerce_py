"""API panelu zamówień i ustawień."""

import pytest

from accounts.tests.factories import MembershipFactory
from inventory import selectors as inventory_selectors
from inventory import services as inventory
from inventory import stock
from inventory.models import ProductImage
from licensing import services as licensing
from orders import services
from orders.models import Status

BASE = "/api/orders"


def send(client, method, url, data=None):
    return getattr(client, method)(url, data or {}, content_type="application/json")


@pytest.fixture
def order(account):
    group = inventory_selectors.default_price_group(account)
    product = inventory.create_product(account, {"name": "Kubek", "sku": "KUBEK", "prices": {group.id: 4900}})
    stock.receive(account, product.id, 5)
    return services.create_from(
        account, source="manual", items=[{"product_id": product.id, "quantity": 1}], customer={"name": "Jan Nowak"}
    )


def numbers(client, **params):
    return [o["number"] for o in client.get(BASE, params).json()["items"]]


def test_list(panel_client, order):
    data = panel_client.get(BASE).json()
    assert (data["total"], data["page"], data["pages"], data["per"]) == (1, 1, 1, 50)
    row = data["items"][0]
    assert row["number"] == order.number and row["status"]["name"] == "Nowe"
    assert (row["total"], row["currency"], row["payment_status"]) == ("49.00", "PLN", "unpaid")
    assert (row["items_count"], row["items_quantity"], row["first_item_name"]) == (1, 1, "Kubek")


def test_list_filters(panel_client, order):
    match = [order.number]
    assert numbers(panel_client, q="nowak") == match
    assert numbers(panel_client, q="kowalski") == []
    assert numbers(panel_client, status=order.status_id) == match
    assert numbers(panel_client, group=order.status.status_group_id) == match
    assert numbers(panel_client, group=0) == match  # 0 = bez filtra
    assert numbers(panel_client, source="manual") == match
    assert numbers(panel_client, source="live") == []
    assert numbers(panel_client, total_min="49.00", total_max="49") == match
    assert numbers(panel_client, total_min="49.01") == []
    # Bez metody płatności (NULL) też jest nieopłacone; pobranie to osobna pozycja.
    assert numbers(panel_client, payment="unpaid") == match
    services.update_payment(order, paid_cents=0, payment_method="cod")
    assert numbers(panel_client, payment="unpaid") == []
    assert numbers(panel_client, payment="cod") == match
    services.update_customer(order, name="Jan", email=None, phone="+48 600-100-200")
    assert numbers(panel_client, q="600 100 200") == match


def test_list_rejects_invalid_params(panel_client, order):
    response = panel_client.get(BASE, {"sort": "hasło", "total_min": "99,90"})
    assert response.status_code == 422
    assert set(response.json()["errors"]) == {"sort", "total_min"}


def test_list_order_pages_and_neighbors(panel_client, account, order):
    second = services.create_from(
        account, source="manual", items=[{"name": "Usługa", "quantity": 1, "unit_price_cents": 100}]
    )
    third = services.create_from(
        account, source="manual", items=[{"name": "Usługa", "quantity": 1, "unit_price_cents": 200}]
    )
    assert numbers(panel_client) == [third.number, second.number, order.number]
    assert numbers(panel_client, sort="total", dir="asc") == [second.number, third.number, order.number]
    page = panel_client.get(BASE, {"per": 2, "page": 9}).json()  # strona spoza zakresu → ostatnia
    assert (page["page"], page["pages"], [o["id"] for o in page["items"]]) == (2, 2, [order.id])

    url = f"{BASE}/{second.id}/neighbors"
    assert panel_client.get(url).json() == {"previous_id": third.id, "next_id": order.id}
    assert panel_client.get(url, {"sort": "total", "dir": "asc"}).json() == {"previous_id": None, "next_id": third.id}
    assert panel_client.get(url, {"q": "nowak"}).json() == {"previous_id": None, "next_id": None}


def test_list_query_count_is_constant(panel_client, account, order, django_assert_max_num_queries):
    def count():
        with django_assert_max_num_queries(50) as captured:
            panel_client.get(BASE)
        return len(captured)

    before = count()
    for _ in range(3):
        services.create_from(
            account, source="manual", items=[{"name": "Usługa", "quantity": 1, "unit_price_cents": 100}]
        )
    assert count() == before


def test_dictionaries(panel_client, account, order):
    services.update_shipping(order, method="DPD", price_cents=0)
    field = services.create_custom_field(account, name="Priorytet", kind="select", options=["A"])
    tree = panel_client.get(f"{BASE}/statuses").json()
    assert (tree["groups"][0]["statuses"][0]["name"], tree["groups"][0]["statuses"][0]["count"]) == ("Nowe", 1)
    assert panel_client.get(f"{BASE}/shipping-methods").json() == ["DPD"]
    assert panel_client.get(f"{BASE}/custom-fields").json() == [
        {"id": field.id, "name": "Priorytet", "kind": "select", "options": ["A"]}
    ]


def test_show(panel_client, account, owner, order):
    item = order.items.get()
    data = panel_client.get(f"{BASE}/{order.id}").json()
    assert data["stock_state"] == "reserved" and data["warehouse"]["name"] == "Magazyn główny"
    assert data["items"] == [
        {
            "id": item.id,
            "name": "Kubek",
            "sku": "KUBEK",
            "quantity": 1,
            "tax_rate": 23,
            "unit_price": "49.00",
            "total": "49.00",
            "product": {"id": item.product_id, "parent_id": None, "image_url": None},
        }
    ]
    change = data["status_changes"][0]
    assert (change["from_status"], change["to_status"]) == (None, {"name": "Nowe", "color": "blue"})
    assert change["user_name"] is None and data["status_changed_at"] == change["created_at"]


def test_show_variant_uses_parent_image(panel_client, account, order):
    group = inventory_selectors.default_price_group(account)
    parent = inventory.create_product(
        account, {"name": "Sukienka", "sku": "S"}, variants=[{"name": "M", "sku": "S-M", "prices": {group.id: 100}}]
    )
    variant = parent.variants.get()
    ProductImage.objects.create(account=account, product=parent, file="products/s.jpg")
    stock.receive(account, variant.id, 1)
    services.add_item(order, {"product_id": variant.id, "quantity": 1})
    product = panel_client.get(f"{BASE}/{order.id}").json()["items"][1]["product"]
    assert product == {"id": variant.id, "parent_id": parent.id, "image_url": "/media/products/s.jpg"}


def test_actions_return_updated_order(panel_client, account, owner, order):
    def patch(path, data):
        return send(panel_client, "patch", f"{BASE}/{order.id}{path}", data)

    sent = Status.objects.get(account=account, name="Wysłane")
    data = patch("/status", {"status_id": sent.id, "note": "Nadana"}).json()
    assert data["status"]["name"] == "Wysłane"
    last = data["status_changes"][-1]
    assert (last["from_status"]["name"], last["note"], last["user_name"]) == ("Nowe", "Nadana", owner.name)

    data = patch("/payment", {"paid": "50.00", "payment_method": "cash"}).json()
    assert (data["payment_status"], data["paid"], data["overpaid"]) == ("overpaid", "50.00", "1.00")
    assert patch("/shipping", {"method": "DPD", "price": "abc"}).json()["errors"].keys() == {"price"}
    data = patch("/shipping", {"method": "DPD", "price": "1.00"}).json()
    assert (data["total"], data["payment_status"]) == ("50.00", "paid")
    assert patch("", {"notes": " pilne "}).json()["notes"] == "pilne"
    data = patch("/customer", {"name": "Anna", "email": "a@example.com"}).json()
    assert (data["customer_name"], data["customer_email"]) == ("Anna", "a@example.com")
    data = patch("/address", {"kind": "pickup", "address": {"code": "KRA01", "nip": "x"}}).json()
    assert (data["pickup_point"]["code"], data["pickup_point"]["nip"]) == ("KRA01", None)
    assert patch("/address", {"kind": "inny"}).status_code == 422
    field = services.create_custom_field(account, name="Prezent", kind="boolean", options=[])
    assert patch("/fields", {"values": {str(field.id): True}}).json()["custom_fields"] == {str(field.id): True}


def test_items(panel_client, order):
    url = f"{BASE}/{order.id}/items"
    item_id = order.items.get().id
    data = send(panel_client, "patch", f"{url}/{item_id}", {"quantity": 2, "unit_price": "40.00"}).json()
    assert (data["subtotal"], data["items"][0]["quantity"]) == ("80.00", 2)
    assert send(panel_client, "delete", f"{url}/{item_id}").status_code == 409
    hit = panel_client.get(f"{url}/products", {"q": "kub"}).json()[0]
    assert (hit["available"], hit["price"], hit["currency"]) == (3, "49.00", "PLN")
    data = send(panel_client, "post", url, {"name": "Gratis", "quantity": 1, "unit_price": "0"}).json()
    assert data["items"][1]["product"] is None
    data = send(panel_client, "delete", f"{url}/{item_id}").json()
    assert [i["name"] for i in data["items"]] == ["Gratis"] and data["stock_state"] is None


@pytest.mark.parametrize("paid", ["99,90", "1 299.90", "9.999", "-1.00", "", 99.9, 9990, None, "99999999999.00"])
def test_money_must_be_decimal_text(panel_client, order, paid):
    response = send(panel_client, "patch", f"{BASE}/{order.id}/payment", {"paid": paid})
    assert response.status_code == 422 and list(response.json()["errors"]) == ["paid"]


def test_payment_method_kept_when_omitted_and_cleared_with_null(panel_client, order):
    url = f"{BASE}/{order.id}/payment"
    send(panel_client, "patch", url, {"paid": "0.00", "payment_method": "cod"})
    assert send(panel_client, "patch", url, {"paid": "0.05"}).json()["payment_method"] == "cod"
    data = send(panel_client, "patch", url, {"paid": "0.05", "payment_method": None}).json()
    assert (data["payment_method"], data["paid"]) == (None, "0.05")


def test_item_validation(panel_client, account, order):
    url = f"{BASE}/{order.id}/items"
    product_id = order.items.get().product_id

    def errors(data):
        response = send(panel_client, "post", url, data)
        return response.status_code, response.json().get("errors")

    assert errors({"name": "X", "quantity": 0, "unit_price": "1.00"}) == (
        422,
        {"quantity": ["Podaj liczbę sztuk (co najmniej 1)"]},
    )
    assert errors({"name": "X", "quantity": 1}) == (422, {"unit_price": ["Podaj cenę, np. 99.90"]})
    # Produkt z katalogu bez ceny - cena z grupy cenowej.
    data = send(panel_client, "post", url, {"product_id": product_id, "quantity": 1}).json()
    assert data["items"][1]["unit_price"] == "49.00"


def test_bulk_status(panel_client, account, order):
    url = f"{BASE}/bulk/status"
    done = Status.objects.get(account=account, name="Dostarczone")
    base = {"status_id": done.id}
    assert send(panel_client, "post", url, base).status_code == 409
    assert send(panel_client, "post", url, base | {"all": True, "filters": {"q": "nikt"}}).status_code == 409
    assert send(panel_client, "post", url, base | {"all": True, "excluded_ids": [order.id]}).status_code == 409
    assert send(panel_client, "post", url, base | {"all": True, "filters": {"q": "nowak"}}).json() == {"updated": 1}
    assert send(panel_client, "post", url, base | {"ids": [order.id]}).json() == {"updated": 0}


def test_member_sees_only_allowed_statuses(client, account, order):
    licensing.grant(account, "live")
    sent = Status.objects.get(account=account, name="Wysłane")
    member = MembershipFactory(account=account, allowed_sections=["orders"], allowed_status_ids=[sent.id]).user
    client.force_login(member)
    assert client.get(BASE).json()["items"] == []
    assert client.get(f"{BASE}/{order.id}").status_code == 404
    tree = client.get(f"{BASE}/statuses").json()
    assert [s["name"] for g in tree["groups"] for s in g["statuses"]] == ["Wysłane"]
    assert send(client, "post", f"{BASE}/bulk/status", {"status_id": sent.id, "ids": [order.id]}).status_code == 409
    assert client.get(f"{BASE}/settings/statuses").status_code == 403


def test_settings(panel_client, account):
    url = f"{BASE}/settings"
    assert send(panel_client, "post", f"{url}/statuses", {"name": "Nowe"}).json()["errors"]["name"] == [
        "Ta nazwa jest już zajęta"
    ]
    assert send(panel_client, "post", f"{url}/statuses", {"name": "Pakowane", "color": "pink"}).status_code == 200
    packed = Status.objects.get(account=account, name="Pakowane")
    assert send(panel_client, "patch", f"{url}/statuses/{packed.id}/default").status_code == 200
    assert send(panel_client, "delete", f"{url}/statuses/{packed.id}").status_code == 409
    tree = panel_client.get(f"{url}/statuses").json()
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


def test_settings_update_keeps_omitted_fields(panel_client, account):
    url = f"{BASE}/settings"
    status = Status.objects.get(account=account, name="Wysłane")
    data = send(panel_client, "patch", f"{url}/statuses/{status.id}", {"name": "Nadane"}).json()
    assert (data["name"], data["color"], data["status_group_id"]) == ("Nadane", "sky", status.status_group_id)
    # Formularz wysyła "" dla statusu bez grupy.
    data = send(panel_client, "patch", f"{url}/statuses/{status.id}", {"status_group_id": ""}).json()
    assert (data["name"], data["color"], data["status_group_id"]) == ("Nadane", "sky", None)
    assert send(panel_client, "post", f"{url}/statuses", {"name": "Luzem", "status_group_id": ""}).status_code == 200
    response = send(panel_client, "patch", f"{url}/statuses/{status.id}", {"color": "x"})
    assert response.json()["errors"] == {"color": ["Nieznany kolor"]}

    field = services.create_custom_field(account, name="Priorytet", kind="select", options=["A", "B"])
    data = send(panel_client, "patch", f"{url}/fields/{field.id}", {"name": "Pilność"}).json()
    assert (data["name"], data["options"]) == ("Pilność", ["A", "B"])
    data = send(panel_client, "patch", f"{url}/fields/{field.id}", {"options": "C"}).json()
    assert (data["name"], data["options"]) == ("Pilność", ["C"])
    response = send(panel_client, "post", f"{url}/fields", {"name": "X", "kind": "x"})
    assert response.json()["errors"] == {"kind": ["Wybierz typ pola"]}


def test_order_update_keeps_omitted_fields(panel_client, order):
    def patch(path, data):
        return send(panel_client, "patch", f"{BASE}/{order.id}{path}", data)

    patch("/customer", {"name": "Anna", "email": "a@example.com", "phone": "600100200"})
    data = patch("/customer", {"phone": None}).json()
    assert (data["customer_name"], data["customer_email"], data["customer_phone"]) == ("Anna", "a@example.com", None)

    patch("/shipping", {"method": "DPD", "price": "9.99"})
    data = patch("/shipping", {"price": "5.00"}).json()
    assert (data["shipping_method"], data["shipping_price"]) == ("DPD", "5.00")
    data = patch("/shipping", {"method": "InPost"}).json()
    assert (data["shipping_method"], data["shipping_price"]) == ("InPost", "5.00")

    patch("", {"notes": "pilne"})
    assert patch("", {}).status_code == 422
    assert patch("/address", {"kind": "pickup"}).status_code == 422
    assert panel_client.get(f"{BASE}/{order.id}").json()["notes"] == "pilne"
