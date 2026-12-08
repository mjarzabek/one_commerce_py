from django.conf import settings
from django.conf.urls.static import static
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

# W trybie deweloperskim Django sam serwuje wgrane pliki (na produkcji robi to serwer www / storage).
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
