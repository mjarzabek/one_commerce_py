"""API sekcji „Produkty”: ustawienia (/inventory/settings) i produkty (/inventory)."""

from .products import router as products_router
from .settings import router as settings_router

__all__ = ["products_router", "settings_router"]
