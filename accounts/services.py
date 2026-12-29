"""Operacje domeny accounts (Rails: app/models/accounts.rb)."""

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from core.errors import ActionError, FormError
from orders.models import Status

from .models import Account, ApiToken, Membership, User, UserManager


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


# --- Osoby konta (Ustawienia › Użytkownicy) -----------------------------------------------------
# Zarządza tylko właściciel. `allowed_*` = None - bez ograniczeń.


def members(account):
    """Osoby konta: właściciel na początku, dalej alfabetycznie."""
    memberships = account.memberships.select_related("user")
    return sorted(memberships, key=lambda m: (0 if m.is_owner else 1, m.user.name.lower()))


def _member_errors(account, user, membership, *, password, password_required):
    errors = {}
    if not (user.name or "").strip():
        errors["name"] = ["Podaj imię i nazwisko"]
    try:
        validate_email(user.email_address)
    except ValidationError:
        errors["email_address"] = ["Nieprawidłowy adres e-mail"]
    else:
        if User.objects.filter(email_address=user.email_address).exclude(pk=user.pk).exists():
            errors["email_address"] = ["Użytkownik z tym e-mailem już istnieje"]
    if password_required or password:
        try:
            validate_password(password or "", user)
        except ValidationError as error:
            errors["password"] = error.messages
    if membership.allowed_status_ids is not None:
        ids = {int(i) for i in membership.allowed_status_ids}
        if len(Status.objects.filter(account=account, pk__in=ids)) != len(ids):
            errors["allowed_status_ids"] = ["Zawierają nieznany status"]
    return errors


def _without_deleted_statuses(membership, status_ids):
    """Pomija statusy, które osoba miała, a które od tego czasu usunięto - formularz odsyła je z powrotem,
    choć nie da się ich już odznaczyć. Inne nieznane id zostają i kończą się błędem."""
    if status_ids is None:
        return None
    existing = set(Status.objects.filter(account=membership.account).values_list("id", flat=True))
    deleted = set(membership.allowed_status_ids or []) - existing
    return [i for i in status_ids if i not in deleted]


def add_member(account, *, name, email_address, password, allowed_sections=None, allowed_status_ids=None):
    """Dodaje osobę (rola member) z hasłem startowym. Błędy: FormError."""
    user = User(name=(name or "").strip(), email_address=UserManager.normalize_email_address(email_address))
    membership = Membership(
        account=account,
        role=Membership.Role.MEMBER,
        allowed_sections=allowed_sections,
        allowed_status_ids=allowed_status_ids,
    )
    errors = _member_errors(account, user, membership, password=password, password_required=True)
    if errors:
        raise FormError(errors)
    with transaction.atomic():
        user.set_password(password)
        user.save()
        membership.user = user
        membership.save()
    return membership


def update_member(membership, *, password=None, **changes):
    """Dane i uprawnienia osoby. Zmienia tylko podane pola: `name`, `email_address`, `allowed_sections`,
    `allowed_status_ids` (`allowed_*` = None - bez ograniczeń).
    Puste hasło - bez zmiany; nowe hasło wylogowuje osobę ze wszystkich sesji (Django unieważnia
    sesje po zmianie hasła). Uprawnień właściciela nie da się ograniczyć (model je czyści)."""
    user = membership.user
    if "name" in changes:
        user.name = changes["name"].strip()
    if "email_address" in changes:
        user.email_address = UserManager.normalize_email_address(changes["email_address"])
    if "allowed_sections" in changes:
        membership.allowed_sections = changes["allowed_sections"]
    # Także bez zmiany uprawnień - zapisana lista może zawierać usunięte już statusy.
    status_ids = changes.get("allowed_status_ids", membership.allowed_status_ids)
    membership.allowed_status_ids = _without_deleted_statuses(membership, status_ids)
    errors = _member_errors(membership.account, user, membership, password=password, password_required=False)
    if errors:
        raise FormError(errors)
    with transaction.atomic():
        if password:
            user.set_password(password)
        user.save()
        membership.save()
    return membership


@transaction.atomic
def remove_member(membership):
    """Usuwa osobę z konta (nie właściciela). Użytkownik bez innych kont znika razem z sesjami."""
    if membership.is_owner:
        raise ActionError("Nie można usunąć właściciela konta.")
    user = membership.user
    membership.delete()
    if not user.memberships.exists():
        user.delete()
