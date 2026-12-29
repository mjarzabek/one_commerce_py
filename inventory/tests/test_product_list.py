"""Lista produktów: filtry, sortowanie, strony, zapamiętany widok i akcje masowe na „wszystkich pasujących”."""

import pytest

from inventory.models import Catalog, Price, PriceGroup, Product, StockItem, Warehouse

URL = "/api/inventory/products"


@pytest.fixture
def shop(account):
    """Katalog z trzema produktami: Kubek (50.00, 5 szt.), Sukienka z wariantami S i M (199.00 i 249.00, 2 + 3 szt.)
    oraz Zeszyt - szkic bez ceny i stanu."""
    catalog = Catalog.objects.get(account=account)
    shop = Shop(account, catalog, Warehouse.objects.get(account=account), PriceGroup.objects.get(account=account))
    shop.add("Kubek", sku="KUBEK", ean="590111", price=5000, stock=5, reserved=1)
    dress = shop.add("Sukienka", sku="LENA")
    shop.add("S", parent=dress, sku="LENA-S", ean="590222", price=19900, stock=2)
    shop.add("M", parent=dress, sku="LENA-M", ean="590333", price=24900, stock=3)
    shop.add("Zeszyt", sku="ZESZYT", status="draft")
    return shop


class Shop:
    def __init__(self, account, catalog, warehouse, group):
        self.account, self.catalog, self.warehouse, self.group = account, catalog, warehouse, group

    def add(self, name, *, price=None, stock=None, reserved=0, catalog=None, parent=None, **fields):
        product = Product.objects.create(
            account=self.account,
            catalog=catalog or self.catalog,
            parent=parent,
            name=name,
            tax_rate=None if parent else 23,
            **fields,
        )
        if price is not None:
            Price.objects.create(account=self.account, product=product, price_group=self.group, amount_cents=price)
        if stock is not None:
            StockItem.objects.create(
                account=self.account, product=product, warehouse=self.warehouse, on_hand=stock, reserved=reserved
            )
        return product


def names(client, **params):
    response = client.get(URL, params)
    assert response.status_code == 200, response.content
    return [p["name"] for p in response.json()["products"]]


# --- Filtry -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({}, ["Kubek", "Sukienka", "Zeszyt"]),
        ({"q": "UKI"}, ["Sukienka"]),
        ({"q": " kubek "}, ["Kubek"]),
        ({"sku": "lena-m"}, ["Sukienka"]),  # pasuje wariant
        ({"ean": "0111"}, ["Kubek"]),
        ({"price_min": "200"}, ["Sukienka"]),  # pasuje cena jednego z wariantów
        ({"price_min": "200", "price_max": "240"}, []),
        ({"price_max": "50,00"}, ["Kubek"]),
        ({"stock_min": "5"}, ["Sukienka"]),  # stan rodziny: 2 + 3; Kubek ma 5 - 1 rezerwacja
        ({"stock_max": "0"}, ["Zeszyt"]),
        ({"status": "draft"}, ["Zeszyt"]),
        ({"kind": "variants"}, ["Sukienka"]),
        ({"kind": "simple"}, ["Kubek", "Zeszyt"]),
        ({"kind": "simple", "status": "active"}, ["Kubek"]),
    ],
)
def test_filters(panel_client, shop, params, expected):
    assert names(panel_client, **params) == expected


def test_search_by_id_prefix(panel_client, shop):
    product = Product.objects.get(sku="KUBEK")
    assert names(panel_client, q=str(product.id)) == ["Kubek"]
    variant = Product.objects.get(sku="LENA-S")
    assert names(panel_client, q=f" {variant.id} ") == ["Sukienka"]


def test_invalid_params_in_address_are_ignored(panel_client, shop):
    params = {
        "price_min": "abc",
        "stock_min": "dużo",
        "status": "x",
        "kind": "x",
        "sort": "x",
        "dir": "x",
        "per": "7",
        "page": "x",
        "warehouse_id": "999999999",
        "price_group_id": "x",
        "unknown": "1",
    }
    data = panel_client.get(URL, params | {"sku": "kubek"}).json()
    assert [p["name"] for p in data["products"]] == ["Kubek"]
    assert data["view"] == {
        "q": "",
        "catalog_id": shop.catalog.id,
        "warehouse_id": None,
        "price_group_id": shop.group.id,
        "sort": "name",
        "dir": "asc",
        "per": 50,
    }
    assert not any(value for key, value in data["filters"].items() if key != "sku")


def test_filter_schema_and_values(panel_client, shop):
    data = panel_client.get(URL, {"price_min": "1 299,9", "stock_max": "-3", "status": "active", "sku": " a "}).json()
    assert data["filterSchema"] == [
        {"key": "sku", "label": "SKU", "type": "text", "params": ["sku"]},
        {"key": "ean", "label": "EAN", "type": "text", "params": ["ean"]},
        {
            "key": "price",
            "label": "Cena",
            "type": "money_range",
            "params": ["price_min", "price_max"],
            "unit": shop.group.currency,
        },
        {"key": "stock", "label": "Stan", "type": "range", "params": ["stock_min", "stock_max"], "unit": "szt."},
        {
            "key": "status",
            "label": "Status",
            "type": "select",
            "params": ["status"],
            "options": [{"value": "draft", "label": "Szkic"}, {"value": "active", "label": "Aktywny"}],
        },
        {
            "key": "kind",
            "label": "Typ",
            "type": "select",
            "params": ["kind"],
            "options": [{"value": "simple", "label": "Prosty"}, {"value": "variants", "label": "Z wariantami"}],
        },
    ]
    assert data["filters"] == {
        "sku": "a",
        "ean": "",
        "price_min": "1299.90",
        "price_max": "",
        "stock_min": "",
        "stock_max": "-3",
        "status": "active",
        "kind": "",
    }


# --- Sortowanie, strony, widok ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("sort", "direction", "expected"),
    [
        ("name", "desc", ["Zeszyt", "Sukienka", "Kubek"]),
        ("id", "asc", ["Kubek", "Sukienka", "Zeszyt"]),
        ("sku", "desc", ["Zeszyt", "Sukienka", "Kubek"]),
        ("price", "asc", ["Kubek", "Sukienka", "Zeszyt"]),
        ("price", "desc", ["Sukienka", "Kubek", "Zeszyt"]),  # bez ceny zawsze na końcu
        ("stock", "desc", ["Sukienka", "Kubek", "Zeszyt"]),
        ("created_at", "desc", ["Zeszyt", "Sukienka", "Kubek"]),
    ],
)
def test_sort(panel_client, shop, sort, direction, expected):
    assert names(panel_client, sort=sort, dir=direction) == expected


def test_pages(panel_client, shop):
    for n in range(27):
        shop.add(f"Produkt {n:02d}", sku=f"P{n}")
    data = panel_client.get(URL, {"per": "25", "page": "99"}).json()
    assert data["pagination"] == {"page": 2, "pages": 2, "per": 25, "total": 30}
    assert len(data["products"]) == 5
    assert panel_client.get(URL, {"page": "0"}).json()["pagination"]["page"] == 1


def test_view_is_remembered(panel_client, shop):
    view = {"warehouse_id": shop.warehouse.id, "sort": "stock", "dir": "desc", "per": 25}
    panel_client.get(URL, view | {"q": "kubek", "sku": "KUBEK"})
    saved = panel_client.get(URL).json()
    assert {key: saved["view"][key] for key in view} == view
    assert saved["view"]["q"] == saved["filters"]["sku"] == ""
    # „Wszystkie magazyny” zastępują zapamiętany magazyn - także przy następnym wejściu.
    assert panel_client.get(URL, {"warehouse_id": "all"}).json()["view"]["warehouse_id"] is None
    assert panel_client.get(URL).json()["view"]["warehouse_id"] is None


# --- Akcje na „wszystkich pasujących” -----------------------------------------------------------


def bulk(client, listing, **data):
    """Żądanie jak z panelu: filtry i widok z odpowiedzi listy + akcja."""
    page = client.get(URL, listing).json()
    payload = {**page["filters"], **page["view"], "all": "true", "excluded_ids": [], **data}
    return client.post(f"{URL}/bulk", payload, content_type="application/json")


def main_names():
    return list(Product.objects.main().order_by("name").values_list("name", flat=True))


@pytest.mark.parametrize(
    "listing", [{"q": "suk"}, {"sku": "LENA"}, {"price_min": "100"}, {"stock_min": "5"}, {"kind": "variants"}]
)
def test_bulk_delete_only_matching(panel_client, shop, listing):
    response = bulk(panel_client, listing, operation="delete")
    assert response.json() == {"message": "Usunięto 1 produkt."}
    assert main_names() == ["Kubek", "Zeszyt"]


def test_bulk_status_only_matching(panel_client, shop):
    assert bulk(panel_client, {"sku": "kubek"}, operation="status", new_status="draft").status_code == 200
    assert Product.objects.get(sku="KUBEK").status == "draft"
    assert Product.objects.get(sku="LENA").status == "active"


def test_bulk_only_in_selected_catalog(panel_client, shop):
    other = Catalog.objects.create(account=shop.account, name="Hurt", position=5)
    other.warehouses.add(shop.warehouse)
    other.price_groups.add(shop.group)
    shop.add("Karton", catalog=other, sku="KARTON")
    assert bulk(panel_client, {"catalog_id": other.id}, operation="delete").status_code == 200
    assert main_names() == ["Kubek", "Sukienka", "Zeszyt"]


def test_bulk_skips_excluded(panel_client, shop):
    kept = Product.objects.get(sku="KUBEK").id
    bulk(panel_client, {"kind": "simple"}, operation="delete", excluded_ids=[kept])
    assert main_names() == ["Kubek", "Sukienka"]


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"price_min": "abc"}, 422),
        ({"stock_min": "dużo"}, 422),
        ({"status": "x"}, 422),
        ({"prise_min": "100"}, 422),  # literówka w nazwie filtra
        ({"catalog_id": None}, 422),
        ({"warehouse_id": 999999999}, 409),
        ({"price_group_id": 999999999}, 409),
    ],
)
def test_bulk_never_widens_selection(panel_client, shop, changes, status):
    """Nieprawidłowy parametr listy to błąd - pominięcie go objęłoby akcją więcej produktów."""
    assert bulk(panel_client, {}, operation="delete", **changes).status_code == status
    assert main_names() == ["Kubek", "Sukienka", "Zeszyt"]
