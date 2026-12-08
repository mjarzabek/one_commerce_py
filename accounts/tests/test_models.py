from accounts import services
from accounts.models import ApiToken, Membership

from .factories import MembershipFactory, UserFactory


def test_initials(db):
    assert UserFactory.build(name="Anna Maria Nowak").initials == "AM"


def test_owner_has_all_sections_and_statuses(db):
    membership = MembershipFactory(role="owner", allowed_sections=["orders"], allowed_status_ids=[1])
    membership.refresh_from_db()

    assert membership.allowed_sections is None
    assert membership.sections == list(Membership.SECTIONS)
    assert membership.has_status(999)


def test_member_sections_are_normalized(db):
    membership = MembershipFactory(allowed_sections=["orders", "", "nieznana", "orders", "chat"])

    assert membership.allowed_sections == ["orders", "chat"]
    assert membership.has_section("orders")
    assert not membership.has_section("inventory")


def test_member_without_restrictions(db):
    membership = MembershipFactory(allowed_sections=None)
    assert membership.has_section("inventory")
    assert membership.all_statuses


def test_member_statuses(db):
    membership = MembershipFactory(allowed_status_ids=[3, "5", 0, -1, 3])
    assert membership.allowed_status_ids == [3, 5]
    assert membership.has_status("5")
    assert not membership.has_status(4)


def test_create_with_owner(db):
    account = services.create_with_owner(
        account_name="Butik", user_name="Anna Nowak", email_address=" Anna@Example.com", password="password123"
    )
    user = account.users.get()
    assert user.email_address == "anna@example.com"
    assert user.check_password("password123")
    assert services.default_account_for(user) == account


def test_api_token(account):
    token, raw = ApiToken.issue(account=account, name="Integracja", scopes=["orders:read"])

    assert raw.startswith("one_") and len(raw) == 44
    assert token.token_digest != raw
    assert services.authenticate_api_token(raw) == (account, token)
    assert token.allows("orders:read") and not token.allows("orders:write")

    token.revoke()
    assert services.authenticate_api_token(raw) is None
    assert services.authenticate_api_token("") is None
