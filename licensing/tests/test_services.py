from datetime import timedelta

import pytest
from django.utils import timezone

from licensing import services as licensing
from licensing.models import ModuleLicense


def test_no_modules(account):
    assert licensing.summary(account) == {"enabled": [], "orders_panel": False, "bundle": None}
    assert licensing.summary(None)["enabled"] == []


def test_bundle(account):
    licensing.grant_bundle(account, "one")
    assert licensing.summary(account) == {
        "enabled": ["live", "multichannel", "chat"],
        "orders_panel": True,
        "bundle": "one",
    }


def test_chat_only_has_no_orders_panel(account):
    licensing.grant(account, "chat")
    assert licensing.is_enabled(account, "chat")
    assert not licensing.orders_panel(account)


def test_trial_expires(account):
    license = licensing.grant(account, "live", trial_days=14)
    assert license.status == ModuleLicense.Status.TRIALING
    assert licensing.is_enabled(account, "live")

    license.trial_ends_at = timezone.now() - timedelta(minutes=1)
    license.save()
    assert not licensing.is_enabled(account, "live")


def test_revoke(account):
    licensing.grant(account, "live")
    licensing.revoke(account, "live")
    assert licensing.enabled_modules(account) == []


def test_unknown_module(account):
    with pytest.raises(licensing.UnknownModule):
        licensing.is_enabled(account, "crm")
