"""Zdjęcia produktów. Zapisują się od razu, bez paska zapisu formularza."""

from django.db import transaction
from django.shortcuts import get_object_or_404
from ninja import File, Router
from ninja.files import UploadedFile

from core.errors import ActionError
from core.schemas import MessageOut, message

from .. import products
from ..models import Product
from ..schemas.products import ImagePositionIn
from .common import get_image, products_auth

router = Router(auth=products_auth, tags=["inventory: zdjęcia"])


@router.post("/products/{product_id}/images", response=MessageOut)
def add_images(request, product_id: int, images: File[list[UploadedFile]]):
    """Dodawanie zdjęć (kilka naraz). Zapisują się od razu, bez paska zapisu formularza."""
    product = get_object_or_404(Product.objects.prefetch_related("images"), account=request.account, pk=product_id)
    if not images:
        raise ActionError("Wybierz zdjęcia do dodania.")
    if len(images) > products.IMAGE_LIMIT - len(product.images.all()):
        raise ActionError(f"Produkt może mieć najwyżej {products.IMAGE_LIMIT} zdjęć.")
    errors = products.add_images(product, images)
    added = len(images) - len(errors)
    if added == 0:
        raise ActionError(" ".join(errors))
    if errors:
        return message(f"Dodano {added} z {len(images)}. {' '.join(errors)}")
    return message("Dodano zdjęcia.")


@router.patch("/images/{image_id}", response=MessageOut)
def move_image(request, image_id: int, payload: ImagePositionIn):
    """Nowe miejsce zdjęcia (0 = zdjęcie główne)."""
    products.move_image(get_image(request, image_id), payload.position)
    return message("Zmieniono kolejność zdjęć.")


@router.delete("/images/{image_id}", response=MessageOut)
def delete_image(request, image_id: int):
    with transaction.atomic():
        products.delete_image(get_image(request, image_id))
    return message("Usunięto zdjęcie.")
