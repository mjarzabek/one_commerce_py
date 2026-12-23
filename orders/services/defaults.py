"""Statusy i grupy, z którymi zaczyna każde konto."""

from django.db import transaction

from ..models import Status, StatusGroup

# Statusy i grupy, które dostaje każde konto na start (potem edytowalne w ustawieniach). Pierwszy jest domyślny.
DEFAULT_STATUS_GROUPS = ["Do realizacji", "Zakończone"]

DEFAULT_STATUSES = [
    ("Nowe", "blue", "Do realizacji"),
    ("Potwierdzone", "violet", "Do realizacji"),
    ("W realizacji", "amber", "Do realizacji"),
    ("Wysłane", "sky", "Zakończone"),
    ("Dostarczone", "green", "Zakończone"),
    ("Anulowane", "red", None),
    ("Zwrócone", "gray", None),
]


@transaction.atomic
def create_defaults(account):
    """Wołane raz, przy utworzeniu konta (orders/signals.py). Potem konto zawsze ma dokładnie jeden status domyślny:
    nie da się go usunąć, a domyślny zmienia tylko `make_default`."""
    groups = {
        name: StatusGroup.objects.create(account=account, name=name, position=i)
        for i, name in enumerate(DEFAULT_STATUS_GROUPS)
    }
    for index, (name, color, group) in enumerate(DEFAULT_STATUSES):
        Status.objects.create(
            account=account,
            name=name,
            color=color,
            status_group=groups.get(group),
            position=index,
            default=index == 0,
        )
