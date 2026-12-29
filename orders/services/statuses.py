"""Statusy: zmiana statusu zamówienia oraz ustawienia statusów i ich grup."""

from django.db import transaction

from core.errors import ActionError, FormError
from core.names import clean_name, save_unique
from core.ordering import apply_order, next_position

from ..models import Status, StatusChange, StatusGroup
from .locking import lock


@transaction.atomic
def change_status(order, status, *, user=None, note=None):
    """Zmienia status (z wpisem w historii). Ten sam status - bez zmian. Status nie rusza magazynu."""
    if status.account_id != order.account_id:
        raise Status.DoesNotExist
    lock(order)
    if order.status_id == status.id:
        return order
    previous = order.status
    order.status = status
    order.save(update_fields=["status"])
    StatusChange.objects.create(
        account_id=order.account_id,
        order=order,
        from_status=previous.name,
        from_status_ref=previous,
        to_status=status.name,
        to_status_ref=status,
        user=user,
        note=(note or "").strip() or None,
    )
    return order


def change_statuses(orders, status, *, user=None):
    """Zmiana statusów wielu zamówień. Zwraca liczbę zamówień, którym status faktycznie się zmienił."""
    count = 0
    for order in orders.exclude(status=status).select_related("status"):
        change_status(order, status, user=user)
        count += 1
    return count


def create_status(account, *, name, color, status_group_id):
    status = Status(
        account=account,
        name=clean_name(name),
        color=color,
        status_group=_group(account, status_group_id),
        position=next_position(Status.objects.filter(account=account)),
    )
    return save_unique(status)


def update_status(status, **changes):
    """Zmienia tylko podane pola: `name`, `color`, `status_group_id` (None - bez grupy)."""
    if "name" in changes:
        status.name = clean_name(changes["name"])
    if "color" in changes:
        status.color = changes["color"]
    if "status_group_id" in changes:
        group = _group(status.account, changes["status_group_id"])
        moved = (group.id if group else None) != status.status_group_id
        status.status_group = group
        if moved:  # po przeniesieniu do innej grupy status trafia na jej koniec
            status.position = next_position(Status.objects.filter(account_id=status.account_id))
    return save_unique(status)


@transaction.atomic
def make_default(status):
    Status.objects.filter(account_id=status.account_id).exclude(pk=status.pk).update(default=False)
    status.default = True
    status.save(update_fields=["default", "updated_at"])


def delete_status(status):
    if status.default:
        raise ActionError("Nie można usunąć statusu domyślnego - najpierw ustaw inny jako domyślny.")
    if status.orders.exists():
        raise ActionError("Nie można usunąć statusu, który mają zamówienia - najpierw przenieś je do innego statusu.")
    status.delete()


def create_status_group(account, name):
    return save_unique(
        StatusGroup(
            account=account, name=clean_name(name), position=next_position(StatusGroup.objects.filter(account=account))
        )
    )


def rename_status_group(group, name):
    group.name = clean_name(name)
    return save_unique(group)


@transaction.atomic
def reorder_statuses(account, *, groups, sections):
    """Kolejność grup (`groups` - id) i statusów w grupach (`sections` - [{status_group_id, statuses: [id]}],
    status_group_id pusty = bez grupy). Status przeciągnięty do innej grupy zmienia grupę."""
    group_scope = StatusGroup.objects.filter(account=account)
    status_scope = Status.objects.filter(account=account)
    apply_order(group_scope, groups)
    position = 0
    for section in sections:
        raw = section.get("status_group_id")
        group_id = None
        if raw not in (None, ""):
            group = group_scope.filter(pk=raw).first()
            if group is None:
                continue
            group_id = group.id
        position = apply_order(status_scope, section.get("statuses"), start=position, status_group_id=group_id)


def _group(account, group_id):
    if group_id is None:
        return None
    group = StatusGroup.objects.filter(account=account, pk=group_id).first()
    if group is None:
        raise FormError({"status_group_id": ["Grupa nie należy do konta"]})
    return group
