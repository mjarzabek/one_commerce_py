"""Karta produktu i wariantu: dane, treści, ceny i stan zapisywane razem.

Klucze błędów to nazwy pól schematu CardIn: "name", "sku", "prices.<id>", "parameters.0.name", "stock.<id>",
a błąd całego formularza - "base".
"""

from django.db import IntegrityError, transaction

from core.errors import FormError
from core.money import DEFAULT_TAX_RATE
from core.ordering import next_position

from .. import stock
from ..models import DESCRIPTIONS, DIMENSIONS, Category, Product, StockItem
from ..selectors import config
from .prices import set_price

SKU_TAKEN = "Ten SKU jest już zajęty w katalogu"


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


def save_product(account, product, fields, *, prices=None, on_hand=None, user=None):
    """Zapisuje produkt albo wariant. Zmienia tylko pola obecne w `fields` (nazwy jak w CardIn); u wariantu None
    w polu dziedziczonym = wartość z produktu głównego.

    `prices` - {price_group_id: grosze | None}, None usuwa cenę; grupy spoza katalogu są pomijane.
    `on_hand` - {warehouse_id: sztuki}, magazyny spoza katalogu są pomijane.
    Rzuca FormError z błędami wszystkich pól; wtedy nic nie zostaje zapisane.
    """
    errors = _assign_fields(product, fields) | _card_errors(account, product)
    if errors:
        raise FormError(errors)

    with transaction.atomic():
        try:
            with transaction.atomic():
                product.save()
        except IntegrityError as error:
            raise FormError({"sku": [SKU_TAKEN]}) from error
        if product.is_sellable:
            _save_prices(account, product, prices or {}, user)
            _save_stock(account, product, on_hand or {}, user)
    return product


def _assign_fields(product, fields):
    """Przypisuje pola do produktu. Zwraca błędy parametrów (pozostałe pola sprawdza schemat i `_card_errors`)."""
    if "name" in fields:
        product.name = (fields["name"] or "").strip()
    for field in ("sku", "ean", "manufacturer"):
        if field in fields:
            setattr(product, field, " ".join((fields[field] or "").split()) or None)
    if fields.get("status") is not None:
        product.status = fields["status"]
    for field in ("category_id", "tax_rate"):
        if field in fields:
            setattr(product, field, fields[field])
    for field in DESCRIPTIONS:
        if field in fields:
            # Produkt główny nie ma po kim dziedziczyć, więc brak opisu to "".
            setattr(product, field, fields[field] if product.is_variant else fields[field] or "")
    for field, (column, factor) in DIMENSIONS.items():
        if field in fields:
            value = fields[field]
            setattr(product, column, None if value is None else round(value * factor))
    if fields.get("parameters") is None:
        return {}
    return _assign_parameters(product, fields["parameters"])


def _assign_parameters(product, rows):
    """Wiersze bez nazwy i wartości są pomijane, ale numer wiersza w kluczu błędu jest z formularza."""
    parameters, errors = [], {}
    for index, row in enumerate(rows):
        name, value = row["name"].strip(), row["value"].strip()
        if not name and not value:
            continue
        if not name:
            errors[f"parameters.{index}.name"] = ["Podaj nazwę parametru"]
        if not value:
            errors[f"parameters.{index}.value"] = ["Podaj wartość parametru"]
        parameters.append({"name": name, "value": value})
    product.parameters = parameters
    return errors


def _card_errors(account, product):
    errors = {}
    if not product.name:
        errors["name"] = ["Podaj nazwę"]
    if not product.is_variant and product.tax_rate is None:
        errors["tax_rate"] = ["Podaj stawkę VAT"]
    if product.is_sellable and not product.sku:
        errors["sku"] = ["Podaj SKU"]
    if (
        product.sku
        and Product.objects.filter(catalog_id=product.catalog_id, sku=product.sku).exclude(pk=product.pk).exists()
    ):
        errors["sku"] = [SKU_TAKEN]

    if product.category_id:
        category = Category.objects.filter(account=account, pk=product.category_id).first()
        if category is None:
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
    return errors


def _parent_has_stock(parent):
    if parent.variants.exists():
        return False
    items = StockItem.objects.filter(product_id=parent.pk)
    return items.filter(on_hand__gt=0).exists() or items.filter(reserved__gt=0).exists()


def _save_prices(account, product, prices, user):
    for group in config.price_groups(account, product.catalog):
        if group.id in prices:
            set_price(product, group.id, prices[group.id], user=user)


def _save_stock(account, product, on_hand, user):
    """Stan w magazynach katalogu, z wpisem w historii."""
    for warehouse in config.warehouses(account, product.catalog):
        if warehouse.id not in on_hand:
            continue
        try:
            stock.set_on_hand(account, product.pk, on_hand[warehouse.id], warehouse_id=warehouse.id, user=user)
        except (stock.StrictControl, ValueError) as error:
            raise FormError({f"stock.{warehouse.id}": [str(error)]}) from error
