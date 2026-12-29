"""Kategorie produktów."""

from django.db import transaction

from core.errors import ActionError, FormError
from core.names import clean_name, save_unique

from ..models import Category


@transaction.atomic
def save_category(account, category, *, name, catalog, parent):
    """Tworzy (category=None) albo zapisuje kategorię. `catalog=None` - ogólna, `parent=None` - główna."""
    errors = {}
    try:
        name = clean_name(name)
    except FormError as error:
        errors |= error.errors

    is_new = category is None
    if is_new:
        category = Category(account=account)
    catalog_id = catalog.id if catalog else None

    if parent is not None:
        if not is_new and category.is_ancestor_of(parent):
            errors["parent_id"] = ["Kategoria nie może być nadrzędną samej siebie ani swojej podkategorii"]
        elif not parent.is_general and parent.catalog_id != catalog_id:
            errors["parent_id"] = [
                "Kategoria ogólna może mieć tylko ogólną kategorię nadrzędną"
                if catalog_id is None
                else "Kategoria nadrzędna musi być ogólna albo z tego samego katalogu"
            ]

    # Przejście do katalogu: podkategorie i produkty muszą pasować do nowego katalogu.
    if not is_new and catalog_id is not None and catalog_id != category.catalog_id:
        if category.children.exclude(catalog_id=catalog_id).exists():
            errors["catalog_id"] = ["Kategoria ma podkategorie ogólne albo z innego katalogu"]
        elif category.products.exclude(catalog_id=catalog_id).exists():
            errors["catalog_id"] = ["Kategorię mają produkty z innego katalogu"]

    if errors:
        raise FormError(errors)

    category.name, category.catalog, category.parent = name, catalog, parent
    save_unique(category)
    return category


def delete_category(category):
    if category.children.exists():
        raise ActionError("Nie można usunąć kategorii z podkategoriami - najpierw usuń albo przenieś podkategorie.")
    # Produkty zostają bez kategorii (on_delete=SET_NULL).
    category.delete()
