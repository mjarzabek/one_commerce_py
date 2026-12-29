"""Zdjęcia produktów. Zapisują się od razu, bez paska zapisu formularza."""

from django.shortcuts import get_object_or_404
from ninja import File, Router, Status
from ninja.files import UploadedFile

from core.errors import ActionError

from .. import services
from ..models import Product
from ..schemas.products import ImageOut, ImagePositionIn, ImagesAddedOut
from ..selectors.product_card import product_images
from .common import get_image, products_auth

router = Router(auth=products_auth, tags=["inventory: zdjęcia"])


@router.post("/products/{product_id}/images", response=ImagesAddedOut)
def add_images(request, product_id: int, images: File[list[UploadedFile]]):
    """Dodaje kilka zdjęć naraz. Nieprawidłowe pliki są pomijane (`errors`); same nieprawidłowe to błąd."""
    product = get_object_or_404(Product.objects.prefetch_related("images"), account=request.account, pk=product_id)
    if not images:
        raise ActionError("Wybierz zdjęcia do dodania.")
    if len(images) > services.IMAGE_LIMIT - len(product.images.all()):
        raise ActionError(f"Produkt może mieć najwyżej {services.IMAGE_LIMIT} zdjęć.")
    errors = services.add_images(product, images)
    if len(errors) == len(images):
        raise ActionError(" ".join(errors))
    return {"images": _current_images(product.pk), "added": len(images) - len(errors), "errors": errors}


@router.patch("/images/{image_id}", response=list[ImageOut])
def move_image(request, image_id: int, payload: ImagePositionIn):
    """Nowe miejsce zdjęcia (0 = zdjęcie główne). Zwraca zdjęcia produktu w nowej kolejności."""
    image = get_image(request, image_id)
    services.move_image(image, payload.position)
    return _current_images(image.product_id)


@router.delete("/images/{image_id}", response={204: None})
def delete_image(request, image_id: int):
    services.delete_image(get_image(request, image_id))
    return Status(204, None)


def _current_images(product_id):
    return product_images(Product.objects.get(pk=product_id))
