"""Zapis produktów i ustawień magazynu. Stany zmienia tylko stock.py, odczyt - selectors/.

Błędy dla użytkownika: FormError (422, błędy pól) i ActionError (409, akcja niedozwolona).
"""

from .cards import new_product, new_variant, save_product
from .catalogs import delete_catalog, save_catalog
from .categories import delete_category, save_category
from .defaults import create_defaults
from .images import IMAGE_LIMIT, add_images, delete_image, move_image
from .price_groups import create_price_group, delete_price_group, make_default, update_price_group
from .prices import set_price
from .products import create_product, delete_products, delete_variant, duplicate_product, update_status
from .sources import update_source_setting
from .warehouses import create_warehouse, delete_warehouse, rename_warehouse, set_strict_control

__all__ = [
    "IMAGE_LIMIT",
    "add_images",
    "create_defaults",
    "create_price_group",
    "create_product",
    "create_warehouse",
    "delete_catalog",
    "delete_category",
    "delete_image",
    "delete_price_group",
    "delete_products",
    "delete_variant",
    "delete_warehouse",
    "duplicate_product",
    "make_default",
    "move_image",
    "new_product",
    "new_variant",
    "rename_warehouse",
    "save_catalog",
    "save_category",
    "save_product",
    "set_price",
    "set_strict_control",
    "update_price_group",
    "update_source_setting",
    "update_status",
]
