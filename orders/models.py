"""Zamówienia (Rails: app/models/orders/*.rb). Logika - orders/services.py."""

from typing import Literal, get_args

from django.conf import settings
from django.db import models
from django.db.models import Q

from core.models import TimestampedModel

# Typy używane też w schematach API.
StatusColor = Literal["gray", "blue", "sky", "violet", "pink", "green", "amber", "orange", "red"]
FieldKind = Literal["text", "number", "select", "date", "boolean"]


class StatusGroup(TimestampedModel):
    """Grupa statusów na liście zamówień (np. „Do realizacji”). Usunięcie grupy zostawia jej statusy bez grupy."""

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=255)
    position = models.IntegerField(default=0)

    class Meta:
        db_table = "orders_status_groups"
        ordering = ["position", "id"]
        constraints = [models.UniqueConstraint(fields=["account", "name"], name="orders_status_groups_name")]

    def __str__(self):
        return self.name


class Status(TimestampedModel):
    """Status zamówienia zdefiniowany przez konto. Sam status niczego nie zmienia w magazynie.
    Dokładnie jeden status konta jest domyślny - dostają go nowe zamówienia."""

    COLORS: tuple[StatusColor, ...] = get_args(StatusColor)

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="+")
    status_group = models.ForeignKey(
        StatusGroup, on_delete=models.SET_NULL, null=True, blank=True, related_name="statuses"
    )
    name = models.CharField(max_length=255)
    color = models.CharField(max_length=20, default="gray")
    position = models.IntegerField(default=0)
    default = models.BooleanField(default=False)

    class Meta:
        db_table = "orders_statuses"
        ordering = ["position", "id"]
        constraints = [
            models.UniqueConstraint(fields=["account", "name"], name="orders_statuses_name"),
            models.UniqueConstraint(fields=["account"], condition=Q(default=True), name="orders_statuses_one_default"),
        ]

    def __str__(self):
        return self.name


class CustomField(TimestampedModel):
    """Pole dodatkowe zamówienia, np. „Priorytet” (lista), „Prezent” (tak/nie). Wartości są w
    `Order.custom_fields` pod kluczem id pola. Typu nie zmieniamy po utworzeniu."""

    KINDS: dict[FieldKind, str] = {
        "text": "Tekst",
        "number": "Liczba",
        "select": "Lista",
        "date": "Data",
        "boolean": "Tak / nie",
    }

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=20, default="text")
    options = models.JSONField(default=list, blank=True)
    position = models.IntegerField(default=0)

    class Meta:
        db_table = "orders_custom_fields"
        ordering = ["position", "id"]
        constraints = [models.UniqueConstraint(fields=["account", "name"], name="orders_custom_fields_name")]

    def __str__(self):
        return self.name


class NumberSequence(models.Model):
    """Licznik numerów zamówień konta w danym roku: 2026/000001, 2026/000002…"""

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="+")
    year = models.IntegerField()
    last_value = models.IntegerField(default=0)

    class Meta:
        db_table = "orders_number_sequences"
        constraints = [models.UniqueConstraint(fields=["account", "year"], name="orders_number_sequences_year")]


class Order(TimestampedModel):
    """Zamówienie z dowolnego źródła. Dane klienta i pozycji są migawką z chwili złożenia."""

    class Source(models.TextChoices):
        LIVE = "live", "Live"
        MULTICHANNEL = "multichannel", "E-commerce"
        MANUAL = "manual", "Ręczne"
        API = "api", "API"

    class PaymentStatus(models.TextChoices):
        UNPAID = "unpaid", "Nieopłacone"
        PARTIAL = "partial", "Częściowo"
        PAID = "paid", "Opłacone"
        OVERPAID = "overpaid", "Nadpłata"

    class PaymentMethod(models.TextChoices):
        TRANSFER = "transfer", "Przelew"
        ONLINE = "online", "Płatność online"
        COD = "cod", "Za pobraniem"
        CASH = "cash", "Gotówka"

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="+")
    number = models.CharField(max_length=50)
    source = models.CharField(max_length=20, choices=Source)
    source_channel = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    external_id = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    customer = models.ForeignKey(
        "customers.Customer", on_delete=models.PROTECT, null=True, blank=True, related_name="orders"
    )
    customer_name = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    customer_email = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    customer_phone = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    status = models.ForeignKey(Status, on_delete=models.PROTECT, related_name="orders")
    # Status płatności wynika z kwoty wpłaconej i wartości zamówienia - liczony przy zapisie (filtry listy).
    payment_status = models.CharField(max_length=20, choices=PaymentStatus, default=PaymentStatus.UNPAID)
    payment_method = models.CharField(max_length=20, choices=PaymentMethod, null=True, blank=True)  # noqa: DJ001
    paid_cents = models.IntegerField(default=0)
    currency = models.CharField(max_length=3, default="PLN")
    price_group = models.ForeignKey(
        "inventory.PriceGroup", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    warehouse = models.ForeignKey(
        "inventory.Warehouse", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    stock_reserved = models.BooleanField(default=False)
    subtotal_cents = models.IntegerField(default=0)
    shipping_cents = models.IntegerField(default=0)
    total_cents = models.IntegerField(default=0)
    billing_address = models.JSONField(default=dict, blank=True)
    shipping_address = models.JSONField(default=dict, blank=True)
    pickup_point = models.JSONField(default=dict, blank=True)
    wants_invoice = models.BooleanField(default=False)
    shipping_method = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    custom_fields = models.JSONField(default=dict, blank=True)
    notes = models.TextField(null=True, blank=True)  # noqa: DJ001
    customer_message = models.TextField(null=True, blank=True)  # noqa: DJ001
    placed_at = models.DateTimeField()

    class Meta:
        db_table = "orders_orders"
        indexes = [
            models.Index(fields=["account", "placed_at"], name="orders_account_placed_at"),
            models.Index(fields=["account", "status"], name="orders_account_status"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["account", "number"], name="orders_account_number"),
            models.UniqueConstraint(
                fields=["account", "source", "external_id"],
                condition=Q(external_id__isnull=False),
                name="orders_account_source_external_id",
            ),
        ]

    def __str__(self):
        return self.number

    def inventory_label(self):
        """Opis zamówienia w rezerwacjach i historii ruchów magazynu."""
        return f"Zamówienie {self.number}"

    @property
    def remaining_cents(self):
        return max(self.total_cents - self.paid_cents, 0)

    @property
    def overpaid_cents(self):
        return max(self.paid_cents - self.total_cents, 0)

    @property
    def cod_pending(self):
        """Za pobraniem i nic jeszcze nie wpłacono - klient zapłaci kurierowi."""
        return self.payment_method == self.PaymentMethod.COD and self.paid_cents == 0

    def recalculate_totals(self, items=None):
        items = list(self.items.all()) if items is None else items
        self.subtotal_cents = sum(i.quantity * i.unit_price_cents for i in items)
        self.total_cents = self.subtotal_cents + (self.shipping_cents or 0)

    def save(self, *args, **kwargs):
        paid, total = self.paid_cents or 0, self.total_cents or 0
        if paid <= 0:
            self.payment_status = self.PaymentStatus.UNPAID
        elif paid < total:
            self.payment_status = self.PaymentStatus.PARTIAL
        elif paid == total:
            self.payment_status = self.PaymentStatus.PAID
        else:
            self.payment_status = self.PaymentStatus.OVERPAID
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = {*kwargs["update_fields"], "payment_status", "updated_at"}
        super().save(*args, **kwargs)


class Item(TimestampedModel):
    """Pozycja zamówienia: migawka produktu (SKU, nazwa, cena, VAT) z chwili zamówienia.
    `product` jest pusty dla pozycji spoza katalogu."""

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="+")
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        "inventory.Product", on_delete=models.SET_NULL, null=True, blank=True, related_name="order_items"
    )
    sku = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    name = models.CharField(max_length=255)
    quantity = models.IntegerField()
    unit_price_cents = models.IntegerField()
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=23)  # pyright: ignore[reportArgumentType]
    total_cents = models.IntegerField()

    class Meta:
        db_table = "orders_items"
        ordering = ["id"]
        constraints = [models.CheckConstraint(condition=Q(quantity__gt=0), name="orders_items_quantity_positive")]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.total_cents = self.quantity * self.unit_price_cents
        super().save(*args, **kwargs)


class StatusChange(models.Model):
    """Historia statusów: kto, kiedy i z jakiego statusu na jaki. Nazwy statusów są migawką - historia zostaje
    czytelna po zmianie nazwy albo usunięciu statusu."""

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="+")
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="status_changes")
    from_status = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    from_status_ref = models.ForeignKey(
        Status, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", db_column="from_status_id"
    )
    to_status = models.CharField(max_length=255)
    to_status_ref = models.ForeignKey(
        Status, on_delete=models.SET_NULL, null=True, blank=True, related_name="+", db_column="to_status_id"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    note = models.TextField(null=True, blank=True)  # noqa: DJ001
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "orders_status_changes"
        ordering = ["id"]
