"""Nowe konto dostaje magazyn, katalog i grupę cenową, skądkolwiek powstało (rejestracja, admin, seed)."""

from django.db.models.signals import post_save
from django.dispatch import receiver

from accounts.models import Account

from . import services


@receiver(post_save, sender=Account)
def create_account_defaults(sender, instance, created, raw, **kwargs):
    if created and not raw:
        services.create_defaults(instance)
