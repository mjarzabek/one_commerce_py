"""Publiczne API licencjonowania (Rails: app/models/licensing.rb).

Jedyne miejsce, które odpowiada na pytanie „czy to konto ma dostęp do modułu X?”.
"""

from datetime import timedelta

from django.utils import timezone

from .models import ModuleLicense

MODULES = ("live", "multichannel", "chat")
BUNDLES = {"one": MODULES}
# Moduły, które tworzą zamówienia - przy nich klient dostaje panel obsługi zamówień.
ORDER_SOURCES = ("live", "multichannel")
TRIAL_DAYS = 14


class UnknownModule(ValueError):
    pass


def normalize(mod):
    key = str(mod)
    if key not in MODULES:
        raise UnknownModule(f"Nieznany moduł: {mod}")
    return key


def enabled_modules(account):
    if account is None:
        return []
    keys = {lic.module_key for lic in ModuleLicense.objects.filter(account=account).usable() if lic.is_usable}
    return [m for m in MODULES if m in keys]


def is_enabled(account, mod):
    return normalize(mod) in enabled_modules(account)


def orders_panel(account):
    return any(m in ORDER_SOURCES for m in enabled_modules(account))


def has_bundle(account, bundle="one"):
    return set(BUNDLES[bundle]) <= set(enabled_modules(account))


def grant(account, mod, *, status=ModuleLicense.Status.ACTIVE, plan="standard", trial_days=None):
    license, _ = ModuleLicense.objects.update_or_create(
        account=account,
        module_key=normalize(mod),
        defaults={
            "status": ModuleLicense.Status.TRIALING if trial_days else status,
            "plan": plan,
            "trial_ends_at": timezone.now() + timedelta(days=trial_days) if trial_days else None,
        },
    )
    return license


def grant_bundle(account, bundle="one", **options):
    return [grant(account, mod, plan=bundle, **options) for mod in BUNDLES[bundle]]


def revoke(account, mod):
    ModuleLicense.objects.filter(account=account, module_key=normalize(mod)).update(
        status=ModuleLicense.Status.CANCELLED
    )


def summary(account):
    """Dane dla frontendu (w Railsach: wspólne propsy Inertia)."""
    enabled = enabled_modules(account)
    return {
        "enabled": enabled,
        "ordersPanel": any(m in ORDER_SOURCES for m in enabled),
        "bundle": "one" if set(BUNDLES["one"]) <= set(enabled) else None,
    }
