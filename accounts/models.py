"""Użytkownicy, konta (tenanci), przynależność do kont i tokeny API.

Odpowiedniki z Railsów: app/models/{user,account,membership,api_token}.rb.
"""

import hashlib
import secrets

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.utils import timezone

from core.models import TimestampedModel


class UserManager(BaseUserManager):
    """Manager wymagany przez Django, gdy model użytkownika nie ma pola `username`."""

    use_in_migrations = True

    def create_user(self, email_address, password=None, **extra_fields):
        if not email_address:
            raise ValueError("E-mail jest wymagany")
        user = self.model(email_address=self.normalize_email_address(email_address), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email_address, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        return self.create_user(email_address, password, **extra_fields)

    @staticmethod
    def normalize_email_address(email):
        # `normalizes :email_address, with: ->(e) { e.strip.downcase }`
        return (email or "").strip().lower()


class User(AbstractUser):
    """Użytkownik logujący się e-mailem (Rails: has_secure_password + email_address).

    Hasło haszuje Django (PBKDF2/argon2), więc kolumna to `password`, a nie `password_digest`.
    Pola is_staff / is_superuser służą tylko do panelu /admin/.
    """

    username = None
    first_name = None
    last_name = None
    email = None

    name = models.CharField("imię i nazwisko", max_length=255)
    email_address = models.EmailField("e-mail", unique=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email_address"
    EMAIL_FIELD = "email_address"
    REQUIRED_FIELDS = ["name"]

    objects = UserManager()  # pyright: ignore[reportAssignmentType]

    class Meta:
        db_table = "users"
        verbose_name = "użytkownik"
        verbose_name_plural = "użytkownicy"

    def __str__(self):
        return self.email_address

    def clean(self):
        super().clean()
        self.email_address = UserManager.normalize_email_address(self.email_address)

    @property
    def initials(self):
        return "".join(part[0] for part in self.name.split()[:2]).upper()


class Account(TimestampedModel):
    """Konto firmy (tenant). Każdy rekord biznesowy w systemie ma `account_id`."""

    name = models.CharField("nazwa", max_length=255)
    users = models.ManyToManyField(User, through="Membership", related_name="accounts")

    class Meta:
        db_table = "accounts"
        verbose_name = "konto"
        verbose_name_plural = "konta"

    def __str__(self):
        return self.name


class Membership(TimestampedModel):
    """Przynależność użytkownika do konta wraz z rolą i uprawnieniami.

    Owner ma pełny dostęp i zarządza osobami. Member widzi zakładki z `allowed_sections` i zamówienia
    w statusach z `allowed_status_ids`. NULL = bez ograniczeń.
    """

    SECTIONS = {
        "orders": "Zamówienia",
        "orders_settings": "Ustawienia zamówień",
        "inventory": "Produkty",
        "inventory_settings": "Ustawienia produktów",
        "live": "Live",
        "multichannel": "MultiChannel",
        "chat": "Chat",
    }

    class Role(models.TextChoices):
        OWNER = "owner", "Właściciel"
        MEMBER = "member", "Osoba"

    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=20, choices=Role, default=Role.MEMBER)
    allowed_sections = ArrayField(models.CharField(max_length=50), null=True, blank=True)
    # Statusy zamówień konta (orders.Status) - sprawdzane w accounts.services przy zapisie osoby.
    allowed_status_ids = ArrayField(models.BigIntegerField(), null=True, blank=True)

    class Meta:
        db_table = "memberships"
        constraints = [
            models.UniqueConstraint(fields=["account", "user"], name="index_memberships_on_account_id_and_user_id"),
        ]

    def __str__(self):
        return f"{self.user} @ {self.account} ({self.role})"

    @property
    def is_owner(self):
        return self.role == self.Role.OWNER

    def save(self, *args, **kwargs):
        # Rails: `normalizes` + `before_validation { ... = nil if owner? }`
        if self.is_owner:
            self.allowed_sections = None
            self.allowed_status_ids = None
        else:
            if self.allowed_sections is not None:
                keys = dict.fromkeys(str(k) for k in self.allowed_sections if k)
                self.allowed_sections = [k for k in keys if k in self.SECTIONS]
            if self.allowed_status_ids is not None:
                ids = dict.fromkeys(int(i) for i in self.allowed_status_ids)
                self.allowed_status_ids = [i for i in ids if i > 0]
        super().save(*args, **kwargs)

    def has_section(self, key):
        return self.is_owner or self.allowed_sections is None or str(key) in self.allowed_sections

    @property
    def sections(self):
        return [key for key in self.SECTIONS if self.has_section(key)]

    @property
    def all_statuses(self):
        return self.is_owner or self.allowed_status_ids is None

    def has_status(self, status_id):
        allowed = self.allowed_status_ids
        return self.is_owner or allowed is None or int(status_id) in allowed


_BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


class ApiTokenQuerySet(models.QuerySet):
    def active(self):
        return self.filter(revoked_at__isnull=True)


class ApiToken(TimestampedModel):
    """Token publicznego REST API. W bazie trzymamy tylko skrót SHA256;
    pełna wartość jest pokazywana klientowi jeden raz, przy utworzeniu."""

    PREFIX = "one_"

    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name="api_tokens")
    name = models.CharField(max_length=255)
    token_digest = models.CharField(max_length=64, unique=True)
    token_hint = models.CharField(max_length=10, blank=True, default="")
    scopes = ArrayField(models.CharField(max_length=50), default=list, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    objects = ApiTokenQuerySet.as_manager()

    class Meta:
        db_table = "api_tokens"

    def __str__(self):
        return f"{self.name} (…{self.token_hint})"

    @staticmethod
    def digest(raw):
        return hashlib.sha256(raw.encode()).hexdigest()

    @classmethod
    def issue(cls, *, account, name, scopes=()):
        """Zwraca (token, surowa_wartość). Surowej wartości nie da się później odczytać."""
        raw = cls.PREFIX + "".join(secrets.choice(_BASE58) for _ in range(40))
        token = cls.objects.create(
            account=account, name=name, scopes=list(scopes), token_digest=cls.digest(raw), token_hint=raw[-4:]
        )
        return token, raw

    @classmethod
    def find_by_raw(cls, raw):
        if not raw:
            return None
        return cls.objects.active().select_related("account").filter(token_digest=cls.digest(raw)).first()

    def allows(self, scope):
        return "*" in self.scopes or str(scope) in self.scopes

    def revoke(self):
        self.revoked_at = timezone.now()
        self.save(update_fields=["revoked_at", "updated_at"])
