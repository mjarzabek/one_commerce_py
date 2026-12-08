"""Dane demonstracyjne: `uv run manage.py seed` (Rails: db/seeds.rb).

  one@example.com      - pakiet ONE (wszystkie moduły)
  live@example.com     - tylko Live (okres próbny)
  chat@example.com     - tylko Chat
  magazyn@example.com  - osoba w koncie ONE z ograniczonymi zakładkami
Hasło dla wszystkich: password123
Produkty i zamówienia demo dojdą razem z modułami inventory i orders.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from accounts import services as accounts
from accounts.models import Membership, User
from licensing import services as licensing

PASSWORD = "password123"


def demo_account(email, *, account_name, user_name):
    existing = User.objects.filter(email_address=email).first()
    if existing:
        return accounts.default_account_for(existing)
    return accounts.create_with_owner(
        account_name=account_name, user_name=user_name, email_address=email, password=PASSWORD
    )


class Command(BaseCommand):
    help = "Tworzy konta demonstracyjne"

    @transaction.atomic
    def handle(self, *args, **options):
        one = demo_account("one@example.com", account_name="Butik Demo ONE", user_name="Anna Nowak")
        licensing.grant_bundle(one, "one")

        live = demo_account("live@example.com", account_name="Butik Live", user_name="Kasia Live")
        licensing.grant(live, "live", trial_days=licensing.TRIAL_DAYS)

        chat = demo_account("chat@example.com", account_name="Sklep Chat", user_name="Marek Chat")
        licensing.grant(chat, "chat")

        if not User.objects.filter(email_address="magazyn@example.com").exists():
            user = User.objects.create_user("magazyn@example.com", PASSWORD, name="Paweł Magazyn")
            Membership.objects.create(account=one, user=user, allowed_sections=["orders", "inventory"])

        self.stdout.write(self.style.SUCCESS(f"Gotowe. Hasło dla kont demo: {PASSWORD}"))
