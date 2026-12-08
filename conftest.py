import pytest
from django.core.cache import cache

from accounts.tests.factories import AccountFactory, MembershipFactory, UserFactory


@pytest.fixture(autouse=True)
def _clear_cache():
    # Limity zapytań (throttling) trzymane są w cache - czyścimy między testami.
    cache.clear()


@pytest.fixture
def account(db):
    return AccountFactory()


@pytest.fixture
def owner(account):
    return MembershipFactory(account=account, role="owner").user


@pytest.fixture
def user_factory(db):
    return UserFactory
