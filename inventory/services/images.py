"""Zdjęcia produktów."""

from pathlib import Path

from django.db import transaction

from ..models import ProductImage

IMAGE_MAX_SIZE = 10 * 1024 * 1024
IMAGE_LIMIT = 16


def add_images(product, uploads):
    """Dodaje zdjęcia na koniec. Zwraca listę błędów („plik.jpg: …”) dla odrzuconych plików."""
    position = max((i.position for i in product.images.all()), default=0)
    errors = []
    for upload in uploads:
        if error := image_error(upload):
            errors.append(f"{upload.name}: {error}")
            continue
        position += 1
        upload.name = f"{Path(upload.name).stem}.{image_extension(upload)}"
        ProductImage.objects.create(account_id=product.account_id, product=product, position=position, file=upload)
    return errors


@transaction.atomic
def move_image(image, position):
    """Nowe miejsce zdjęcia (0 = zdjęcie główne)."""
    ordered = [i for i in image.product.images.all() if i.pk != image.pk]
    ordered.insert(max(0, min(position, len(ordered))), image)
    for index, item in enumerate(ordered):
        ProductImage.objects.filter(pk=item.pk).update(position=index)


@transaction.atomic
def delete_image(image):
    """Usuwa zdjęcie, a plik - dopiero po zatwierdzeniu transakcji."""
    storage, name = image.file.storage, image.file.name
    image.delete()
    if name:
        transaction.on_commit(lambda: storage.delete(name))


def image_error(upload):
    if image_extension(upload) is None:
        return "musi być zdjęciem (JPG, PNG, WEBP lub GIF)"
    if upload.size > IMAGE_MAX_SIZE:
        return "jest za duży - maksymalnie 10 MB"
    return None


def image_extension(upload):
    """Rozszerzenie według zawartości pliku; None, gdy to nie zdjęcie. Nazwie i typowi z przeglądarki nie ufamy:
    plik .html podany jako zdjęcie otworzyłby się jako strona w domenie panelu."""
    upload.seek(0)
    head = upload.read(12)
    upload.seek(0)
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None
