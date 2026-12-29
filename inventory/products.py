"""Produkty i warianty (Rails: walidacje z app/models/inventory/product.rb + operacje z app/models/inventory.rb).

Formularz karty (produktu i wariantu) przychodzi jako słownik pól tekstowych - tak jak w Railsach `CARD_PARAMS`:
  name, sku, ean, manufacturer, category_id, description…, status, tax_rate, length_cm/width_cm/height_cm/weight_kg,
  prices {price_group_id: "199.90"}, parameters [{name, value}]
Pola nieobecne w słowniku nie są zmieniane. U wariantu null w polu dziedziczonym = wartość z produktu głównego.

Błędy pól mają klucze jak w Railsach: "name", "sku", "prices.<id>", "parameters.0.name", "stock.<id>", "base"…
Produkt i stan zapisują się w jednej transakcji - błąd w którymkolwiek nie zapisuje niczego.
"""

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from core.errors import FormError
from core.money import DEFAULT_TAX_RATE
from core.ordering import next_position

from . import services, stock
from .models import (
    DESCRIPTIONS,
    DIMENSIONS,
    Category,
    Price,
    PriceChange,
    Product,
    ProductImage,
    StockItem,
)
from .money import parse_money

INVALID_MONEY = "Nieprawidłowa kwota - wpisz np. 199.99"
INVALID_STOCK = "Podaj stan (0 lub więcej)"
MAX_STOCK = 1_000_000_000  # z zapasem na rezerwacje - kolumny ze stanem to IntegerField
MAX_DIMENSION = 1_000_000_000  # mm albo g


# --- Zapis karty --------------------------------------------------------------------------------


def save_product(account, product, card, *, stock_inputs=None, price_group_ids=(), user=None):
    """Zapisuje produkt albo wariant z formularza karty i (opcjonalnie) stan „na stanie” w magazynach.

    `price_group_ids` - grupy cenowe katalogu produktu; ceny z innych grup są pomijane.
    Rzuca FormError z błędami wszystkich pól; wtedy nic nie zostaje zapisane.
    """
    errors = {}
    prices = _assign_card(product, card, errors)
    if prices is not None and not product.has_variants:
        prices = {gid: value for gid, value in prices.items() if gid in set(price_group_ids)}
        price_changes = _parse_prices(prices, errors)
    else:
        price_changes = {}
    _validate(account, product, errors)
    if errors:
        raise FormError(errors)

    with transaction.atomic():
        try:
            with transaction.atomic():
                product.save()
        except IntegrityError as error:
            raise FormError({"sku": [SKU_TAKEN]}) from error
        for group_id, cents in price_changes.items():
            set_price(product, group_id, cents, user=user)
        stock_errors = _apply_stock(account, product, stock_inputs, user)
        if stock_errors:
            raise FormError(stock_errors)  # wycofuje transakcję - także zapis produktu
    return product


def new_product(account, catalog):
    return Product(account=account, catalog=catalog, tax_rate=DEFAULT_TAX_RATE, status=Product.Status.DRAFT)


def new_variant(parent):
    return Product(
        account_id=parent.account_id,
        catalog_id=parent.catalog_id,
        parent=parent,
        position=next_position(parent.variants),
        tax_rate=None,
        status=Product.Status.ACTIVE,
    )


SKU_TAKEN = "Ten SKU jest już zajęty w katalogu"


def _assign_card(product, card, errors):
    """Przypisuje pola z formularza. Zwraca ceny z formularza ({group_id: tekst}) albo None, gdy ich nie podano."""
    variant = product.is_variant

    if "name" in card:
        product.name = (card["name"] or "").strip()
    for field in ("sku", "ean", "manufacturer"):
        if field in card:
            product_value = re.sub(r"\s+", " ", card[field] or "").strip()
            setattr(product, field, product_value or None)
    if "status" in card and card["status"] is not None:
        product.status = card["status"]
    if "category_id" in card:
        product.category_id = card["category_id"]
    for field in DESCRIPTIONS:
        if field in card:
            value = card[field]
            # Produkt główny: pusty opis to "" (nie ma po kim dziedziczyć). Wariant: null = dziedziczenie.
            setattr(product, field, value if variant or value is not None else "")
    if "tax_rate" in card:
        _assign_tax_rate(product, card["tax_rate"], errors)
    for input_name, (column, factor) in DIMENSIONS.items():
        if input_name in card:
            _assign_dimension(product, input_name, column, factor, card[input_name], errors)
    if "parameters" in card and card["parameters"] is not None:
        product.parameters = _clean_parameters(card["parameters"])
        for index, row in enumerate(product.parameters):
            if not row["name"]:
                errors[f"parameters.{index}.name"] = ["Podaj nazwę parametru"]
            if not row["value"]:
                errors[f"parameters.{index}.value"] = ["Podaj wartość parametru"]

    prices = card.get("price_inputs")
    return None if prices is None else prices


def _assign_tax_rate(product, raw, errors):
    text = str(raw if raw is not None else "").strip().replace(",", ".")
    if not text:
        product.tax_rate = None
        return
    try:
        value = Decimal(text)
    except InvalidOperation:
        errors["tax_rate"] = ["Podaj stawkę VAT"]
        return
    if not value.is_finite() or not 0 <= value <= 100:
        errors["tax_rate"] = ["Stawka VAT musi być w zakresie 0-100"]
        return
    product.tax_rate = value


def _assign_dimension(product, input_name, column, factor, raw, errors):
    text = re.sub(r"\s", "", str(raw if raw is not None else "")).replace(",", ".")
    if not text:
        setattr(product, column, None)
    elif re.fullmatch(r"\d+(\.\d+)?", text) and (value := round(Decimal(text) * factor)) <= MAX_DIMENSION:
        setattr(product, column, value)
    else:
        errors[input_name] = ["Podaj liczbę, np. 12,5"]


def _clean_parameters(rows):
    """Wiersze bez nazwy i wartości są pomijane."""
    result = []
    for row in rows:
        name, value = str(row.get("name") or "").strip(), str(row.get("value") or "").strip()
        if name or value:
            result.append({"name": name, "value": value})
    return result


def _parse_prices(inputs, errors):
    """{group_id: "199.90" | ""} → {group_id: grosze | None (usuń cenę)}."""
    result = {}
    for group_id, value in inputs.items():
        if str(value or "").strip() == "":
            result[group_id] = None
        elif (cents := parse_money(value)) is not None:
            result[group_id] = cents
        else:
            errors[f"prices.{group_id}"] = [INVALID_MONEY]
    return result


def _validate(account, product, errors):
    if not product.name:
        errors.setdefault("name", ["Podaj nazwę"])
    if product.status not in Product.Status.values:
        errors["status"] = ["Nieznany status"]
    if not product.is_variant and product.tax_rate is None and "tax_rate" not in errors:
        errors["tax_rate"] = ["Podaj stawkę VAT"]
    if product.is_sellable and not product.sku:
        errors.setdefault("sku", ["Podaj SKU"])
    if (
        product.sku
        and Product.objects.filter(catalog_id=product.catalog_id, sku=product.sku).exclude(pk=product.pk).exists()
    ):
        errors["sku"] = [SKU_TAKEN]
    if product.catalog.account_id != account.id:
        errors["catalog_id"] = ["Katalog nie należy do konta"]

    if product.category_id and "category_id" not in errors:
        category = Category.objects.filter(pk=product.category_id).first()
        if category is None or category.account_id != account.id:
            errors["category_id"] = ["Kategoria nie należy do konta"]
        elif not category.is_general and category.catalog_id != product.catalog_id:
            errors["category_id"] = ["Kategoria należy do innego katalogu"]

    if product.is_variant:
        parent = product.parent
        if parent.is_variant:
            errors["base"] = ["Produkt główny nie może być wariantem"]
        elif product.pk is None and _parent_has_stock(parent):
            # Produkt prosty z towarem nie może dostać wariantów - stan musiałby „zniknąć” z produktu głównego.
            errors["base"] = [f"Produkt „{parent.name}” ma towar na stanie - wyzeruj jego stan, zanim dodasz warianty"]


def _parent_has_stock(parent):
    if parent.variants.exists():
        return False
    return (
        StockItem.objects.filter(product_id=parent.pk, on_hand__gt=0).exists()
        or StockItem.objects.filter(product_id=parent.pk, reserved__gt=0).exists()
    )


def parse_on_hand(value):
    text = str(value if value is not None else "").strip()
    if not re.fullmatch(r"\d{1,10}", text) or int(text) > MAX_STOCK:
        return None
    return int(text)


def _apply_stock(account, product, inputs, user):
    """Stan „na stanie” z formularza ({warehouse_id: "5"}) w magazynach katalogu, z wpisem w historii."""
    if not inputs or not product.is_sellable:
        return {}
    valid = {str(w.id) for w in services.warehouses(account, catalog=product.catalog)}
    levels = {wid: value for wid, value in inputs.items() if str(wid) in valid}
    invalid = [wid for wid, value in levels.items() if parse_on_hand(value) is None]
    if invalid:
        return {f"stock.{wid}": [INVALID_STOCK] for wid in invalid}
    for wid, value in levels.items():
        try:
            stock.set_on_hand(account, product.pk, parse_on_hand(value), warehouse_id=int(wid), user=user)
        except (stock.StrictControl, stock.NotSellable, ValueError) as error:
            return {f"stock.{wid}": [str(error)]}
    return {}


# --- Ceny ---------------------------------------------------------------------------------------


@transaction.atomic
def set_price(product, price_group_id, amount_cents, *, user=None):
    """Ustawia cenę w grupie (None usuwa cenę). Każda zmiana trafia do historii cen."""
    price = Price.objects.filter(product=product, price_group_id=price_group_id).first()
    before = price.amount_cents if price else None
    if amount_cents == before:
        return
    if price is None:
        Price.objects.create(
            account_id=product.account_id, product=product, price_group_id=price_group_id, amount_cents=amount_cents
        )
    elif amount_cents is None:
        price.delete()
    else:
        price.amount_cents = amount_cents
        price.save(update_fields=["amount_cents", "updated_at"])
    PriceChange.objects.create(
        account_id=product.account_id,
        product=product,
        price_group_id=price_group_id,
        amount_cents_before=before,
        amount_cents_after=amount_cents,
        user=user,
    )


# --- Operacje na liście -------------------------------------------------------------------------


@transaction.atomic
def delete_products(account, ids):
    """Usuwa produkty główne razem z wariantami - także z towarem i historią. Zwraca liczbę usuniętych produktów."""
    count = 0
    for product in Product.objects.main().filter(account=account, pk__in=ids).prefetch_related("variants"):
        family = [product.pk, *(v.pk for v in product.variants.all())]
        for image in ProductImage.objects.filter(product_id__in=family):
            delete_image(image)
        Product.objects.filter(parent_id=product.pk).delete()
        product.delete()
        count += 1
    return count


@transaction.atomic
def delete_variant(variant):
    for image in variant.images.all():
        delete_image(image)
    variant.delete()


def update_status(account, ids, status):
    if status not in Product.Status.values:
        raise ValueError(f"Nieznany status: {status}")
    return Product.objects.main().filter(account=account, pk__in=ids).update(status=status, updated_at=timezone.now())


@transaction.atomic
def duplicate_product(account, product_id):
    """Kopia produktu głównego jako szkic: dane, ceny, zdjęcia i warianty - bez stanu i historii.
    SKU dostaje końcówkę „-KOPIA”, EAN zostaje pusty."""
    source = (
        Product.objects.main()
        .prefetch_related("prices", "images", "variants__prices", "variants__images")
        .get(account=account, pk=product_id)
    )
    copy = _duplicate_record(source, name=f"{source.name} (kopia)", status=Product.Status.DRAFT)
    for variant in source.variants.all():
        _duplicate_record(variant, parent=copy)
    return copy


def _duplicate_record(source, **attrs):
    copy = Product.objects.get(pk=source.pk)
    copy.pk = copy.id = None
    copy._state.adding = True
    copy.sku = _duplicate_sku(source)
    copy.ean = None
    for key, value in attrs.items():
        setattr(copy, key, value)
    copy.save()
    Price.objects.bulk_create(
        Price(account_id=copy.account_id, product=copy, price_group_id=p.price_group_id, amount_cents=p.amount_cents)
        for p in source.prices.all()
    )
    for image in source.images.all():
        with image.file.open("rb") as handle:
            content = ContentFile(handle.read(), name=image.file.name.rsplit("/", 1)[-1])
        ProductImage.objects.create(account_id=copy.account_id, product=copy, position=image.position, file=content)
    return copy


def _duplicate_sku(source):
    if source.sku is None:
        return None
    taken = set(
        Product.objects.filter(catalog_id=source.catalog_id, sku__startswith=f"{source.sku}-KOPIA").values_list(
            "sku", flat=True
        )
    )
    n = 1
    while True:
        candidate = f"{source.sku}-KOPIA" + (f"-{n}" if n > 1 else "")
        if candidate not in taken:
            return candidate
        n += 1


# --- Zdjęcia ------------------------------------------------------------------------------------

IMAGE_MAX_SIZE = 10 * 1024 * 1024
IMAGE_LIMIT = 16


def image_extension(upload):
    """Rozszerzenie według zawartości pliku; None, gdy to nie zdjęcie. Nazwie i typowi z przeglądarki nie ufamy:
    plik .html podany jako zdjęcie otworzyłby się jako strona w domenie panelu."""
    upload.seek(0)
    head = upload.read(12)
    upload.seek(0)
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


def image_error(upload):
    if image_extension(upload) is None:
        return "musi być zdjęciem (JPG, PNG, WEBP lub GIF)"
    if upload.size > IMAGE_MAX_SIZE:
        return "jest za duży - maksymalnie 10 MB"
    return None


def add_images(product, uploads):
    """Dodaje zdjęcia na koniec. Zwraca listę błędów („plik.jpg: …”) dla odrzuconych plików."""
    position = max((i.position for i in product.images.all()), default=0)
    errors = []
    for upload in uploads:
        if error := image_error(upload):
            errors.append(f"{upload.name}: {error}")
            continue
        position += 1
        upload.name = f"{Path(upload.name).stem}.{image_extension(upload)}"
        ProductImage.objects.create(account_id=product.account_id, product=product, position=position, file=upload)
    return errors


@transaction.atomic
def move_image(image, position):
    """Nowe miejsce zdjęcia (0 = zdjęcie główne)."""
    ordered = [i for i in image.product.images.all() if i.pk != image.pk]
    ordered.insert(max(0, min(position, len(ordered))), image)
    for index, item in enumerate(ordered):
        ProductImage.objects.filter(pk=item.pk).update(position=index)


@transaction.atomic
def delete_image(image):
    """Usuwa zdjęcie, a plik - dopiero po zatwierdzeniu transakcji."""
    storage, name = image.file.storage, image.file.name
    image.delete()
    if name:
        transaction.on_commit(lambda: storage.delete(name))


# --- Tworzenie z kodu (seed, import, API) -------------------------------------------------------


@transaction.atomic
def create_product(account, attrs, *, variants=(), catalog=None):
    """Produkt prosty albo wariantowy (z `variants`). Ceny: `prices` {price_group_id: grosze}.

    create_product(account, {"name": "Kubek", "sku": "KUBEK", "prices": {group.id: 4900}})
    create_product(account, {"name": "Sukienka Lena", "sku": "LENA"},
                   variants=[{"name": "S", "sku": "LENA-S", "prices": {group.id: 19900}}])
    """
    catalog = catalog or services.default_catalog(account)

    def build(data, **extra):
        data = dict(data)
        prices = data.pop("prices", {})
        product = Product.objects.create(account=account, catalog=catalog, **extra, **data)
        Price.objects.bulk_create(
            Price(account=account, product=product, price_group_id=gid, amount_cents=cents)
            for gid, cents in prices.items()
            if cents is not None
        )
        return product

    product = build({"tax_rate": DEFAULT_TAX_RATE, **attrs})
    for position, variant in enumerate(variants):
        build(variant, parent=product, position=position)
    return product


# --- Migawki produktów dla innych domen (zamówienia) ---------------------------------------------


@dataclass(frozen=True)
class ProductInfo:
    """Migawka produktu sprzedawalnego (prosty albo wariant). `name` to pełna nazwa („Sukienka Lena - M”),
    cena z wybranej grupy cenowej (None, gdy produkt nie ma w niej ceny)."""

    id: int
    parent_id: int | None
    catalog_id: int
    sku: str | None
    ean: str | None
    name: str
    tax_rate: Decimal
    price_group_id: int
    price_cents: int | None
    currency: str


def product_info(product, price_group):
    return ProductInfo(
        id=product.id,
        parent_id=product.parent_id,
        catalog_id=product.catalog_id,
        sku=product.sku,
        ean=product.ean,
        name=product.display_name,
        tax_rate=product.effective_tax_rate,
        price_group_id=price_group.id,
        price_cents=product.price_cents_in(price_group.id),
        currency=price_group.currency,
    )


def _with_family(queryset):
    return queryset.select_related("parent").prefetch_related("prices", "variants")


def find_products(account, *, ids=None, skus=None, catalog=None, price_group=None):
    """Migawki produktów sprzedawalnych po id lub SKU, z ceną z grupy (domyślnie - domyślnej).
    Produkty główne wariantowe są pomijane."""
    price_group = price_group or services.default_price_group(account)
    scope = Product.objects.filter(account=account)
    if ids is not None:
        scope = scope.filter(pk__in=ids)
    if skus is not None:
        scope = scope.filter(sku__in=skus)
    if catalog is not None:
        scope = scope.filter(catalog=catalog)
    return [product_info(p, price_group) for p in _with_family(scope) if p.is_sellable]


def search_sellable(account, query, *, price_group, limit=20):
    """Produkty sprzedawalne po nazwie (także produktu głównego), SKU i EAN - np. do dodawania pozycji zamówienia."""
    scope = Product.objects.sellable().filter(account=account)
    query = (query or "").strip()
    if query:
        scope = scope.filter(
            Q(name__icontains=query)
            | Q(sku__icontains=query)
            | Q(ean__icontains=query)
            | Q(parent__name__icontains=query)
        )
    products = list(_with_family(scope.order_by("name", "id"))[:limit])
    return [product_info(p, price_group) for p in sorted(products, key=lambda p: p.display_name)]


def default_price_group_for(account, product_ids):
    """Domyślna grupa cenowa dla produktów (wg katalogu pierwszego z nich) - np. dla zamówienia."""
    catalog_id = (
        Product.objects.filter(account=account, pk__in=[i for i in product_ids if i])
        .order_by("id")
        .values_list("catalog_id", flat=True)
        .first()
    )
    catalog = services.catalogs(account).filter(pk=catalog_id).first() if catalog_id else None
    return services.default_price_group(account, catalog)


def main_images(account, product_ids):
    """Zdjęcia główne produktów (wariant bez własnego - zdjęcie produktu głównego): {product_id: ProductImage}."""
    result = {}
    products = Product.objects.filter(account=account, pk__in=product_ids).prefetch_related("images", "parent__images")
    for product in products:
        images = list(product.images.all()) or (list(product.parent.images.all()) if product.parent_id else [])
        if images:
            result[product.id] = images[0]
    return result
