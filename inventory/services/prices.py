"""Ceny produktów i ich historia."""

from django.db import transaction

from ..models import Price, PriceChange


@transaction.atomic
def set_price(product, price_group_id, amount_cents, *, user=None):
    """Ustawia cenę w grupie (None usuwa cenę). Każda zmiana trafia do historii cen."""
    price = Price.objects.filter(product=product, price_group_id=price_group_id).first()
    before = price.amount_cents if price else None
    if amount_cents == before:
        return
    if price is None:
        Price.objects.create(
            account_id=product.account_id, product=product, price_group_id=price_group_id, amount_cents=amount_cents
        )
    elif amount_cents is None:
        price.delete()
    else:
        price.amount_cents = amount_cents
        price.save(update_fields=["amount_cents", "updated_at"])
    PriceChange.objects.create(
        account_id=product.account_id,
        product=product,
        price_group_id=price_group_id,
        amount_cents_before=before,
        amount_cents_after=amount_cents,
        user=user,
    )
