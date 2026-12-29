"""Warianty produktu."""

from ninja import Router, Status

from .. import services
from ..schemas.products import CardIn, VariantCardOut, VariantFormOut
from ..selectors.product_card import variant_card, variant_form
from .common import get_main_product, get_variant, products_auth, save_card

router = Router(auth=products_auth, tags=["inventory: warianty"])


@router.get("/products/{product_id}/variants/new", response=VariantFormOut)
def new_variant(request, product_id: int):
    """Ceny nowego wariantu podpowiadamy z ostatniego wariantu (pierwszy wariant - z cen produktu).
    Wszystkie pola z dziedziczeniem zaczynają puste - wariant bierze je z produktu głównego."""
    parent = get_main_product(request, product_id)
    variants = list(parent.variants.all())
    return variant_form(request.account, services.new_variant(parent), prices_from=variants[-1] if variants else parent)


@router.post("/products/{product_id}/variants", response=VariantCardOut)
def create_variant(request, product_id: int, payload: CardIn):
    variant = services.new_variant(get_main_product(request, product_id))
    save_card(request, variant, payload)
    return variant_card(get_variant(request, variant.id))


@router.get("/variants/{variant_id}", response=VariantCardOut)
def show_variant(request, variant_id: int):
    return variant_card(get_variant(request, variant_id))


@router.patch("/variants/{variant_id}", response=VariantCardOut)
def update_variant(request, variant_id: int, payload: CardIn):
    save_card(request, get_variant(request, variant_id), payload)
    return variant_card(get_variant(request, variant_id))


@router.delete("/variants/{variant_id}", response={204: None})
def delete_variant(request, variant_id: int):
    services.delete_variant(get_variant(request, variant_id))
    return Status(204, None)
