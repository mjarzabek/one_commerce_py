"""Stany magazynowe (Rails: druga połowa app/models/inventory.rb). Jedyne miejsce, które zmienia stany.

Stan produktu jest osobny w każdym magazynie jego katalogu; stan łączny = suma tych magazynów.
Cykl życia sztuki w zamówieniu:
  z rezerwacją:   reserve(…, holder=order) → commit(order) przy wysyłce / release(order) przy anulowaniu
  bez rezerwacji: deduct(…, holder=order) przy wysyłce
  zwrot:          restock(order) - odwraca sprzedaż w tych samych magazynach

Posiadacz (holder) to dowolny obiekt z `pk`; jeśli ma metodę `inventory_label()` (np. „Zamówienie 2026/000004”),
trafia ona do rezerwacji i historii ruchów.
"""

from django.db import transaction
from django.db.models import Exists, F, OuterRef, Sum

from .models import CatalogWarehouse, Movement, Product, Reservation, StockItem, Warehouse


class InsufficientStock(Exception):
    def __init__(self, product_id, requested, available):
        self.product_id, self.requested, self.available = product_id, requested, available
        super().__init__(
            f"Brak wystarczającego stanu produktu {product_id}: potrzeba {requested}, dostępne {available}."
        )


class NotSellable(ValueError):
    pass


class StrictControl(Exception):
    """Ręczna zmiana stanu w magazynie ze ścisłą kontrolą - tam stan zmieniają tylko dokumenty magazynowe."""


# --- Odczyt -------------------------------------------------------------------------------------


def available(account, product_ids, warehouse_id=None):
    """Dostępne sztuki (on_hand - reserved): {product_id: liczba} - stan łączny (suma magazynów katalogu)
    albo stan jednego magazynu. Dla produktu głównego wariantowego - suma wariantów."""
    ids = [int(i) for i in product_ids]
    children = {}
    for parent_id, child_id in Product.objects.filter(account=account, parent_id__in=ids).values_list(
        "parent_id", "id"
    ):
        children.setdefault(parent_id, []).append(child_id)

    items = StockItem.objects.filter(account=account, product_id__in=ids + [c for cs in children.values() for c in cs])
    if warehouse_id:
        items = items.filter(warehouse_id=warehouse_id)
    else:
        # Tylko magazyny, z których korzysta katalog produktu.
        items = items.filter(
            Exists(
                CatalogWarehouse.objects.filter(
                    catalog_id=OuterRef("product__catalog_id"), warehouse_id=OuterRef("warehouse_id")
                )
            )
        )
    totals = dict(
        items.values("product_id").annotate(n=Sum(F("on_hand") - F("reserved"))).values_list("product_id", "n")
    )
    return {i: sum(totals.get(c, 0) for c in children[i]) if i in children else totals.get(i, 0) for i in ids}


def stock_levels(account, product_ids):
    """Stany w poszczególnych magazynach: {product_id: {warehouse_id: StockItem}}."""
    result = {}
    for item in StockItem.objects.filter(account=account, product_id__in=product_ids):
        result.setdefault(item.product_id, {})[item.warehouse_id] = item
    return result


def reservations_enabled(account, source):
    from .models import SourceSetting

    setting = SourceSetting.objects.filter(account=account, source=source).first()
    return setting is None or setting.enabled


# --- Zmiany ręczne ------------------------------------------------------------------------------


@transaction.atomic
def receive(
    account, product_id, quantity, *, warehouse_id=None, reason=Movement.Reason.RECEIPT, reference=None, user=None
):
    """Przyjęcie towaru do magazynu bez dokumentu (domyślnie: pierwszy magazyn katalogu produktu)."""
    if quantity <= 0:
        raise ValueError("Ilość musi być dodatnia")
    product = _sellable_product(account, product_id)
    item = _locked_items(product, [warehouse_id or _warehouse_ids_for(product)[0]])[0]
    _ensure_manual_changes(item)
    return _change_on_hand(item, quantity, reason=reason, reference=reference, user=user)


@transaction.atomic
def set_on_hand(account, product_id, on_hand, *, warehouse_id=None, reference=None, user=None):
    """Ręczna zmiana stanu (pole „Na stanie”): ustawia stan fizyczny, historia zapisuje z ilu na ile."""
    product = _sellable_product(account, product_id)
    item = _locked_items(product, [warehouse_id or _warehouse_ids_for(product)[0]])[0]
    delta = on_hand - item.on_hand
    if delta:
        _ensure_manual_changes(item)
        if on_hand < item.reserved:
            raise ValueError(f"Stan nie może być mniejszy niż liczba zarezerwowanych sztuk ({item.reserved})")
        _change_on_hand(item, delta, reason=Movement.Reason.ADJUSTMENT, reference=reference, user=user)
    return item


@transaction.atomic
def set_available(account, product_id, available_count, *, warehouse_id, user=None):
    """Ustawia dostępne sztuki (edycja z listy): stan fizyczny = dostępne + zarezerwowane."""
    item = _locked_items(_sellable_product(account, product_id), [warehouse_id])[0]
    return set_on_hand(account, product_id, available_count + item.reserved, warehouse_id=warehouse_id, user=user)


# --- Rezerwacje i wydania -----------------------------------------------------------------------


@transaction.atomic
def reserve(account, product_id, quantity, *, holder, warehouse_id, expires_at=None):
    """Rezerwuje sztuki w magazynie. Rzuca InsufficientStock, gdy brakuje towaru."""
    if quantity <= 0:
        raise ValueError("Ilość musi być dodatnia")
    item = _available_item(_sellable_product(account, product_id), warehouse_id, quantity)
    item.reserved += quantity
    item.save(update_fields=["reserved", "updated_at"])
    return Reservation.objects.create(
        account=account,
        warehouse_id=warehouse_id,
        product_id=item.product_id,
        quantity=quantity,
        expires_at=expires_at,
        **_holder_fields(holder),
    )


@transaction.atomic
def deduct(account, product_id, quantity, *, holder, warehouse_id, user=None):
    """Wydanie z magazynu bez wcześniejszej rezerwacji (przy wysyłce)."""
    if quantity <= 0:
        raise ValueError("Ilość musi być dodatnia")
    item = _available_item(_sellable_product(account, product_id), warehouse_id, quantity)
    return _change_on_hand(item, -quantity, reason=Movement.Reason.SALE, reference=None, holder=holder, user=user)


def release(holder):
    """Zwalnia aktywne rezerwacje posiadacza (anulowanie, porzucony koszyk)."""
    _settle(holder, Reservation.Status.RELEASED)


def commit(holder, user=None):
    """Zamienia aktywne rezerwacje posiadacza na wydanie z magazynu (wysyłka)."""
    _settle(holder, Reservation.Status.FULFILLED, user=user)


@transaction.atomic
def restock(holder, user=None):
    """Przyjmuje z powrotem towar sprzedany posiadaczowi, do tych samych magazynów (zwrot)."""
    net = (
        _held_by(Movement.objects, holder)
        .filter(reason__in=[Movement.Reason.SALE, Movement.Reason.RETURN])
        .values("warehouse_id", "product_id")
        .annotate(q=Sum("quantity"))
    )
    for row in net:
        if row["q"] < 0:
            item = StockItem.objects.select_for_update().get(
                warehouse_id=row["warehouse_id"], product_id=row["product_id"]
            )
            _change_on_hand(item, -row["q"], reason=Movement.Reason.RETURN, reference=None, holder=holder, user=user)


def sold_quantity(holder, product_id):
    """Ile sztuk produktu wyszło już z magazynu dla posiadacza (sprzedaż minus zwroty)."""
    total = (
        _held_by(Movement.objects, holder)
        .filter(product_id=product_id, reason__in=[Movement.Reason.SALE, Movement.Reason.RETURN])
        .aggregate(q=Sum("quantity"))["q"]
    )
    return -(total or 0)


@transaction.atomic
def release_reservation(account, reservation_id):
    """Ręczne zwolnienie jednej aktywnej rezerwacji (z karty produktu)."""
    reservation = Reservation.objects.select_for_update().get(
        account=account, pk=reservation_id, status=Reservation.Status.ACTIVE
    )
    _settle_reservation(reservation, Reservation.Status.RELEASED)


@transaction.atomic
def fulfill_reservation(account, reservation_id, user=None):
    """Ręczna realizacja jednej aktywnej rezerwacji - towar schodzi ze stanu teraz."""
    reservation = Reservation.objects.select_for_update().get(
        account=account, pk=reservation_id, status=Reservation.Status.ACTIVE
    )
    _settle_reservation(reservation, Reservation.Status.FULFILLED, user=user)


def stock_state(holder):
    """Stan towaru posiadacza: deducted / returned / reserved / cancelled / none (Rails: Inventory.stock_state)."""
    movements = _held_by(Movement.objects, holder).filter(reason__in=[Movement.Reason.SALE, Movement.Reason.RETURN])
    reservations = _held_by(Reservation.objects, holder)
    if -(movements.aggregate(q=Sum("quantity"))["q"] or 0) > 0:
        return "deducted"
    if movements.filter(reason=Movement.Reason.RETURN).exists():
        return "returned"
    if reservations.filter(status=Reservation.Status.ACTIVE).exists():
        return "reserved"
    if reservations.filter(status=Reservation.Status.RELEASED).exists():
        return "cancelled"
    return "none"


# --- Wewnętrzne ---------------------------------------------------------------------------------


def _holder_fields(holder):
    label = holder.inventory_label() if hasattr(holder, "inventory_label") else f"{type(holder).__name__} {holder.pk}"
    return {"holder_type": type(holder).__name__, "holder_id": holder.pk, "holder_label": label}


def _held_by(queryset, holder):
    return queryset.filter(holder_type=type(holder).__name__, holder_id=holder.pk)


def _sellable_product(account, product_id):
    product = Product.objects.prefetch_related("variants").get(account=account, pk=product_id)
    if not product.is_sellable:
        raise NotSellable(f"Produkt „{product.name}” ma warianty - wybierz wariant")
    return product


def _warehouse_ids_for(product):
    return list(
        Warehouse.objects.filter(catalogs__id=product.catalog_id)
        .order_by("position", "id")
        .values_list("id", flat=True)
    )


def _locked_items(product, warehouse_ids):
    """Wiersze stanu zablokowane do końca transakcji (SELECT … FOR UPDATE), tworzone przy pierwszym użyciu."""
    valid = set(_warehouse_ids_for(product))
    if not set(warehouse_ids) <= valid:
        raise Warehouse.DoesNotExist(
            f"Katalog „{product.catalog.name}” nie korzysta z magazynu wybranego dla zamówienia"
        )
    StockItem.objects.bulk_create(
        [StockItem(account_id=product.account_id, warehouse_id=w, product_id=product.pk) for w in warehouse_ids],
        ignore_conflicts=True,
    )
    items = {
        i.warehouse_id: i
        for i in StockItem.objects.select_for_update()
        .select_related("warehouse")
        .filter(product_id=product.pk, warehouse_id__in=warehouse_ids)
        .order_by("warehouse_id")
    }
    return [items[w] for w in warehouse_ids]


def _available_item(product, warehouse_id, quantity):
    item = _locked_items(product, [warehouse_id])[0]
    if item.available < quantity:
        raise InsufficientStock(product.pk, quantity, item.available)
    return item


def _ensure_manual_changes(item):
    if item.warehouse.strict_control:
        raise StrictControl(
            f"Magazyn „{item.warehouse.name}” ma ścisłą kontrolę - stan zmienisz tylko dokumentem magazynowym"
        )


def _change_on_hand(item, delta, *, reason, reference, user, holder=None):
    before = item.on_hand
    item.on_hand = before + delta
    item.save(update_fields=["on_hand", "updated_at"])
    Movement.objects.create(
        account_id=item.account_id,
        warehouse_id=item.warehouse_id,
        product_id=item.product_id,
        quantity=delta,
        on_hand_before=before,
        on_hand_after=item.on_hand,
        reason=reason,
        reference=reference,
        user=user,
        **(_holder_fields(holder) if holder is not None else {}),
    )
    return item


@transaction.atomic
def _settle(holder, status, user=None):
    for reservation in (
        _held_by(Reservation.objects, holder)
        .filter(status=Reservation.Status.ACTIVE)
        .select_for_update()
        .order_by("warehouse_id", "id")
    ):
        _settle_reservation(reservation, status, user=user)


def _settle_reservation(reservation, status, user=None):
    """Zamyka rezerwację: zwolnienie (reserved maleje) albo realizacja (reserved i on_hand maleją, ruch „sprzedaż”)."""
    item = StockItem.objects.select_for_update().get(
        warehouse_id=reservation.warehouse_id, product_id=reservation.product_id
    )
    item.reserved -= reservation.quantity
    if status == Reservation.Status.FULFILLED:
        before = item.on_hand
        item.on_hand -= reservation.quantity
        Movement.objects.create(
            account_id=item.account_id,
            warehouse_id=item.warehouse_id,
            product_id=item.product_id,
            quantity=-reservation.quantity,
            on_hand_before=before,
            on_hand_after=item.on_hand,
            reason=Movement.Reason.SALE,
            holder_type=reservation.holder_type,
            holder_id=reservation.holder_id,
            holder_label=reservation.holder_label,
            user=user,
        )
    item.save(update_fields=["on_hand", "reserved", "updated_at"])
    reservation.status = status
    reservation.save(update_fields=["status", "updated_at"])
