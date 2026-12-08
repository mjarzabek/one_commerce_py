"""Ustawienia › Użytkownicy: osoby z dostępem do konta, ich zakładki i statusy zamówień (Rails:
Accounts::MembersController). Zarządza tylko właściciel; właściciela nie da się usunąć."""

from django.shortcuts import get_object_or_404
from ninja import Router, Schema

from core.auth import panel
from core.schemas import MessageOut, message
from orders.models import StatusGroup

from . import services
from .models import Membership

router = Router(auth=panel(owner=True), tags=["accounts: użytkownicy"])


class MemberIn(Schema):
    name: str = ""
    email_address: str = ""
    password: str = ""
    # true - bez ograniczeń (None w bazie), false - tylko zaznaczone.
    all_sections: bool = True
    allowed_sections: list[str] = []
    all_statuses: bool = True
    allowed_status_ids: list[int] = []


def _member_params(payload):
    return {
        "name": payload.name,
        "email_address": payload.email_address,
        "allowed_sections": None if payload.all_sections else payload.allowed_sections,
        "allowed_status_ids": None if payload.all_statuses else payload.allowed_status_ids,
    }


def _member_json(request, membership):
    user = membership.user
    return {
        "id": membership.id,
        "name": user.name,
        "email_address": user.email_address,
        "initials": user.initials,
        "role": membership.role,
        "self": user.id == request.user.id,
        "allowed_sections": membership.allowed_sections,
        "allowed_status_ids": membership.allowed_status_ids,
    }


def _status_tree(account):
    """Wszystkie statusy konta w grupach - do wyboru dozwolonych statusów."""
    from orders import services as orders

    statuses = list(orders.statuses(account))

    def as_json(status):
        return {"id": status.id, "name": status.name, "color": status.color}

    groups = []
    for group in StatusGroup.objects.filter(account=account):
        members = [s for s in statuses if s.status_group_id == group.id]
        if members:
            groups.append({"id": group.id, "name": group.name, "statuses": [as_json(s) for s in members]})
    return {"groups": groups, "ungrouped": [as_json(s) for s in statuses if s.status_group_id is None]}


@router.get("")
def list_members(request):
    return {
        "members": [_member_json(request, m) for m in services.members(request.account)],
        "sections": [{"key": key, "label": label} for key, label in Membership.SECTIONS.items()],
        "statusTree": _status_tree(request.account),
    }


@router.post("", response=MessageOut)
def create_member(request, payload: MemberIn):
    membership = services.add_member(request.account, **_member_params(payload), password=payload.password)
    return message(f"Dodano osobę „{membership.user.name}”.")


@router.patch("/{int:member_id}", response=MessageOut)
def update_member(request, member_id: int, payload: MemberIn):
    membership = get_object_or_404(Membership.objects.select_related("user"), account=request.account, pk=member_id)
    services.update_member(membership, **_member_params(payload), password=payload.password or None)
    return message(f"Zapisano osobę „{membership.user.name}”.")


@router.delete("/{int:member_id}", response=MessageOut)
def delete_member(request, member_id: int):
    membership = get_object_or_404(Membership.objects.select_related("user"), account=request.account, pk=member_id)
    services.remove_member(membership)
    return message(f"Usunięto osobę „{membership.user.name}”.")
