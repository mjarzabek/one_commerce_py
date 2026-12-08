"""Główne API panelu (dla frontendu React). Dokumentacja: /api/docs

Każda domena ma własny Router (odpowiednik pliku config/routes/*.rb w Railsach) podpinany tutaj.
Domyślnie wszystkie endpointy wymagają zalogowania (sesja + CSRF); publiczne oznaczamy `auth=None`.
"""

from ninja import NinjaAPI

from accounts.api import router as auth_router
from core.auth import panel_auth
from core.errors import register_error_handlers
from inventory.api import router as inventory_settings_router

api = NinjaAPI(title="One Commerce - panel", version="1", auth=panel_auth, urls_namespace="api")
register_error_handlers(api)

api.add_router("/auth", auth_router)
api.add_router("/inventory/settings", inventory_settings_router)
