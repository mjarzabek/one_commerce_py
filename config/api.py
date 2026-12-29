"""Główne API panelu (dla frontendu React). Dokumentacja: /api/docs

Każda domena ma własny Router podpinany tutaj.
Domyślnie wszystkie endpointy wymagają zalogowania (sesja + CSRF); publiczne oznaczamy `auth=None`.
"""

from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from ninja import NinjaAPI

from accounts.api import router as auth_router
from accounts.members_api import router as members_router
from core.errors import register_error_handlers
from inventory import api as inventory_api
from orders import api as orders_api
from panel.auth import panel_auth

api = NinjaAPI(
    title="One Commerce - panel",
    version="1",
    auth=panel_auth,
    urls_namespace="api",
    # Na produkcji dokumentację i schemat widzą tylko osoby z dostępem do panelu admina.
    docs_decorator=None if settings.DEBUG else staff_member_required,
)
register_error_handlers(api)

api.add_router("/auth", auth_router)
api.add_router("/inventory/settings", inventory_api.settings_router)
api.add_router("/inventory", inventory_api.products_router)
api.add_router("/inventory", inventory_api.variants_router)
api.add_router("/inventory", inventory_api.images_router)
api.add_router("/inventory", inventory_api.reservations_router)
api.add_router("/orders/settings", orders_api.settings_router)
api.add_router("/orders", orders_api.orders_router)
api.add_router("/orders", orders_api.items_router)
api.add_router("/settings/users", members_router)
