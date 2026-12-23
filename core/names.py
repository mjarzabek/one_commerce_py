"""Rekordy z unikalną nazwą w koncie (magazyny, katalogi, statusy, pola dodatkowe…)."""

from django.db import IntegrityError, transaction

from .errors import FormError

NAME_REQUIRED = "Podaj nazwę"
NAME_TAKEN = "Ta nazwa jest już zajęta"


def clean_name(value):
    """Nazwa bez zbędnych spacji; pusta - błąd pola."""
    name = " ".join((value or "").split())
    if not name:
        raise FormError({"name": [NAME_REQUIRED]})
    return name


def save_unique(instance):
    """Zapis z zamianą naruszenia unikalności nazwy (w bazie) na błąd pola."""
    try:
        with transaction.atomic():
            instance.save()
    except IntegrityError as error:
        raise FormError({"name": [NAME_TAKEN]}) from error
    return instance
