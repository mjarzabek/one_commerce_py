"""Klienci konta (Rails: app/models/customers/*.rb). Nie mają ekranów - powstają przy zamówieniach."""

from django.db import models

from core.models import TimestampedModel


class Customer(TimestampedModel):
    """Klient konta. Jedna osoba może mieć wiele tożsamości w kanałach (FB, IG, Allegro, e-mail)."""

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="customers")
    name = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    email = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    phone = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    default_address = models.JSONField(default=dict, blank=True)
    notes = models.TextField(null=True, blank=True)  # noqa: DJ001

    class Meta:
        db_table = "customers_customers"
        indexes = [models.Index(fields=["account", "email"], name="customers_account_email")]

    def __str__(self):
        return self.display_name

    @property
    def display_name(self):
        identity = self.identities.first() if self.pk else None
        return self.name or self.email or (identity.handle if identity else None) or f"Klient #{self.pk}"


class Identity(TimestampedModel):
    """Tożsamość klienta w kanale, np. profil FB z komentarza na transmisji albo login Allegro."""

    CHANNELS = ["facebook", "instagram", "allegro", "email", "shop"]

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="+")
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="identities")
    channel = models.CharField(max_length=50, choices=[(c, c) for c in CHANNELS])
    external_id = models.CharField(max_length=255)
    handle = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001

    class Meta:
        db_table = "customers_identities"
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["account", "channel", "external_id"], name="customers_identity_unique"),
        ]

    def __str__(self):
        return f"{self.channel}:{self.external_id}"
