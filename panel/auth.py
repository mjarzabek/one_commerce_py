"""Uwierzytelnianie i dostęp do panelu. Do obiektu `request` dokładamy:

  request.user        - zalogowany użytkownik (ustawia Django z sesji)
  request.account     - konto (tenant), w którym pracuje użytkownik
  request.membership  - jego rola i uprawnienia w tym koncie

Wymagania całego routera ustawiamy jednym parametrem:

    router = Router(auth=panel(orders_panel=True, section="inventory_settings"))
"""

from ninja.security import SessionAuth

from accounts.models import Membership
from accounts.services import default_account_for
from panel import permissions


def load_tenant(request):
    """Ustala konto i przynależność zalogowanego użytkownika."""
    request.account = default_account_for(request.user)
    request.membership = (
        Membership.objects.filter(account=request.account, user=request.user).first() if request.account else None
    )


class PanelAuth(SessionAuth):
    """Sesja Django (ciasteczko `sessionid`) + kontrola CSRF dla metod modyfikujących + wymagania dostępu.

    - bez zalogowania: 401
    - brak modułu / panelu zamówień: 402
    - brak zakładki w uprawnieniach osoby albo nie-właściciel: 403
    """

    def __init__(
        self,
        *,
        section: str | None = None,
        module: str | None = None,
        orders_panel: bool = False,
        owner: bool = False,
    ):
        super().__init__()
        self.section, self.module, self.orders_panel, self.owner = section, module, orders_panel, owner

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
        return user


def panel(**requirements):
    return PanelAuth(**requirements)


panel_auth = PanelAuth()
