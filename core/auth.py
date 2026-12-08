"""Uwierzytelnianie i dostęp do panelu (Rails: concerns/accounts/authentication.rb, authorization.rb,
licensing/requires_module.rb oraz model Current).

Zamiast globalnego `Current.account` w Django dokładamy atrybuty do obiektu `request`:
  request.user        - zalogowany użytkownik (ustawia Django z sesji)
  request.account     - konto (tenant), w którym pracuje użytkownik
  request.membership  - jego rola i uprawnienia w tym koncie

Wymagania całego routera ustawiamy jednym parametrem - jak `before_action` w bazowym kontrolerze Rails:

    router = Router(auth=panel(orders_panel=True, section="inventory_settings", setup=ensure_setup))
"""

from collections.abc import Callable

from ninja.security import SessionAuth

from accounts.models import Membership
from accounts.services import default_account_for
from core import permissions


def load_tenant(request):
    """Odpowiednik `resume_session` - ustala konto i przynależność zalogowanego użytkownika."""
    request.account = default_account_for(request.user)
    request.membership = (
        Membership.objects.filter(account=request.account, user=request.user).first() if request.account else None
    )


class PanelAuth(SessionAuth):
    """Sesja Django (ciasteczko `sessionid`) + kontrola CSRF dla metod modyfikujących + wymagania dostępu.

    - bez zalogowania: 401
    - brak modułu / panelu zamówień: 402 (Rails: `requires_module`, `requires_orders_panel`)
    - brak zakładki w uprawnieniach osoby albo nie-właściciel: 403 (Rails: `requires_section`)
    - `setup(account)` - przygotowanie konta przed akcją (Rails: `before_action { Inventory.ensure_setup! }`)
    """

    def __init__(
        self,
        *,
        section: str | None = None,
        module: str | None = None,
        orders_panel: bool = False,
        owner: bool = False,
        setup: Callable | None = None,
    ):
        super().__init__()
        self.section, self.module, self.orders_panel, self.owner, self.setup = (
            section,
            module,
            orders_panel,
            owner,
            setup,
        )

    def authenticate(self, request, key):
        user = super().authenticate(request, key)
        if user is None:
            return None
        load_tenant(request)

        if self.module:
            permissions.require_module(request, self.module)
        if self.orders_panel:
            permissions.require_orders_panel(request)
        if self.section:
            permissions.require_section(request, self.section)
        if self.owner:
            permissions.require_owner(request)
        if self.setup and request.account is not None:
            self.setup(request.account)
        return user


def panel(**requirements):
    return PanelAuth(**requirements)


panel_auth = PanelAuth()
