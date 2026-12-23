from .images import router as images_router
from .products import router as products_router
from .reservations import router as reservations_router
from .settings import router as settings_router
from .variants import router as variants_router

__all__ = ["images_router", "products_router", "reservations_router", "settings_router", "variants_router"]
