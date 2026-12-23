"""Ręczne zwalnianie i realizacja rezerwacji z karty produktu."""

from ninja import Router

from core.schemas import MessageOut, message

from .. import stock
from .common import get_active_reservation, products_auth

router = Router(auth=products_auth, tags=["inventory: rezerwacje"])


@router.post("/reservations/{reservation_id}/release", response=MessageOut)
def release_reservation(request, reservation_id: int):
    get_active_reservation(request, reservation_id)
    stock.release_reservation(request.account, reservation_id)
    return message("Zwolniono rezerwację.")


@router.post("/reservations/{reservation_id}/fulfill", response=MessageOut)
def fulfill_reservation(request, reservation_id: int):
    get_active_reservation(request, reservation_id)
    stock.fulfill_reservation(request.account, reservation_id, user=request.user)
    return message("Zrealizowano rezerwację.")
