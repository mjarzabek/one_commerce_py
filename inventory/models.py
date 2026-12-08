"""Inventory (w panelu sekcja „Produkty”): magazyny, katalogi, grupy cenowe, kategorie, produkty, ceny, stany.

Odpowiedniki z Railsów: app/models/inventory/*.rb. Logika operacji (zakładanie konfiguracji, zmiany stanów itd.)
jest w inventory/services.py - jak moduł `Inventory` w app/models/inventory.rb.

Tabele mają te same nazwy co w Railsach (`inventory_*`).
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from core.models import TimestampedModel


class Warehouse(TimestampedModel):
    """Magazyn konta - fizyczne miejsce składowania. Katalogi wybierają, z których magazynów korzystają.

    `strict_control` - ścisła kontrola magazynowa: stan zmieniają tylko dokumenty magazynowe (i zamówienia),
    bez ręcznej edycji.
    """

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="warehouses")
    name = models.CharField(max_length=255)
    position = models.IntegerField(default=0)
    strict_control = models.BooleanField(default=False)

    class Meta:
        db_table = "inventory_warehouses"
        ordering = ["position", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["account", "name"], name="index_inventory_warehouses_on_account_id_and_name"
            ),
        ]

    def __str__(self):
        return self.name


class PriceGroup(TimestampedModel):
    """Grupa cenowa (np. „Detal PL”, „Allegro”, „EU” w EUR). Grupa domyślna konta obsługuje Live i zamówienia ręczne."""

    CURRENCIES = ["PLN", "EUR", "CZK", "USD", "GBP"]

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="price_groups")
    name = models.CharField(max_length=255)
    currency = models.CharField(max_length=3, default="PLN", choices=[(c, c) for c in CURRENCIES])
    default = models.BooleanField(default=False)
    position = models.IntegerField(default=0)

    class Meta:
        db_table = "inventory_price_groups"
        # Rails: scope :ordered
        ordering = ["-default", "position", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["account", "name"], name="index_inventory_price_groups_on_account_id_and_name"
            ),
            # Jedna grupa domyślna w koncie (częściowy unikalny indeks).
            models.UniqueConstraint(
                fields=["account"], condition=Q(default=True), name="index_inventory_price_groups_one_default"
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.currency})"


class Catalog(TimestampedModel):
    """Katalog produktów (np. „Odzież”, „Hurt”). Produkt należy do jednego katalogu, SKU jest unikalne w katalogu.

    Katalog korzysta z wybranych magazynów konta (stan łączny produktu to suma tych magazynów)
    i wybranych grup cenowych (produkty katalogu mają ceny w tych grupach).
    """

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="catalogs")
    name = models.CharField(max_length=255)
    position = models.IntegerField(default=0)
    warehouses = models.ManyToManyField(Warehouse, through="CatalogWarehouse", related_name="catalogs")
    price_groups = models.ManyToManyField(PriceGroup, through="CatalogPriceGroup", related_name="catalogs")

    class Meta:
        db_table = "inventory_catalogs"
        ordering = ["position", "id"]
        constraints = [
            models.UniqueConstraint(fields=["account", "name"], name="index_inventory_catalogs_on_account_id_and_name"),
        ]

    def __str__(self):
        return self.name


class CatalogWarehouse(models.Model):
    catalog = models.ForeignKey(Catalog, on_delete=models.CASCADE)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)

    class Meta:
        db_table = "inventory_catalog_warehouses"
        constraints = [
            models.UniqueConstraint(fields=["catalog", "warehouse"], name="idx_on_catalog_id_warehouse_id_6c8540d0ac"),
        ]


class CatalogPriceGroup(models.Model):
    catalog = models.ForeignKey(Catalog, on_delete=models.CASCADE)
    price_group = models.ForeignKey(PriceGroup, on_delete=models.CASCADE)

    class Meta:
        db_table = "inventory_catalog_price_groups"
        constraints = [
            models.UniqueConstraint(
                fields=["catalog", "price_group"], name="idx_on_catalog_id_price_group_id_d549cef6da"
            ),
        ]


class Category(TimestampedModel):
    """Kategoria produktów. Drzewo przez kategorię nadrzędną (`parent`).

    - Ogólna (bez katalogu) - do wyboru w produktach każdego katalogu.
    - Katalogu - tylko w produktach tego katalogu. Jej nadrzędna może być ogólna albo z tego samego katalogu.
    - Źródło: „manual” albo marketplace (np. „allegro”) - wtedy `external_id` to id kategorii w marketplace.
    """

    MANUAL = "manual"
    SOURCE_LABELS = {MANUAL: "Ręczna", "allegro": "Allegro"}

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="categories")
    # Kategorie katalogu znikają razem z nim (katalog można usunąć tylko bez produktów); ogólne zostają.
    catalog = models.ForeignKey(Catalog, on_delete=models.CASCADE, null=True, blank=True, related_name="categories")
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")
    name = models.CharField(max_length=255)
    source = models.CharField(max_length=50, default=MANUAL)
    external_id = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001 - NULL = brak id (unikalność)

    class Meta:
        db_table = "inventory_categories"
        verbose_name_plural = "categories"
        constraints = [
            models.UniqueConstraint(
                fields=["account", "source", "external_id"],
                condition=Q(external_id__isnull=False),
                name="index_inventory_categories_on_external_id",
            ),
            # Rails: validates :name, uniqueness: { scope: %i[account_id catalog_id parent_id], case_sensitive: false }
            # (NULLS NOT DISTINCT - dwie ogólne kategorie główne o tej samej nazwie też się powtarzają).
            models.UniqueConstraint(
                Lower("name"),
                "account",
                "catalog",
                "parent",
                name="inventory_categories_unique_name",
                nulls_distinct=False,
            ),
        ]

    def __str__(self):
        return self.name

    @property
    def is_general(self):
        return self.catalog_id is None

    def path(self, index=None):
        """Pełna ścieżka „Odzież › Sukienki › Letnie”. `index` - kategorie konta po id (bez dodatkowych zapytań)."""
        names, node, seen = [], self, set()
        while node is not None and node.pk not in seen:
            seen.add(node.pk)
            names.insert(0, node.name)
            node = index.get(node.parent_id) if index is not None else node.parent
        return " › ".join(names)

    def is_ancestor_of(self, other):
        """Czy `other` leży w poddrzewie tej kategorii (albo jest nią samą)."""
        node = other
        while node is not None:
            if node.pk == self.pk:
                return True
            node = node.parent
        return False


class ProductQuerySet(models.QuerySet):
    def main(self):
        return self.filter(parent__isnull=True)

    def sellable(self):
        """Produkty z własnymi cenami i stanami: warianty i produkty proste (bez wariantów)."""
        has_variants = Product.objects.filter(parent=models.OuterRef("pk"))
        return self.filter(Q(parent__isnull=False) | ~models.Exists(has_variants))


class Product(TimestampedModel):
    """Produkt w katalogu: prosty, główny wariantowy albo wariant (`parent`).

    Ceny i stany mają produkty sprzedawalne: proste i warianty. VAT, opisy, wymiary i waga wariantu są
    dziedziczone z produktu głównego, gdy na wariancie są puste (NULL). Pełna logika - etap 1b.
    ID produktów zaczynają się od 110 000 000 (migracja 0002).
    """

    PRODUCT_ID_START = 110_000_000

    class Status(models.TextChoices):
        DRAFT = "draft", "Szkic"
        ACTIVE = "active", "Aktywny"

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="products")
    catalog = models.ForeignKey(Catalog, on_delete=models.PROTECT, related_name="products")
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="variants")
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True, related_name="products")
    name = models.CharField(max_length=255)
    # NULL zamiast "" - SKU jest unikalne w katalogu tylko wtedy, gdy jest wpisane.
    sku = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    ean = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    manufacturer = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    # Opisy: NULL u wariantu = wartość z produktu głównego.
    description = models.TextField(null=True, blank=True)  # noqa: DJ001
    description_extra_1 = models.TextField(null=True, blank=True)  # noqa: DJ001
    description_extra_2 = models.TextField(null=True, blank=True)  # noqa: DJ001
    description_extra_3 = models.TextField(null=True, blank=True)  # noqa: DJ001
    status = models.CharField(max_length=20, choices=Status, default=Status.ACTIVE)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    weight_grams = models.IntegerField(null=True, blank=True)
    length_mm = models.IntegerField(null=True, blank=True)
    width_mm = models.IntegerField(null=True, blank=True)
    height_mm = models.IntegerField(null=True, blank=True)
    # [{"name": "Materiał", "value": "bawełna"}, …]
    parameters = models.JSONField(default=list, blank=True)
    position = models.IntegerField(default=0)

    objects = ProductQuerySet.as_manager()

    class Meta:
        db_table = "inventory_products"
        # Kolejność wariantów (Rails: has_many :variants, -> { order(:position, :id) }). Listy sortują same.
        ordering = ["position", "id"]
        indexes = [
            models.Index(fields=["account", "ean"], name="inventory_products_account_ean"),
            models.Index(fields=["catalog", "parent"], name="inventory_products_catalog_par"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["catalog", "sku"],
                condition=Q(sku__isnull=False),
                name="index_inventory_products_on_catalog_id_and_sku",
            ),
            # Produkt główny musi mieć stawkę VAT; wariant może ją dziedziczyć.
            models.CheckConstraint(
                condition=Q(parent__isnull=False) | Q(tax_rate__isnull=False), name="inventory_products_main_tax_rate"
            ),
        ]

    def __str__(self):
        return self.name

    # --- Rodzina produktu (produkt główny + warianty) -------------------------------------------
    # Metody korzystają z danych wczytanych przez prefetch_related("variants", "prices") - bez dodatkowych zapytań.

    @property
    def is_variant(self):
        return self.parent_id is not None

    @property
    def has_variants(self):
        return not self.is_variant and self.pk is not None and len(self.variants.all()) > 0

    @property
    def is_sellable(self):
        """Produkt z własnymi cenami i stanami: prosty albo wariant."""
        return self.is_variant or not self.has_variants

    @property
    def main_product(self):
        return self.parent if self.is_variant else self

    @property
    def display_name(self):
        return f"{self.parent.name} - {self.name}" if self.is_variant else self.name

    def effective(self, field):
        """Wartość pola z dziedziczeniem: własna wariantu albo (gdy pusta) produktu głównego."""
        if field not in INHERITED:
            raise ValueError(f"Pole nie jest dziedziczone: {field}")
        value = getattr(self, field)
        return getattr(self.parent, field) if value is None and self.is_variant else value

    @property
    def effective_tax_rate(self):
        return self.effective("tax_rate")

    def price_cents_in(self, price_group_id):
        if self.pk is None:  # nowy produkt (formularz „Dodaj produkt”) nie ma jeszcze cen
            return None
        return next((p.amount_cents for p in self.prices.all() if p.price_group_id == price_group_id), None)

    def inherited_parameters(self):
        """Parametry produktu głównego, których wariant nie nadpisuje."""
        if not self.is_variant:
            return []
        own = {p["name"].lower() for p in self.parameters}
        return [p for p in self.parent.parameters if p["name"].lower() not in own]


# Pola, które wariant dziedziczy z produktu głównego, dopóki nie ustawi własnej wartości.
INHERITED = [
    "tax_rate",
    "manufacturer",
    "category_id",
    "description",
    "description_extra_1",
    "description_extra_2",
    "description_extra_3",
    "length_mm",
    "width_mm",
    "height_mm",
    "weight_grams",
]

DESCRIPTIONS = ["description", "description_extra_1", "description_extra_2", "description_extra_3"]

# Wymiary i waga w formularzu: cm i kg („12,5”, „0,35”); w bazie milimetry i gramy.
DIMENSIONS = {
    "length_cm": ("length_mm", 10),
    "width_cm": ("width_mm", 10),
    "height_cm": ("height_mm", 10),
    "weight_kg": ("weight_grams", 1000),
}

TAX_RATES = [23, 8, 5, 0]
DEFAULT_TAX_RATE = 23


class Price(TimestampedModel):
    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="+")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="prices")
    price_group = models.ForeignKey(PriceGroup, on_delete=models.CASCADE, related_name="prices")
    amount_cents = models.IntegerField()

    class Meta:
        db_table = "inventory_prices"
        constraints = [
            models.UniqueConstraint(
                fields=["product", "price_group"], name="index_inventory_prices_on_product_id_and_price_group_id"
            ),
            models.CheckConstraint(condition=Q(amount_cents__gte=0), name="inventory_prices_amount_non_negative"),
        ]


class PriceChange(models.Model):
    """Historia cen: zmiana ceny produktu w grupie (z ilu na ile, kto). NULL przed = dodana, NULL po = usunięta."""

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="+")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="price_changes")
    price_group = models.ForeignKey(PriceGroup, on_delete=models.CASCADE, related_name="+")
    amount_cents_before = models.IntegerField(null=True, blank=True)
    amount_cents_after = models.IntegerField(null=True, blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "inventory_price_changes"


class StockItem(TimestampedModel):
    """Stan produktu w jednym magazynie: ile sztuk fizycznie jest (on_hand) i ile z nich jest zarezerwowanych."""

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="stock_items")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="stock_items")
    on_hand = models.IntegerField(default=0)
    reserved = models.IntegerField(default=0)

    class Meta:
        db_table = "inventory_stock_items"
        constraints = [
            models.UniqueConstraint(
                fields=["warehouse", "product"], name="index_inventory_stock_items_on_warehouse_id_and_product_id"
            ),
            models.CheckConstraint(
                condition=Q(reserved__gte=0) & Q(reserved__lte=models.F("on_hand")),
                name="inventory_stock_items_reserved_in_range",
            ),
        ]

    @property
    def available(self):
        return self.on_hand - self.reserved


class Holder(models.Model):
    """Posiadacz rezerwacji / ruchu (zamówienie, koszyk Live…) zapisany jako para typ + id, bez zależności od domeny."""

    holder_type = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    holder_id = models.BigIntegerField(null=True, blank=True)
    holder_label = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001

    class Meta:
        abstract = True


class Movement(Holder, TimestampedModel):
    """Historia zmian stanu fizycznego. Suma `quantity` dla produktu w magazynie = on_hand."""

    class Reason(models.TextChoices):
        RECEIPT = "receipt", "Przyjęcie"
        ADJUSTMENT = "adjustment", "Zmiana ręczna"
        SALE = "sale", "Sprzedaż"
        RETURN = "return", "Zwrot"

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="movements")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="movements")
    quantity = models.IntegerField()
    on_hand_before = models.IntegerField()
    on_hand_after = models.IntegerField()
    reason = models.CharField(max_length=20, choices=Reason)
    reference = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        db_table = "inventory_movements"
        indexes = [models.Index(fields=["holder_type", "holder_id"], name="inventory_movements_holder")]


class Reservation(Holder, TimestampedModel):
    """Rezerwacja sztuk w konkretnym magazynie dla posiadacza."""

    class Status(models.TextChoices):
        ACTIVE = "active"
        FULFILLED = "fulfilled"
        RELEASED = "released"

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="reservations")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="reservations")
    quantity = models.IntegerField()
    status = models.CharField(max_length=20, choices=Status, default=Status.ACTIVE)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "inventory_reservations"
        indexes = [models.Index(fields=["holder_type", "holder_id"], name="inventory_reservations_holder")]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="inventory_reservations_quantity_positive"),
        ]


class SourceSetting(TimestampedModel):
    """Ustawienia źródła zamówień (live / ecommerce / manual): z którego magazynu schodzi towar
    i czy zamówienie rezerwuje go od razu (True), czy dopiero zdejmuje przy wysyłce."""

    SOURCES = ["live", "ecommerce", "manual"]

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="+")
    source = models.CharField(max_length=20, choices=[(s, s) for s in SOURCES])
    enabled = models.BooleanField(default=True)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        db_table = "inventory_source_settings"
        constraints = [
            models.UniqueConstraint(
                fields=["account", "source"], name="index_inventory_source_settings_on_account_id_and_source"
            ),
        ]


class ProductImage(TimestampedModel):
    """Zdjęcie produktu. Kolejność według `position`; pierwsze jest zdjęciem głównym. Obsługa plików - etap 1b."""

    account = models.ForeignKey("accounts.Account", on_delete=models.CASCADE, related_name="+")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="images")
    position = models.IntegerField(default=0)
    file = models.FileField(upload_to="products/%Y/%m/")

    class Meta:
        db_table = "inventory_product_images"
        ordering = ["position", "id"]
