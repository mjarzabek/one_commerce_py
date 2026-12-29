import pytest
from django.test import Client

from licensing import services as licensing

from .factories import PASSWORD, MembershipFactory


@pytest.fixture
def client():
    # Wymuszamy sprawdzanie CSRF, jak w prawdziwej przeglądarce.
    return Client(enforce_csrf_checks=True)


def csrf_token(client):
    return client.get("/api/auth/csrf").json()["csrf_token"]


def login(client, email, password=PASSWORD):
    return client.post(
        "/api/auth/login",
        {"email_address": email, "password": password},
        content_type="application/json",
        headers={"X-CSRFToken": csrf_token(client)},
    )


def test_me_requires_login(client, db):
    assert client.get("/api/auth/me").status_code == 401


def test_login_returns_shared_data(client, account, owner):
    licensing.grant(account, "live")

    response = login(client, f"  {owner.email_address.upper()} ")

    assert response.status_code == 200
    data = response.json()
    assert data["auth"]["user"]["email_address"] == owner.email_address
    assert data["auth"]["user"]["initials"] == owner.initials
    assert data["account"] == {"id": account.id, "name": account.name}
    assert data["modules"] == {"enabled": ["live"], "orders_panel": True, "bundle": None}
    assert data["permissions"]["owner"] is True
    assert client.get("/api/auth/me").json() == data


def test_login_with_wrong_password(client, owner):
    response = login(client, owner.email_address, "zle-haslo")

    assert response.status_code == 422
    assert response.json() == {"errors": {"email_address": ["Nieprawidłowy e-mail lub hasło."]}}


def test_login_requires_csrf(client, owner):
    response = client.post(
        "/api/auth/login",
        {"email_address": owner.email_address, "password": PASSWORD},
        content_type="application/json",
    )
    assert response.status_code == 403


def test_login_validation_errors(client, db):
    response = client.post(
        "/api/auth/login", {}, content_type="application/json", headers={"X-CSRFToken": csrf_token(client)}
    )
    assert response.status_code == 422
    assert set(response.json()["errors"]) == {"email_address", "password"}


def test_member_permissions(client, account):
    member = MembershipFactory(account=account, allowed_sections=["orders"]).user
    data = login(client, member.email_address).json()
    assert data["permissions"] == {"owner": False, "sections": ["orders"]}


def test_logout(client, owner):
    login(client, owner.email_address)
    token = client.cookies["csrftoken"].value

    assert client.post("/api/auth/logout", headers={"X-CSRFToken": token}).status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_login_is_rate_limited(client, owner):
    statuses = [login(client, owner.email_address, "zle").status_code for _ in range(11)]
    assert statuses[-1] == 429
