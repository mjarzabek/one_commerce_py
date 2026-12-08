from django.db import models
from django.utils import timezone

from core.models import TimestampedModel


class ModuleLicenseQuerySet(models.QuerySet):
    def usable(self):
        return self.filter(status__in=[ModuleLicense.Status.TRIALING, ModuleLicense.Status.ACTIVE])


class ModuleLicense(TimestampedModel):
    """Licencja jednego modułu dla konta. Pakiet ONE to po prostu trzy licencje."""

    class Module(models.TextChoices):
        LIVE = "live", "Live"
        MULTICHANNEL = "multichannel", "MultiChannel"
        CHAT = "chat", "Chat"

    class Status(models.TextChoices):
        TRIALING = "trialing", "Okres próbny"
        ACTIVE = "active", "Aktywna"
        EXPIRED = "expired", "Wygasła"
        CANCELLED = "cancelled", "Anulowana"

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="module_licenses")
    module_key = models.CharField(max_length=20, choices=Module)
    status = models.CharField(max_length=20, choices=Status, default=Status.TRIALING)
    plan = models.CharField(max_length=50, default="standard")
    limits = models.JSONField(default=dict, blank=True)
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    current_period_ends_at = models.DateTimeField(null=True, blank=True)

    objects = ModuleLicenseQuerySet.as_manager()

    class Meta:
        db_table = "module_licenses"
        constraints = [
            models.UniqueConstraint(
                fields=["account", "module_key"], name="index_module_licenses_on_account_id_and_module_key"
            ),
        ]

    def __str__(self):
        return f"{self.account} · {self.module_key} ({self.status})"

    @property
    def is_usable(self):
        if self.status == self.Status.ACTIVE:
            return True
        if self.status == self.Status.TRIALING:
            return self.trial_ends_at is None or self.trial_ends_at > timezone.now()
        return False
