"""Warianty produktu."""

from django.db import transaction
from ninja import Router

from core.schemas import MessageOut, message

from .. import products
from ..schemas.products import CreatedOut, VariantCardOut, VariantFormOut, VariantIn
from ..selectors.product_card import variant_card, variant_form
from .common import get_main_product, get_variant, products_auth, save_card

router = Router(auth=products_auth, tags=["inventory: warianty"])


@router.get("/products/{product_id}/variants/new", response=VariantFormOut)
def new_variant(request, product_id: int):
    """Ceny nowego wariantu podpowiadamy z ostatniego wariantu (pierwszy wariant - z cen produktu).
    Wszystkie pola z dziedziczeniem zaczynają puste - wariant bierze je z produktu głównego."""
    parent = get_main_product(request, product_id)
    variants = list(parent.variants.all())
    return variant_form(request.account, products.new_variant(parent), prices_from=variants[-1] if variants else parent)


@router.post("/products/{product_id}/variants", response=CreatedOut)
def create_variant(request, product_id: int, payload: VariantIn):
    parent = get_main_product(request, product_id)
    variant = products.new_variant(parent)
    card = payload.variant.model_dump(exclude_unset=True)
    card.pop("catalog_id", None)
    save_card(request, variant, card, None)
    return {"message": "Dodano wariant. Uzupełnij jego stan.", "id": variant.id}


@router.get("/variants/{variant_id}", response=VariantCardOut)
def show_variant(request, variant_id: int):
    return variant_card(get_variant(request, variant_id))


@router.patch("/variants/{variant_id}", response=MessageOut)
def update_variant(request, variant_id: int, payload: VariantIn):
    variant = get_variant(request, variant_id)
    card = payload.variant.model_dump(exclude_unset=True)
    card.pop("catalog_id", None)
    save_card(request, variant, card, payload.stock)
    return message("Zapisano wariant.")


@router.delete("/variants/{variant_id}", response=MessageOut)
def delete_variant(request, variant_id: int):
    variant = get_variant(request, variant_id)
    with transaction.atomic():
        for image in variant.images.all():
            products.delete_image(image)
        variant.delete()
    return message(f"Usunięto wariant „{variant.name}”.")
