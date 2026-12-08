from django.contrib import admin
from django.http import JsonResponse
from django.urls import path

from .api import api

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", api.urls),
    # Health check (Rails: get "up" => "rails/health#show").
    path("up", lambda request: JsonResponse({"status": "ok"})),
]
