from .items import router as items_router
from .orders import router as orders_router
from .settings import router as settings_router

__all__ = ["items_router", "orders_router", "settings_router"]
