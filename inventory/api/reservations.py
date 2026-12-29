"""Ręczne zwalnianie i realizacja rezerwacji z karty produktu."""

from ninja import Router

from .. import stock
from ..schemas.products import ReservationStatusOut
from .common import get_active_reservation, products_auth

router = Router(auth=products_auth, tags=["inventory: rezerwacje"])


@router.post("/reservations/{reservation_id}/release", response=ReservationStatusOut)
def release_reservation(request, reservation_id: int):
    reservation = get_active_reservation(request, reservation_id)
    stock.release_reservation(request.account, reservation_id)
    reservation.refresh_from_db()
    return reservation


@router.post("/reservations/{reservation_id}/fulfill", response=ReservationStatusOut)
def fulfill_reservation(request, reservation_id: int):
    reservation = get_active_reservation(request, reservation_id)
    stock.fulfill_reservation(request.account, reservation_id, user=request.user)
    reservation.refresh_from_db()
    return reservation
