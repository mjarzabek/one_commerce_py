"""Ustawienia › Użytkownicy."""

import pytest

from accounts.models import Membership, User
from accounts.tests.factories import MembershipFactory
from orders.models import Status

URL = "/api/settings/users"
GOOD_PASSWORD = "sznurek-47-kubek"


def send(client, method, url, data=None):
    return getattr(client, method)(url, data or {}, content_type="application/json")


def test_owner_only(client, account):
    member = MembershipFactory(account=account).user
    client.force_login(member)
    assert client.get(URL).status_code == 403


def test_add_update_remove_member(panel_client, account):
    status = Status.objects.filter(account=account)[0]
    payload = {
        "name": "Piotr",
        "email_address": "Piotr@Example.com",
        "password": "krotkie",
        "all_sections": False,
        "allowed_sections": ["orders"],
        "all_statuses": False,
        "allowed_status_ids": [status.id],
    }
    assert set(send(panel_client, "post", URL, payload).json()["errors"]) == {"password"}
    assert send(panel_client, "post", URL, payload | {"password": GOOD_PASSWORD}).status_code == 200
    membership = Membership.objects.get(user__email_address="piotr@example.com")
    assert (membership.allowed_sections, membership.allowed_status_ids) == (["orders"], [status.id])

    response = send(
        panel_client, "post", URL, payload | {"password": GOOD_PASSWORD, "email_address": "piotr@example.com"}
    )
    assert response.json()["errors"]["email_address"] == ["Użytkownik z tym e-mailem już istnieje"]
    response = send(panel_client, "patch", f"{URL}/{membership.id}", payload | {"allowed_status_ids": [999999]})
    assert response.json()["errors"]["allowed_status_ids"] == ["Zawierają nieznany status"]

    data = panel_client.get(URL).json()
    assert [m["role"] for m in data["members"]] == ["owner", "member"]
    owner_id = data["members"][0]["id"]
    assert send(panel_client, "delete", f"{URL}/{owner_id}").status_code == 409
    assert send(panel_client, "delete", f"{URL}/{membership.id}").status_code == 204
    assert not User.objects.filter(email_address="piotr@example.com").exists()


def test_member_with_deleted_status_can_be_saved(panel_client, account):
    kept, deleted = Status.objects.filter(account=account, default=False)[:2]
    membership = MembershipFactory(account=account, allowed_status_ids=[kept.id, deleted.id])
    payload = {
        "name": "Piotr",
        "email_address": "piotr@example.com",
        "all_statuses": False,
        "allowed_status_ids": [kept.id, deleted.id],
    }
    deleted.delete()
    assert send(panel_client, "patch", f"{URL}/{membership.id}", payload).status_code == 200
    membership.refresh_from_db()
    assert membership.allowed_status_ids == [kept.id]


@pytest.mark.parametrize("password", ["", "krotkie", "password123", "8374650192", "piotr@example.com"])
def test_weak_password_is_rejected(panel_client, password):
    payload = {
        "name": "Piotr",
        "email_address": "piotr@example.com",
        "password": password,
        "all_sections": True,
        "all_statuses": True,
    }
    assert set(send(panel_client, "post", URL, payload).json()["errors"]) == {"password"}


def test_full_access_must_be_explicit(panel_client):
    payload = {"name": "Piotr", "email_address": "piotr@example.com", "password": GOOD_PASSWORD}
    assert set(send(panel_client, "post", URL, payload).json()["errors"]) == {"all_sections", "all_statuses"}
    assert not User.objects.filter(email_address="piotr@example.com").exists()


def test_update_keeps_omitted_fields(panel_client, account):
    status = Status.objects.filter(account=account)[0]
    membership = MembershipFactory(account=account, allowed_sections=["orders"], allowed_status_ids=[status.id])
    url = f"{URL}/{membership.id}"
    email = membership.user.email_address

    data = send(panel_client, "patch", url, {"name": "Nowe Imię"}).json()
    assert (data["name"], data["email_address"]) == ("Nowe Imię", email)
    assert (data["allowed_sections"], data["allowed_status_ids"]) == (["orders"], [status.id])

    data = send(panel_client, "patch", url, {"all_sections": True}).json()
    assert (data["allowed_sections"], data["allowed_status_ids"]) == (None, [status.id])
    # Sama lista ogranicza dostęp; `all_sections: false` bez listy nie mówi, co zostawić.
    assert send(panel_client, "patch", url, {"allowed_sections": ["inventory"]}).json()["allowed_sections"] == [
        "inventory"
    ]
    assert set(send(panel_client, "patch", url, {"all_sections": False}).json()["errors"]) == {"allowed_sections"}


def test_unknown_section_is_rejected(panel_client, account):
    membership = MembershipFactory(account=account, allowed_sections=["orders"])
    response = send(panel_client, "patch", f"{URL}/{membership.id}", {"allowed_sections": ["x"]})
    assert response.json()["errors"] == {"allowed_sections": ["Zawierają nieznaną zakładkę"]}
