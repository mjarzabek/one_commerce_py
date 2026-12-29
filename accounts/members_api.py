"""Ustawienia › Użytkownicy: osoby z dostępem do konta, ich zakładki i statusy zamówień.
Zarządza tylko właściciel; właściciela nie da się usunąć."""

from django.shortcuts import get_object_or_404
from ninja import Router, Status

from core.errors import FormError
from orders import selectors as orders
from panel.auth import panel

from . import services
from .models import Membership
from .schemas import MemberCreateIn, MemberOut, MembersOut, MemberUpdateIn

router = Router(auth=panel(owner=True), tags=["accounts: użytkownicy"])


def _get_member(request, member_id):
    return get_object_or_404(Membership.objects.select_related("user"), account=request.account, pk=member_id)


def _member_changes(payload: MemberUpdateIn):
    """Przesłane pola pod nazwami z serwisu; `all_*` = true zamienia się na None (bez ograniczeń)."""
    changes = payload.dict(exclude_unset=True)
    for all_key, list_key in (("all_sections", "allowed_sections"), ("all_statuses", "allowed_status_ids")):
        unrestricted = changes.pop(all_key, None)
        if unrestricted:
            changes[list_key] = None
        elif unrestricted is False and list_key not in changes:
            raise FormError({list_key: ["Podaj listę dozwolonych"]})
    return changes


def _member_out(request, membership):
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


@router.get("", response=MembersOut)
def list_members(request):
    return {
        "members": [_member_out(request, m) for m in services.members(request.account)],
        "status_tree": orders.full_status_tree(request.account),
    }


@router.post("", response=MemberOut)
def create_member(request, payload: MemberCreateIn):
    membership = services.add_member(
        request.account,
        name=payload.name,
        email_address=payload.email_address,
        password=payload.password,
        allowed_sections=None if payload.all_sections else payload.allowed_sections,
        allowed_status_ids=None if payload.all_statuses else payload.allowed_status_ids,
    )
    return _member_out(request, membership)


@router.patch("/{int:member_id}", response=MemberOut)
def update_member(request, member_id: int, payload: MemberUpdateIn):
    membership = _get_member(request, member_id)
    services.update_member(membership, **_member_changes(payload))
    return _member_out(request, membership)


@router.delete("/{int:member_id}", response={204: None})
def delete_member(request, member_id: int):
    services.remove_member(_get_member(request, member_id))
    return Status(204, None)
