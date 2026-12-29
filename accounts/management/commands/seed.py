"""Dane demonstracyjne: `uv run manage.py seed` (Rails: db/seeds.rb).

  one@example.com      - pakiet ONE (wszystkie moduły)
  live@example.com     - tylko Live (okres próbny)
  chat@example.com     - tylko Chat
  magazyn@example.com  - osoba w koncie ONE z ograniczonymi zakładkami
Hasło dla wszystkich: password123
Produkty demo (Sukienka Lena, Sweter Mira, Apaszka) i 40 zamówień demo w kontach ONE i Live.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from accounts import services as accounts
from accounts.models import Membership, User
from inventory import products, stock
from inventory import services as inventory
from inventory.models import Product
from licensing import services as licensing
from orders import demo as orders_demo
from orders.models import Status

PASSWORD = "password123"


def demo_account(email, *, account_name, user_name):
    existing = User.objects.filter(email_address=email).first()
    if existing:
        return accounts.default_account_for(existing)
    return accounts.create_with_owner(
        account_name=account_name, user_name=user_name, email_address=email, password=PASSWORD
    )


def demo_inventory(account):
    """Grupa cenowa „Allegro”, magazyn „Sklep stacjonarny” i trzy produkty ze stanem 8 + 3 sztuki."""
    if Product.objects.filter(account=account).exists():
        return products.find_products(account)
    catalog = inventory.default_catalog(account)
    retail = inventory.default_price_group(account)
    allegro = inventory.create_price_group(account, "Allegro", "PLN")
    shop = inventory.create_warehouse(account, "Sklep stacjonarny")
    catalog.price_groups.add(allegro)
    catalog.warehouses.add(shop)

    def price(cents):
        return {retail.id: cents, allegro.id: int(round(cents * 1.1, -2)) - 1}

    lena = [("S", "5901234560025"), ("M", "5901234560032"), ("L", "5901234560049")]
    products.create_product(
        account,
        {"name": "Sukienka Lena", "sku": "LENA", "ean": "5901234560018"},
        variants=[{"name": n, "sku": f"LENA-{n}", "ean": ean, "prices": price(19_900)} for n, ean in lena],
        catalog=catalog,
    )
    products.create_product(
        account,
        {"name": "Sweter Mira", "sku": "MIRA"},
        variants=[
            {"name": "beżowy", "sku": "MIRA-BEZ", "prices": price(14_900)},
            {"name": "czarny", "sku": "MIRA-CZA", "prices": price(14_900)},
        ],
        catalog=catalog,
    )
    products.create_product(
        account,
        {"name": "Apaszka jedwabna", "sku": "APASZKA", "ean": "5901234560056", "prices": price(5_900)},
        catalog=catalog,
    )
    for product in Product.objects.filter(account=account).sellable():
        stock.receive(account, product.id, 8, reference="Stan początkowy")
        stock.receive(account, product.id, 3, warehouse_id=shop.id, reference="Stan początkowy")
    return products.find_products(account)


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

        for account in (one, live):
            orders_demo.demo_orders(account, demo_inventory(account), source="live")

        # Osoba z ograniczonymi zakładkami i statusami zamówień („W realizacji”, „Wysłane”).
        status_ids = list(
            Status.objects.filter(account=one, name__in=["W realizacji", "Wysłane"]).values_list("id", flat=True)
        )
        if not User.objects.filter(email_address="magazyn@example.com").exists():
            # Bez accounts.add_member: hasło demo jest za proste i nie przeszłoby walidacji.
            Membership.objects.create(
                account=one,
                user=User.objects.create_user("magazyn@example.com", PASSWORD, name="Piotr Magazyn"),
                allowed_sections=["orders", "inventory"],
                allowed_status_ids=status_ids,
            )
        else:
            Membership.objects.filter(
                account=one, user__email_address="magazyn@example.com", allowed_status_ids__isnull=True
            ).update(allowed_status_ids=status_ids)

        self.stdout.write(self.style.SUCCESS(f"Gotowe. Hasło dla kont demo: {PASSWORD}"))
