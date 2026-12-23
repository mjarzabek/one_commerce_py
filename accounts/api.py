"""Logowanie do panelu (Rails: SessionsController + inertia_share z InertiaController).

Przepływ we frontendzie:
  1. GET  /api/auth/csrf   - ustawia ciasteczko `csrftoken` (wysyłamy je potem w nagłówku X-CSRFToken)
  2. POST /api/auth/login  - loguje i zwraca dane jak /me
  3. GET  /api/auth/me     - dane zalogowanego użytkownika, konta, modułów i uprawnień (401 gdy niezalogowany)
  4. POST /api/auth/logout
"""

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from django.views.decorators.csrf import ensure_csrf_cookie
from ninja import Router, Status
from ninja.decorators import decorate_view
from ninja.errors import HttpError
from ninja.throttling import AnonRateThrottle
from ninja.utils import check_csrf

from core.errors import FormError
from licensing import services as licensing
from panel.auth import load_tenant

from .models import UserManager
from .schemas import CsrfOut, LoginIn, MeOut

router = Router(tags=["auth"])


def me_payload(request):
    user, account, membership = request.user, request.account, request.membership
    return {
        "app": {"name": settings.APP_NAME},
        "auth": {"user": user},
        "account": account,
        "modules": licensing.summary(account),
        "permissions": {
            "owner": bool(membership and membership.is_owner),
            "sections": membership.sections if membership else [],
        },
    }


@router.get("/csrf", auth=None, response=CsrfOut)
@decorate_view(ensure_csrf_cookie)
def csrf(request):
    return {"csrfToken": get_token(request)}


@router.post("/login", auth=None, response=MeOut, throttle=[AnonRateThrottle("10/3m")])
def login_view(request, payload: LoginIn):
    # Endpointy bez `auth` nie sprawdzają CSRF automatycznie, więc robimy to ręcznie.
    if check_csrf(request) is not None:
        raise HttpError(403, "Nieprawidłowy token CSRF.")

    user = authenticate(
        request,
        email_address=UserManager.normalize_email_address(payload.email_address),
        password=payload.password,
    )
    if user is None:
        raise FormError({"email_address": ["Nieprawidłowy e-mail lub hasło."]})

    login(request, user)
    load_tenant(request)
    return me_payload(request)


@router.post("/logout", response={204: None})
def logout_view(request):
    logout(request)
    return Status(204, None)


@router.get("/me", response=MeOut)
def me(request):
    return me_payload(request)
