"""Grupy cenowe."""

from django.db import transaction

from core.errors import ActionError, FormError
from core.names import clean_name, save_unique
from core.ordering import next_position

from ..models import PriceGroup
from ..selectors import config


def create_price_group(account, name, currency):
    group = PriceGroup(
        account=account,
        name=clean_name(name),
        currency=_clean_currency(currency),
        position=next_position(config.price_groups(account)),
    )
    save_unique(group)
    return group


def update_price_group(group, *, name=None, currency=None):
    """Zmienia tylko podane pola."""
    if name is not None:
        group.name = clean_name(name)
    if currency is not None:
        group.currency = _clean_currency(currency)
    save_unique(group)


@transaction.atomic
def make_default(group):
    """Jedna grupa domyślna w koncie."""
    PriceGroup.objects.filter(account_id=group.account_id).exclude(pk=group.pk).update(default=False)
    group.default = True
    group.save(update_fields=["default", "updated_at"])


@transaction.atomic
def delete_price_group(group):
    if group.default:
        raise ActionError("Nie można usunąć domyślnej grupy cenowej.")
    only_in = [c.name for c in group.catalogs.all() if list(c.price_groups.values_list("id", flat=True)) == [group.id]]
    if only_in:
        raise ActionError(f"To jedyna grupa cenowa katalogu „{'”, „'.join(only_in)}” - najpierw zaznacz tam inną.")
    group.delete()


def _clean_currency(currency):
    if currency not in PriceGroup.CURRENCIES:
        raise FormError({"currency": ["Nieobsługiwana waluta"]})
    return currency
