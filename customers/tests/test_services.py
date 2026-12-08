import pytest

from customers import services
from customers.models import Customer, Identity


def test_find_or_create_by_identity_reuses_and_fills_in(account):
    first = services.find_or_create_by_identity(
        account, channel="facebook", external_id="1", handle="Anna", attrs={"name": "Anna"}
    )
    again = services.find_or_create_by_identity(
        account, channel="facebook", external_id="1", attrs={"name": "Inna", "email": " ANNA@EXAMPLE.COM "}
    )
    assert again == first
    again.refresh_from_db()
    assert (again.name, again.email) == ("Anna", "anna@example.com")  # nie nadpisuje, uzupełnia
    assert Identity.objects.count() == 1


def test_find_or_create_matches_email(account):
    a = services.find_or_create(account, {"name": "Jan", "email": "jan@example.com", "phone": "+48 600-100-200"})
    assert a.phone == "+48600100200"
    assert services.find_or_create(account, {"email": "JAN@example.com"}) == a
    assert Customer.objects.count() == 1


def test_find_or_create_requires_contact(account):
    with pytest.raises(ValueError):
        services.find_or_create(account, {"name": ""})
