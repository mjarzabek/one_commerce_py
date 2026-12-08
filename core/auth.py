"""Uwierzytelnianie panelu (Rails: concerns/accounts/authentication.rb + model Current).

Zamiast globalnego `Current.account` w Django dokładamy atrybuty do obiektu `request`:
  request.user        - zalogowany użytkownik (ustawia Django z sesji)
  request.account     - konto (tenant), w którym pracuje użytkownik
  request.membership  - jego rola i uprawnienia w tym koncie
"""

from ninja.security import SessionAuth

from accounts.models import Membership
from accounts.services import default_account_for


def load_tenant(request):
    """Odpowiednik `resume_session` - ustala konto i przynależność zalogowanego użytkownika."""
    request.account = default_account_for(request.user)
    request.membership = (
        Membership.objects.filter(account=request.account, user=request.user).first() if request.account else None
    )


class PanelAuth(SessionAuth):
    """Sesja Django (ciasteczko `sessionid`) + kontrola CSRF dla metod modyfikujących.

    Endpoint z `auth=panel_auth` jest dostępny tylko dla zalogowanych (Rails: `before_action :require_authentication`).
    """

    def authenticate(self, request, key):
        user = super().authenticate(request, key)
        if user is not None:
            load_tenant(request)
        return user


panel_auth = PanelAuth()
