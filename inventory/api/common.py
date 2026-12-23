"""Wspólne dla endpointów produktów: dostęp, wyszukiwanie rekordów konta (404, gdy nie ma) i zapis karty."""

from django.shortcuts import get_object_or_404

from panel.auth import panel

from .. import products, services
from ..models import Product, ProductImage, Reservation

products_auth = panel(orders_panel=True, section="inventory")


def get_product(request, product_id):
    return get_object_or_404(
        Product.objects.select_related("catalog", "parent").prefetch_related(
            "prices", "variants__prices", "images", "parent__variants"
        ),
        account=request.account,
        pk=product_id,
    )


def get_main_product(request, product_id):
    return get_object_or_404(
        Product.objects.main().select_related("catalog").prefetch_related("prices", "variants__prices"),
        account=request.account,
        pk=product_id,
    )


def get_variant(request, variant_id):
    return get_object_or_404(
        Product.objects.filter(parent__isnull=False)
        .select_related("catalog", "parent__catalog")
        .prefetch_related("prices", "images", "parent__images", "parent__variants"),
        account=request.account,
        pk=variant_id,
    )


def get_image(request, image_id):
    image = get_object_or_404(ProductImage.objects.select_related("product"), account=request.account, pk=image_id)
    return image


def get_active_reservation(request, reservation_id):
    return get_object_or_404(Reservation, account=request.account, pk=reservation_id, status=Reservation.Status.ACTIVE)


def get_catalog(request, catalog_id):
    """Wybrany katalog albo pierwszy katalog konta."""
    scope = services.catalogs(request.account)
    if catalog_id not in (None, ""):
        return get_object_or_404(scope, pk=catalog_id)
    return scope[0]


def save_card(request, product, card, stock_inputs):
    group_ids = list(services.price_groups(request.account, product.catalog).values_list("id", flat=True))
    stock_inputs = {k: v for k, v in (stock_inputs or {}).items()}
    products.save_product(
        request.account, product, card, stock_inputs=stock_inputs, price_group_ids=group_ids, user=request.user
    )
