"""Dokumentacja API: dostęp i parametry w schemacie. Testy działają z DEBUG=False, jak produkcja."""

import pytest

SCHEMA = "/api/openapi.json"


@pytest.mark.parametrize("url", ["/api/docs", SCHEMA])
def test_docs_only_for_staff(client, owner, url):
    assert client.get(url).status_code == 302
    client.force_login(owner)
    assert client.get(url).status_code == 302
    owner.is_staff = True
    owner.save()
    assert client.get(url).status_code == 200


def test_product_list_params_are_documented(client, owner):
    owner.is_staff = True
    owner.save()
    client.force_login(owner)
    operation = client.get(SCHEMA).json()["paths"]["/api/inventory/products"]["get"]
    names = {p["name"] for p in operation["parameters"]}
    assert {"q", "price_min", "status", "catalog_id", "warehouse_id", "sort", "dir", "page", "per"} <= names
