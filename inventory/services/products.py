"""Operacje na całych produktach: tworzenie z kodu, usuwanie, zmiana statusu, kopia."""

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from core.money import DEFAULT_TAX_RATE

from ..models import Price, Product, ProductImage
from ..selectors import config
from .images import delete_image


@transaction.atomic
def create_product(account, attrs, *, variants=(), catalog=None):
    """Produkt prosty albo wariantowy (z `variants`). Ceny: `prices` {price_group_id: grosze}.

    create_product(account, {"name": "Kubek", "sku": "KUBEK", "prices": {group.id: 4900}})
    create_product(account, {"name": "Sukienka Lena", "sku": "LENA"},
                   variants=[{"name": "S", "sku": "LENA-S", "prices": {group.id: 19900}}])
    """
    catalog = catalog or config.default_catalog(account)

    def build(data, **extra):
        data = dict(data)
        prices = data.pop("prices", {})
        product = Product.objects.create(account=account, catalog=catalog, **extra, **data)
        Price.objects.bulk_create(
            Price(account=account, product=product, price_group_id=gid, amount_cents=cents)
            for gid, cents in prices.items()
            if cents is not None
        )
        return product

    product = build({"tax_rate": DEFAULT_TAX_RATE, **attrs})
    for position, variant in enumerate(variants):
        build(variant, parent=product, position=position)
    return product


@transaction.atomic
def delete_products(account, ids):
    """Usuwa produkty główne razem z wariantami - także z towarem i historią. Zwraca liczbę usuniętych produktów."""
    count = 0
    for product in Product.objects.main().filter(account=account, pk__in=ids).prefetch_related("variants"):
        family = [product.pk, *(v.pk for v in product.variants.all())]
        for image in ProductImage.objects.filter(product_id__in=family):
            delete_image(image)
        Product.objects.filter(parent_id=product.pk).delete()
        product.delete()
        count += 1
    return count


@transaction.atomic
def delete_variant(variant):
    for image in variant.images.all():
        delete_image(image)
    variant.delete()


def update_status(account, ids, status):
    return Product.objects.main().filter(account=account, pk__in=ids).update(status=status, updated_at=timezone.now())


@transaction.atomic
def duplicate_product(account, product_id):
    """Kopia produktu głównego jako szkic: dane, ceny, zdjęcia i warianty - bez stanu i historii.
    SKU dostaje końcówkę „-KOPIA”, EAN zostaje pusty."""
    source = (
        Product.objects.main()
        .prefetch_related("prices", "images", "variants__prices", "variants__images")
        .get(account=account, pk=product_id)
    )
    copy = _duplicate_record(source, name=f"{source.name} (kopia)", status=Product.Status.DRAFT)
    for variant in source.variants.all():
        _duplicate_record(variant, parent=copy)
    return copy


def _duplicate_record(source, **attrs):
    copy = Product.objects.get(pk=source.pk)
    copy.pk = copy.id = None
    copy._state.adding = True
    copy.sku = _duplicate_sku(source)
    copy.ean = None
    for key, value in attrs.items():
        setattr(copy, key, value)
    copy.save()
    Price.objects.bulk_create(
        Price(account_id=copy.account_id, product=copy, price_group_id=p.price_group_id, amount_cents=p.amount_cents)
        for p in source.prices.all()
    )
    for image in source.images.all():
        with image.file.open("rb") as handle:
            content = ContentFile(handle.read(), name=image.file.name.rsplit("/", 1)[-1])
        ProductImage.objects.create(account_id=copy.account_id, product=copy, position=image.position, file=content)
    return copy


def _duplicate_sku(source):
    if source.sku is None:
        return None
    taken = set(
        Product.objects.filter(catalog_id=source.catalog_id, sku__startswith=f"{source.sku}-KOPIA").values_list(
            "sku", flat=True
        )
    )
    n = 1
    while True:
        candidate = f"{source.sku}-KOPIA" + (f"-{n}" if n > 1 else "")
        if candidate not in taken:
            return candidate
        n += 1
