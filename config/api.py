"""Główne API panelu (dla frontendu React). Dokumentacja: /api/docs

Każda domena ma własny Router (odpowiednik pliku config/routes/*.rb w Railsach) podpinany tutaj.
Domyślnie wszystkie endpointy wymagają zalogowania (sesja + CSRF); publiczne oznaczamy `auth=None`.
"""

from ninja import NinjaAPI

from accounts.api import router as auth_router
from accounts.members_api import router as members_router
from core.errors import register_error_handlers
from inventory.api import products_router as inventory_router
from inventory.api import settings_router as inventory_settings_router
from orders.api import items_router as order_items_router
from orders.api import orders_router
from orders.api import settings_router as orders_settings_router
from panel.auth import panel_auth

api = NinjaAPI(title="One Commerce - panel", version="1", auth=panel_auth, urls_namespace="api")
register_error_handlers(api)

api.add_router("/auth", auth_router)
api.add_router("/inventory/settings", inventory_settings_router)
api.add_router("/inventory", inventory_router)
api.add_router("/orders/settings", orders_settings_router)
api.add_router("/orders", orders_router)
api.add_router("/orders", order_items_router)
api.add_router("/settings/users", members_router)
