"""API produktów i wariantów."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from accounts.tests.factories import MembershipFactory
from inventory import services, stock
from inventory.models import Catalog, Movement, PriceChange, PriceGroup, Product, Reservation, StockItem, Warehouse
from licensing import services as licensing

BASE = "/api/inventory"


def send(client, method, url, data=None):
    return getattr(client, method)(url, data or {}, content_type="application/json")


@pytest.fixture
def setup(account):
    return {
        "catalog": Catalog.objects.get(account=account),
        "warehouse": Warehouse.objects.get(account=account),
        "group": PriceGroup.objects.get(account=account),
    }


def create(panel_client, setup, **card):
    group, warehouse = setup["group"], setup["warehouse"]
    payload = {
        "name": "Kubek",
        "sku": "KUBEK",
        "tax_rate": 23,
        "prices": {str(group.id): "49.90"},
        "stock": {str(warehouse.id): 5},
    }
    return send(panel_client, "post", f"{BASE}/products", payload | card)


def create_id(*args, **card):
    response = create(*args, **card)
    assert response.status_code == 200, response.json()
    return response.json()["product"]["id"]


def test_requires_inventory_section(client, account, setup):
    licensing.grant(account, "live")
    member = MembershipFactory(account=account, allowed_sections=["inventory_settings"]).user
    client.force_login(member)
    assert client.get(f"{BASE}/products").status_code == 403


def test_create_product_with_price_and_stock(panel_client, account, owner, setup):
    response = create(panel_client, setup)
    assert response.status_code == 200, response.json()
    product = Product.objects.get(pk=response.json()["product"]["id"])
    assert product.id >= Product.PRODUCT_ID_START
    assert product.price_cents_in(setup["group"].id) == 4990
    assert StockItem.objects.get(product=product).on_hand == 5
    assert Movement.objects.get(product=product).user == owner
    assert PriceChange.objects.get(product=product).amount_cents_after == 4990


def test_create_validation_errors_save_nothing(panel_client, setup):
    group = setup["group"]
    response = create(panel_client, setup, prices={str(group.id): "abc"}, weight_kg="dużo", stock={"1": ""})
    assert response.status_code == 422
    assert response.json()["errors"] == {
        f"prices.{group.id}": ["Podaj kwotę, np. 99.90"],
        "weight_kg": ["Podaj liczbę, np. 12,5"],
        "stock.1": ["Podaj stan (0 lub więcej)"],
    }

    parameters = [{"name": "", "value": ""}, {"name": "Materiał", "value": ""}]
    response = create(panel_client, setup, name=" ", sku="", parameters=parameters, tax_rate=None)
    assert response.status_code == 422
    # Numer wiersza jak w formularzu, choć puste wiersze są pomijane.
    assert set(response.json()["errors"]) == {"name", "sku", "tax_rate", "parameters.1.value"}
    assert not Product.objects.exists()


def test_stock_error_rolls_back_product(panel_client, setup):
    services.set_strict_control(setup["warehouse"], True)
    response = create(panel_client, setup)
    assert response.status_code == 422
    assert f"stock.{setup['warehouse'].id}" in response.json()["errors"]
    assert not Product.objects.exists()


def test_sku_unique_in_catalog(panel_client, setup):
    create(panel_client, setup)
    response = create(panel_client, setup)
    assert response.json()["errors"]["sku"] == ["Ten SKU jest już zajęty w katalogu"]


def test_list_with_search_filters_and_metrics(panel_client, setup):
    create(panel_client, setup)
    create(panel_client, setup, name="Sukienka", sku="LENA", prices={str(setup["group"].id): "199.00"})
    data = panel_client.get(f"{BASE}/products", {"sort": "price", "dir": "desc"}).json()
    assert [p["name"] for p in data["products"]] == ["Sukienka", "Kubek"]
    assert (data["products"][0]["price_min"], data["products"][0]["price_max"]) == ("199.00", "199.00")
    assert data["currency"] == "PLN"
    assert data["products"][0]["stock"] == 5
    assert data["pagination"] == {"page": 1, "pages": 1, "per": 50, "total": 2}

    assert [p["name"] for p in panel_client.get(f"{BASE}/products", {"q": "suk"}).json()["products"]] == ["Sukienka"]
    data = panel_client.get(f"{BASE}/products", {"price_max": "100"}).json()
    assert [p["name"] for p in data["products"]] == ["Kubek"]
    assert data["filters"]["price_max"] == "100.00"
    # Widok (sortowanie) zapamiętany w sesji.
    assert panel_client.get(f"{BASE}/products").json()["view"]["sort"] == "price"


def test_variants_flow(panel_client, account, setup):
    product = Product.objects.get(pk=create_id(panel_client, setup))
    # Produkt prosty z towarem nie może dostać wariantów.
    response = send(panel_client, "post", f"{BASE}/products/{product.id}/variants", {"name": "M"})
    assert response.status_code == 422
    assert "base" in response.json()["errors"]

    stock.set_on_hand(account, product.id, 0)
    StockItem.objects.filter(product=product).delete()
    response = send(panel_client, "post", f"{BASE}/products/{product.id}/variants", {"name": "M", "sku": "KUBEK-M"})
    assert response.status_code == 200, response.json()
    variant_id = response.json()["variant"]["id"]

    card = panel_client.get(f"{BASE}/variants/{variant_id}").json()
    assert card["variant"]["tax_rate"] is None  # dziedziczy z produktu głównego
    assert card["inherited"]["tax_rate"] == 23

    data = panel_client.get(f"{BASE}/products/{product.id}").json()
    assert data["product"]["has_variants"] is True
    assert data["stock"] is None
    assert [v["name"] for v in data["variants"]] == ["M"]

    assert send(panel_client, "delete", f"{BASE}/variants/{variant_id}").status_code == 204


def test_inline_price_and_available(panel_client, setup):
    product_id = create_id(panel_client, setup)
    url = f"{BASE}/products/{product_id}"
    group, warehouse = setup["group"], setup["warehouse"]
    assert (
        send(panel_client, "patch", f"{url}/price", {"price_group_id": group.id, "price": "59.90"}).status_code == 200
    )
    assert Product.objects.get(pk=product_id).prices.get().amount_cents == 5990
    response = send(panel_client, "patch", f"{url}/price", {"price_group_id": group.id, "price": "x"})
    assert response.status_code == 422
    assert send(panel_client, "patch", f"{url}/available", {"warehouse_id": warehouse.id, "available": 9}).json() == {
        "warehouse_id": warehouse.id,
        "on_hand": 9,
        "reserved": 0,
        "available": 9,
    }
    assert StockItem.objects.get(product_id=product_id).on_hand == 9


def test_bulk_status_and_delete(panel_client, setup):
    ids = [create_id(panel_client, setup, sku=sku) for sku in ("A", "B")]
    response = send(
        panel_client, "post", f"{BASE}/products/bulk", {"operation": "status", "new_status": "draft", "ids": ids}
    )
    assert response.json() == {"count": 2}
    payload = {"operation": "delete", "all": True, "catalog_id": setup["catalog"].id, "q": ""}
    response = send(panel_client, "post", f"{BASE}/products/bulk", payload)
    assert response.json() == {"count": 2}
    assert not Product.objects.exists()


def test_duplicate(panel_client, setup):
    product_id = create_id(panel_client, setup)
    copy_id = send(panel_client, "post", f"{BASE}/products/{product_id}/duplicate").json()["product"]["id"]
    copy = Product.objects.get(pk=copy_id)
    assert (copy.name, copy.sku, copy.status) == ("Kubek (kopia)", "KUBEK-KOPIA", "draft")
    assert not StockItem.objects.filter(product=copy).exists()


PNG = b"\x89PNG\r\n\x1a\n"


def test_images(panel_client, setup, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    product_id = create_id(panel_client, setup)
    files = [SimpleUploadedFile(f"{n}.png", PNG, content_type="image/png") for n in ("a", "b")]
    response = panel_client.post(f"{BASE}/products/{product_id}/images", {"images": files})
    assert response.status_code == 200, response.json()
    images = panel_client.get(f"{BASE}/products/{product_id}").json()["images"]
    assert [i["name"] for i in images] == ["a.png", "b.png"]

    send(panel_client, "patch", f"{BASE}/images/{images[1]['id']}", {"position": 0})
    images = panel_client.get(f"{BASE}/products/{product_id}").json()["images"]
    assert [i["name"] for i in images] == ["b.png", "a.png"]

    bad = SimpleUploadedFile("doc.pdf", b"%PDF", content_type="application/pdf")
    response = panel_client.post(f"{BASE}/products/{product_id}/images", {"images": [bad]})
    assert response.status_code == 409


def test_new_product_and_variant_forms(panel_client, setup):
    data = panel_client.get(f"{BASE}/products/new", {"catalog_id": setup["catalog"].id}).json()
    assert data["product"]["tax_rate"] == 23
    assert data["product"]["prices"] == {str(setup["group"].id): None}
    product_id = create_id(panel_client, setup)
    data = panel_client.get(f"{BASE}/products/{product_id}/variants/new").json()
    assert data["variant"]["prices"] == {str(setup["group"].id): "49.90"}  # podpowiedź z ceny produktu


def test_image_type_comes_from_content(panel_client, setup, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    product = Product.objects.get(pk=create_id(panel_client, setup))
    url = f"{BASE}/products/{product.id}/images"
    page = SimpleUploadedFile("x.html", b"<script>alert(1)</script>", content_type="image/png")
    assert panel_client.post(url, {"images": [page]}).status_code == 409
    disguised = SimpleUploadedFile("y.html", PNG + b"<script>", content_type="image/png")
    assert panel_client.post(url, {"images": [disguised]}).status_code == 200
    assert product.images.get().file.name.endswith("y.png")


# --- Nieprawidłowe wartości: błąd pola (422) zamiast błędu serwera ---------------------------------

TOO_BIG = "99999999999"


@pytest.mark.parametrize(
    ("card", "field"),
    [
        ({"category_id": "abc"}, "category_id"),
        ({"category_id": TOO_BIG * 2}, "category_id"),
        ({"tax_rate": "NaN"}, "tax_rate"),
        ({"tax_rate": "Infinity"}, "tax_rate"),
        ({"tax_rate": "101"}, "tax_rate"),
        ({"weight_kg": TOO_BIG}, "weight_kg"),
        ({"length_cm": TOO_BIG}, "length_cm"),
    ],
)
def test_invalid_card_field(panel_client, setup, card, field):
    response = create(panel_client, setup, **card)
    assert response.status_code == 422
    assert any(key.endswith(field) for key in response.json()["errors"])
    assert not Product.objects.exists()


def test_invalid_price_group_key(panel_client, setup):
    assert create(panel_client, setup, prices={"abc": "1"}).status_code == 422


def test_too_big_price_and_stock(panel_client, setup):
    group, warehouse = setup["group"], setup["warehouse"]
    response = create(panel_client, setup, prices={str(group.id): TOO_BIG})
    assert set(response.json()["errors"]) == {f"prices.{group.id}"}

    url = f"{BASE}/products/{create_id(panel_client, setup)}"
    response = send(panel_client, "patch", url, {"stock": {str(warehouse.id): TOO_BIG}})
    assert set(response.json()["errors"]) == {f"stock.{warehouse.id}"}
    response = send(panel_client, "patch", f"{url}/price", {"price_group_id": group.id, "price": TOO_BIG})
    assert set(response.json()["errors"]) == {"price"}
    response = send(panel_client, "patch", f"{url}/available", {"warehouse_id": warehouse.id, "available": TOO_BIG})
    assert set(response.json()["errors"]) == {"available"}


def test_price_and_history_are_saved_together(panel_client, setup, monkeypatch):
    product = Product.objects.get(pk=create_id(panel_client, setup))

    def fail(**kwargs):
        raise RuntimeError

    monkeypatch.setattr(PriceChange.objects, "create", fail)
    with pytest.raises(RuntimeError):
        send(
            panel_client,
            "patch",
            f"{BASE}/products/{product.id}/price",
            {"price_group_id": setup["group"].id, "price": "1"},
        )
    assert product.prices.get().amount_cents == 4990


def test_update_changes_only_sent_fields(panel_client, setup):
    group = setup["group"]
    product_id = create_id(panel_client, setup, ean="590", length_cm="12.5", weight_kg="0.350")
    response = send(panel_client, "patch", f"{BASE}/products/{product_id}", {"name": "Duży kubek"})
    card = response.json()["product"]
    assert (card["name"], card["sku"], card["ean"], card["tax_rate"]) == ("Duży kubek", "KUBEK", "590", 23)
    assert (card["length_cm"], card["weight_kg"], card["width_cm"]) == ("12.5", "0.35", None)
    assert card["prices"] == {str(group.id): "49.90"}

    response = send(
        panel_client, "patch", f"{BASE}/products/{product_id}", {"prices": {str(group.id): None}, "length_cm": None}
    )
    card = response.json()["product"]
    assert (card["prices"], card["length_cm"]) == ({str(group.id): None}, None)
    changes = response.json()["activity"]["price_changes"]
    assert [(c["before"], c["after"]) for c in changes] == [("49.90", None), (None, "49.90")]


def test_partly_rejected_upload(panel_client, setup, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    product_id = create_id(panel_client, setup)
    files = [SimpleUploadedFile("a.png", PNG), SimpleUploadedFile("b.pdf", b"%PDF")]
    data = panel_client.post(f"{BASE}/products/{product_id}/images", {"images": files}).json()
    assert [i["name"] for i in data["images"]] == ["a.png"]
    assert (data["added"], data["errors"]) == (1, ["b.pdf: musi być zdjęciem (JPG, PNG, WEBP lub GIF)"])


def test_reservation_release_and_fulfill(panel_client, account, owner, setup):
    product_id = create_id(panel_client, setup)
    for action, status, on_hand in (("release", "released", 5), ("fulfill", "fulfilled", 3)):
        stock.reserve(account, product_id, 2, holder=owner, warehouse_id=setup["warehouse"].id)
        reservation = Reservation.objects.get(status="active")
        url = f"{BASE}/reservations/{reservation.id}/{action}"
        assert send(panel_client, "post", url).json() == {"id": reservation.id, "status": status}
        assert StockItem.objects.get(product_id=product_id).on_hand == on_hand
        assert send(panel_client, "post", url).status_code == 404
