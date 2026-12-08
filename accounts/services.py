"""Operacje domeny accounts (Rails: app/models/accounts.rb)."""

from django.db import transaction
from django.utils import timezone

from .models import Account, ApiToken, Membership, User


def default_account_for(user):
    """Konto, w kontekście którego działa użytkownik. MVP: pierwsze konto użytkownika."""
    if user is None or not user.is_authenticated:
        return None
    return user.accounts.order_by("created_at", "id").first()


def authenticate_api_token(raw):
    """Zwraca (konto, token) albo None."""
    token = ApiToken.find_by_raw(raw)
    if token is None:
        return None
    ApiToken.objects.filter(pk=token.pk).update(last_used_at=timezone.now())
    return token.account, token


@transaction.atomic
def create_with_owner(*, account_name, user_name, email_address, password):
    """Tworzy konto z właścicielem (rejestracja, seedy)."""
    account = Account.objects.create(name=account_name)
    user = User.objects.create_user(email_address, password, name=user_name)
    Membership.objects.create(account=account, user=user, role=Membership.Role.OWNER)
    return account


def issue_api_token(*, account, name, scopes=()):
    return ApiToken.issue(account=account, name=name, scopes=scopes)
