import pytest

from accounts.tests.factories import AccountFactory, MembershipFactory
from inventory import selectors, services
from inventory.models import Catalog, Category, Movement, PriceGroup, Product, StockItem, Warehouse
from licensing import services as licensing

BASE = "/api/inventory/settings"


def patch(client, url, data):
    return client.patch(url, data, content_type="application/json")


def post(client, url, data):
    return client.post(url, data, content_type="application/json")


def make_product(account, catalog, **attrs):
    return Product.objects.create(account=account, catalog=catalog, name="Kubek", tax_rate=23, **attrs)


@pytest.fixture
def setup(account):
    return {
        "catalog": Catalog.objects.get(account=account),
        "warehouse": Warehouse.objects.get(account=account),
        "group": PriceGroup.objects.get(account=account),
    }


# --- Dostęp i konfiguracja ----------------------------------------------------------------------


def test_requires_login(client, db):
    assert client.get(f"{BASE}/general").status_code == 401


def test_requires_orders_panel(client, account, owner):
    licensing.grant(account, "chat")
    client.force_login(owner)
    assert client.get(f"{BASE}/general").status_code == 402


def test_requires_section(client, account):
    licensing.grant(account, "live")
    member = MembershipFactory(account=account, allowed_sections=["inventory"]).user
    client.force_login(member)
    assert client.get(f"{BASE}/general").status_code == 403


def test_new_account_has_default_setup(panel_client, account):
    data = panel_client.get(f"{BASE}/general").json()

    warehouse = Warehouse.objects.get(account=account)
    assert data["warehouses"] == [{"id": warehouse.id, "name": "Magazyn główny"}]
    assert data["sources"]["live"] == {"enabled": True, "warehouse_id": warehouse.id}
    assert PriceGroup.objects.get(account=account).default
    catalog = Catalog.objects.get(account=account)
    assert list(catalog.warehouses.all()) == [warehouse]

    panel_client.get(f"{BASE}/general")
    assert Catalog.objects.filter(account=account).count() == 1


def test_update_source(panel_client, account, setup):
    other = services.create_warehouse(account, "Sklep")

    response = patch(panel_client, f"{BASE}/sources", {"source": "live", "enabled": False, "warehouse_id": other.id})

    assert response.json() == {"enabled": False, "warehouse_id": other.id}
    assert selectors.source_settings(account)["live"] == {"enabled": False, "warehouse_id": other.id}
    assert patch(panel_client, f"{BASE}/sources", {"source": "xxx"}).status_code == 422


def test_cannot_use_other_accounts_records(panel_client, setup):
    foreign = AccountFactory()
    foreign_catalog = Catalog.objects.get(account=foreign)
    foreign_warehouse = Warehouse.objects.get(account=foreign)

    assert patch(panel_client, f"{BASE}/catalogs/{foreign_catalog.id}", {"name": "X"}).status_code == 404
    assert panel_client.delete(f"{BASE}/warehouses/{foreign_warehouse.id}").status_code == 404
    response = post(
        panel_client,
        f"{BASE}/catalogs",
        {"name": "Hurt", "warehouse_ids": [foreign_warehouse.id], "price_group_ids": [setup["group"].id]},
    )
    assert response.json()["errors"] == {"warehouse_ids": ["Magazyn nie należy do konta"]}


# --- Katalogi -----------------------------------------------------------------------------------


def test_create_catalog_validation(panel_client, setup):
    response = post(panel_client, f"{BASE}/catalogs", {"name": " ", "warehouse_ids": [], "price_group_ids": []})

    assert response.status_code == 422
    assert response.json()["errors"] == {
        "name": ["Podaj nazwę"],
        "warehouse_ids": ["Wybierz co najmniej jeden magazyn"],
        "price_group_ids": ["Wybierz co najmniej jedną grupę cenową"],
    }


def test_create_and_list_catalogs(panel_client, account, setup):
    payload = {"name": "Hurt", "warehouse_ids": [str(setup["warehouse"].id)], "price_group_ids": [setup["group"].id]}
    created = post(panel_client, f"{BASE}/catalogs", payload).json()
    assert created == {
        "id": created["id"],
        "name": "Hurt",
        "products": 0,
        "warehouse_ids": [setup["warehouse"].id],
        "price_group_ids": [setup["group"].id],
    }
    assert post(panel_client, f"{BASE}/catalogs", payload).json()["errors"] == {"name": ["Ta nazwa jest już zajęta"]}

    make_product(account, setup["catalog"])
    data = panel_client.get(f"{BASE}/catalogs").json()
    assert [(c["name"], c["products"]) for c in data["catalogs"]] == [("Domyślny", 1), ("Hurt", 0)]
    assert data["catalogs"][1]["warehouse_ids"] == [setup["warehouse"].id]


def test_cannot_unselect_warehouse_with_stock(panel_client, account, setup):
    catalog, warehouse = setup["catalog"], setup["warehouse"]
    shop = services.create_warehouse(account, "Sklep")
    product = make_product(account, catalog, sku="K1")
    StockItem.objects.create(account=account, warehouse=warehouse, product=product, on_hand=3)

    response = patch(
        panel_client,
        f"{BASE}/catalogs/{catalog.id}",
        {"name": "Domyślny", "warehouse_ids": [shop.id], "price_group_ids": [setup["group"].id]},
    )

    assert response.json()["errors"] == {
        "warehouse_ids": ["Nie można odznaczyć magazynu z towarem produktów z tego katalogu: Magazyn główny"]
    }


def test_delete_catalog_rules(panel_client, account, setup):
    catalog = setup["catalog"]
    response = panel_client.delete(f"{BASE}/catalogs/{catalog.id}")
    assert response.status_code == 409
    assert response.json() == {"detail": "Konto musi mieć co najmniej jeden katalog."}

    other = services.save_catalog(
        account, None, name="Hurt", warehouse_ids=[setup["warehouse"].id], price_group_ids=[setup["group"].id]
    )
    make_product(account, other)
    assert panel_client.delete(f"{BASE}/catalogs/{other.id}").json() == {
        "detail": "Nie można usunąć katalogu z produktami."
    }

    assert panel_client.delete(f"{BASE}/catalogs/{catalog.id}").status_code == 204
    assert not Catalog.objects.filter(pk=catalog.id).exists()


# --- Magazyny -----------------------------------------------------------------------------------


def test_warehouses_crud(panel_client, account, setup):
    assert post(panel_client, f"{BASE}/warehouses", {"name": "Sklep"}).status_code == 200
    shop = Warehouse.objects.get(account=account, name="Sklep")
    assert shop.position == 1

    assert patch(panel_client, f"{BASE}/warehouses/{shop.id}", {"name": "Magazyn główny"}).status_code == 422
    assert patch(panel_client, f"{BASE}/warehouses/{shop.id}", {"strict_control": True}).json()["strict_control"]
    shop.refresh_from_db()
    assert shop.strict_control

    data = panel_client.get(f"{BASE}/warehouses").json()
    assert [(w["name"], w["catalogs"]) for w in data["warehouses"]] == [
        ("Magazyn główny", [{"id": setup["catalog"].id, "name": "Domyślny"}]),
        ("Sklep", []),
    ]

    assert panel_client.delete(f"{BASE}/warehouses/{shop.id}").status_code == 204


def test_delete_warehouse_rules(panel_client, account, setup):
    main = setup["warehouse"]
    assert panel_client.delete(f"{BASE}/warehouses/{main.id}").json() == {
        "detail": "To jedyny magazyn katalogu „Domyślny” - najpierw zaznacz tam inny magazyn."
    }

    shop = services.create_warehouse(account, "Sklep")
    services.update_source_setting(account, "manual", warehouse=shop)
    assert "źródła zamówień" in panel_client.delete(f"{BASE}/warehouses/{shop.id}").json()["detail"]

    product = make_product(account, setup["catalog"])
    Movement.objects.create(
        account=account,
        warehouse=shop,
        product=product,
        quantity=1,
        on_hand_before=0,
        on_hand_after=1,
        reason="receipt",
    )
    assert panel_client.delete(f"{BASE}/warehouses/{shop.id}").json() == {
        "detail": "Nie można usunąć magazynu, który ma towar lub historię ruchów."
    }


# --- Grupy cenowe -------------------------------------------------------------------------------


def test_price_groups(panel_client, account, setup):
    assert post(panel_client, f"{BASE}/prices", {"name": "EU", "currency": "JPY"}).json()["errors"] == {
        "currency": ["Nieobsługiwana waluta"]
    }
    assert post(panel_client, f"{BASE}/prices", {"name": "EU", "currency": "EUR"}).status_code == 200
    eu = PriceGroup.objects.get(account=account, name="EU")

    assert patch(panel_client, f"{BASE}/prices/{eu.id}", {"default": True}).json()["default"]
    assert list(PriceGroup.objects.filter(account=account, default=True)) == [eu]

    data = panel_client.get(f"{BASE}/prices").json()
    assert [g["name"] for g in data["price_groups"]] == ["EU", "Detal"]
    assert data["currencies"] == PriceGroup.CURRENCIES

    assert panel_client.delete(f"{BASE}/prices/{eu.id}").json() == {
        "detail": "Nie można usunąć domyślnej grupy cenowej."
    }
    detal = setup["group"]
    assert (
        "jedyna grupa cenowa katalogu „Domyślny”" in panel_client.delete(f"{BASE}/prices/{detal.id}").json()["detail"]
    )


def test_new_records_go_to_the_end_after_deletion(account, setup):
    """Pozycja liczona z liczby rekordów powtórzyłaby się po usunięciu."""
    first, second = (services.create_price_group(account, name, "PLN") for name in ("A", "B"))
    first.delete()
    assert services.create_price_group(account, "C", "PLN").position > second.position


def test_price_group_update_keeps_omitted_fields(panel_client, account, setup):
    eu = services.create_price_group(account, "EU", "EUR")
    assert patch(panel_client, f"{BASE}/prices/{eu.id}", {"name": "Europa"}).status_code == 200
    eu.refresh_from_db()
    assert (eu.name, eu.currency) == ("Europa", "EUR")
    assert patch(panel_client, f"{BASE}/prices/{eu.id}", {"currency": "CZK"}).status_code == 200
    eu.refresh_from_db()
    assert (eu.name, eu.currency) == ("Europa", "CZK")
    assert patch(panel_client, f"{BASE}/prices/{eu.id}", {"name": ""}).status_code == 422


# --- Kategorie ----------------------------------------------------------------------------------


def test_categories_tree(panel_client, account, setup):
    catalog = setup["catalog"]
    assert (
        post(panel_client, f"{BASE}/categories", {"name": "Odzież", "catalog_id": "", "parent_id": ""}).status_code
        == 200
    )
    clothes = Category.objects.get(name="Odzież")
    post(panel_client, f"{BASE}/categories", {"name": "Sukienki", "catalog_id": catalog.id, "parent_id": clothes.id})
    dresses = Category.objects.get(name="Sukienki")

    data = panel_client.get(f"{BASE}/categories").json()
    assert [(c["path"], c["source"]) for c in data["categories"]] == [
        ("Odzież", "manual"),
        ("Odzież › Sukienki", "manual"),
    ]

    # Duplikat w tym samym miejscu drzewa - bez względu na wielkość liter.
    duplicate = post(panel_client, f"{BASE}/categories", {"name": "odzież", "catalog_id": "", "parent_id": ""})
    assert duplicate.json()["errors"] == {"name": ["Ta nazwa jest już zajęta"]}

    # Pętla w drzewie.
    cycle = patch(
        panel_client,
        f"{BASE}/categories/{clothes.id}",
        {"name": "Odzież", "catalog_id": catalog.id, "parent_id": dresses.id},
    )
    assert cycle.json()["errors"]["parent_id"] == [
        "Kategoria nie może być nadrzędną samej siebie ani swojej podkategorii"
    ]

    # Ogólna kategoria nie może mieć nadrzędnej z katalogu.
    general = post(panel_client, f"{BASE}/categories", {"name": "Letnie", "catalog_id": "", "parent_id": dresses.id})
    assert general.json()["errors"] == {"parent_id": ["Kategoria ogólna może mieć tylko ogólną kategorię nadrzędną"]}

    assert panel_client.delete(f"{BASE}/categories/{clothes.id}").status_code == 409

    product = make_product(account, catalog, category=dresses)
    assert panel_client.delete(f"{BASE}/categories/{dresses.id}").status_code == 204
    product.refresh_from_db()
    assert product.category is None


def test_category_catalog_change_rules(panel_client, account, setup):
    general = services.save_category(account, None, name="Ogólna", catalog=None, parent=None)
    other = services.save_catalog(
        account, None, name="Hurt", warehouse_ids=[setup["warehouse"].id], price_group_ids=[setup["group"].id]
    )
    make_product(account, setup["catalog"], category=general)

    response = patch(panel_client, f"{BASE}/categories/{general.id}", {"name": "Ogólna", "catalog_id": other.id})

    assert response.json()["errors"] == {"catalog_id": ["Kategorię mają produkty z innego katalogu"]}


def test_product_ids_start_high(account, setup):
    assert make_product(account, setup["catalog"]).id >= Product.PRODUCT_ID_START


def test_counters_are_not_multiplied(panel_client, account, setup):
    """Liczniki z annotate: dwa produkty w dwóch magazynach i grupach nie mogą się przemnożyć."""
    catalog, warehouse, group = setup["catalog"], setup["warehouse"], setup["group"]
    shop = services.create_warehouse(account, "Sklep")
    catalog.warehouses.add(shop)
    catalog.price_groups.add(services.create_price_group(account, "Hurt", "PLN"))
    for sku in ("A", "B"):
        product = make_product(account, catalog, sku=sku)
        services.set_price(product, group.id, 100)
        for place in (warehouse, shop):
            StockItem.objects.create(account=account, warehouse=place, product=product, on_hand=3)

    assert [c["products"] for c in panel_client.get(f"{BASE}/catalogs").json()["catalogs"]] == [2]
    assert [w["units"] for w in panel_client.get(f"{BASE}/warehouses").json()["warehouses"]] == [6, 6]
    assert [g["priced"] for g in panel_client.get(f"{BASE}/prices").json()["price_groups"]] == [2, 0]


def test_catalog_and_category_update_keep_omitted_fields(panel_client, account, setup):
    catalog, warehouse, group = setup["catalog"], setup["warehouse"], setup["group"]
    data = patch(panel_client, f"{BASE}/catalogs/{catalog.id}", {"name": "Główny"}).json()
    assert (data["name"], data["warehouse_ids"], data["price_group_ids"]) == ("Główny", [warehouse.id], [group.id])

    parent = services.save_category(account, None, name="Odzież", catalog=None, parent=None)
    category = services.save_category(account, None, name="Buty", catalog=catalog, parent=parent)
    url = f"{BASE}/categories/{category.id}"
    data = patch(panel_client, url, {"name": "Obuwie"}).json()
    assert (data["name"], data["catalog_id"], data["parent_id"]) == ("Obuwie", catalog.id, parent.id)
    data = patch(panel_client, url, {"parent_id": ""}).json()
    assert (data["name"], data["catalog_id"], data["parent_id"]) == ("Obuwie", catalog.id, None)
