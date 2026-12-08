"""Zamówienia demo do seeda (Rails: db/seeds.rb - demo_orders): Live (z katalogu, z rezerwacjami), marketplace'y
i sklep (pozycje spoza katalogu) oraz ręczne - w różnych statusach, z różnymi płatnościami i adresami,
rozłożone na ostatni miesiąc."""

import random
from datetime import timedelta

from django.utils import timezone

from inventory import stock

from . import services
from .models import CustomField, Order

BUYERS = [
    {
        "channel": "facebook",
        "external_id": "fb-1001",
        "handle": "Anna Kowalska",
        "name": "Anna Kowalska",
        "phone": "+48 600 100 200",
    },
    {"channel": "instagram", "external_id": "ig-2002", "handle": "@ola.moda", "name": "Aleksandra Wiśniewska"},
    {
        "channel": "email",
        "external_id": "jan@example.com",
        "name": "Jan Zieliński",
        "email": "jan@example.com",
        "phone": "+48 501 222 333",
    },
    {
        "channel": "allegro",
        "external_id": "al-3003",
        "handle": "marta_k",
        "name": "Marta Kamińska",
        "email": "marta.k@example.com",
    },
    {
        "channel": "shop",
        "external_id": "shop-4004",
        "name": "Piotr Lewandowski",
        "email": "piotr@example.com",
        "phone": "+48 512 444 555",
    },
    {
        "channel": "allegro",
        "external_id": "al-5005",
        "handle": "ewa.dab",
        "name": "Ewa Dąbrowska",
        "email": "ewa.d@example.com",
    },
    {"channel": "facebook", "external_id": "fb-6006", "handle": "Karolina Wójcik", "name": "Karolina Wójcik"},
    {
        "channel": "shop",
        "external_id": "shop-7007",
        "name": "Tomasz Mazur",
        "email": "tomasz.mazur@example.com",
        "phone": "+48 698 777 888",
    },
]
STREETS = [
    ("Marszałkowska 12/4", "00-590", "Warszawa"),
    ("Piotrkowska 101", "90-425", "Łódź"),
    ("Długa 7", "80-827", "Gdańsk"),
    ("Floriańska 33/2", "31-019", "Kraków"),
    ("Świdnicka 18", "50-068", "Wrocław"),
    ("Półwiejska 5/10", "61-885", "Poznań"),
]
OFFERS = [
    ("ALG-SUK-01", "Sukienka midi w kwiaty", 17_900),
    ("ALG-KOS-02", "Koszula lniana oversize", 12_900),
    ("ALG-SPO-03", "Spodnie szerokie z wiskozy", 15_900),
    ("SHP-TOR-04", "Torebka skórzana", 24_900),
    ("SHP-PAS-05", "Pasek z klamrą", 6_900),
    ("SHP-KOL-06", "Kolczyki pozłacane", 4_900),
]
SHIPPING = [
    ("InPost Paczkomat", 1_499),
    ("Kurier DPD", 1_899),
    ("Kurier DPD - pobranie", 2_499),
    ("Odbiór osobisty", 0),
]
LOCKERS = [
    ("WAW217AP", "Marszałkowska 104", "00-017", "Warszawa"),
    ("LOD05M", "Piotrkowska 200", "90-368", "Łódź"),
    ("GDA121M", "Grunwaldzka 82", "80-244", "Gdańsk"),
    ("KRA01N", "Karmelicka 9", "31-133", "Kraków"),
]
COMPANIES = [("Studio Kamińska sp. z o.o.", "5252812345"), ("Lewandowski Design", "7792345678")]
# Rozkład statusów: większość do realizacji i wysłanych, kilka anulowanych i zwróconych.
STATUS_POOL = (
    ["Nowe"] * 4
    + ["Potwierdzone"] * 2
    + ["W realizacji"] * 3
    + ["Wysłane"] * 3
    + ["Dostarczone"] * 4
    + ["Anulowane", "Zwrócone"]
)


def demo_custom_fields(account):
    """Priorytet (lista), prezent (tak/nie), termin wysyłki (data)."""
    if not CustomField.objects.filter(account=account).exists():
        services.create_custom_field(account, name="Priorytet", kind="select", options=["Normalny", "Pilny"])
        services.create_custom_field(account, name="Pakowanie na prezent", kind="boolean", options=[])
        services.create_custom_field(account, name="Termin wysyłki", kind="date", options=[])
    return list(CustomField.objects.filter(account=account))[:3]


def demo_orders(account, products, *, source="live"):
    services.ensure_setup(account)
    priority, gift, deadline = demo_custom_fields(account)
    rng = random.Random(account.id)
    statuses = {s.name: s for s in services.statuses(account)}
    sellable = [p for p in products if p.price_cents]
    for index in range(40):
        placed_at = timezone.now() - timedelta(hours=sum(rng.randint(10, 20) for _ in range(40 - index)))
        _demo_order(account, index, rng, sellable, statuses, source, placed_at, priority, gift, deadline)


def _demo_order(account, index, rng, sellable, statuses, source, placed_at, priority, gift, deadline):
    external_id = f"demo-{index + 1}"
    buyer = rng.choice(BUYERS)
    street, postal_code, city = rng.choice(STREETS)
    method, price_cents = rng.choice(SHIPPING)
    cod = "pobranie" in method
    locker = rng.choice(LOCKERS) if "Paczkomat" in method else None
    company = rng.choice(COMPANIES) if index % 5 == 0 else None
    order_source = source if index < 12 else ("multichannel" if index < 34 else "manual")
    if order_source == source:
        items = [{"product_id": p.id, "quantity": 1} for p in rng.sample(sellable, rng.randint(1, 2))]
    else:
        items = [
            {"sku": sku, "name": name, "quantity": rng.randint(1, 2), "unit_price_cents": cents}
            for sku, name, cents in rng.sample(OFFERS, rng.randint(1, 3))
        ]
    status = rng.choice(STATUS_POOL)
    paid = not cod and (status != "Nowe" or rng.random() < 0.4)
    if Order.objects.filter(account=account, source=order_source, external_id=external_id).exists():
        return

    try:
        order = services.create_from(
            account,
            source=order_source,
            external_id=external_id,
            customer=buyer,
            items=items,
            source_channel=("Allegro" if buyer["channel"] == "allegro" else "Sklep WWW")
            if order_source == "multichannel"
            else None,
            shipping={"method": method, "price_cents": price_cents},
            shipping_address={
                k: v
                for k, v in {
                    "name": buyer["name"],
                    "street": street,
                    "postal_code": postal_code,
                    "city": city,
                    "country": "PL",
                    "phone": buyer.get("phone"),
                }.items()
                if v
            },
            pickup_point={
                "name": f"Paczkomat {locker[0]}",
                "code": locker[0],
                "street": locker[1],
                "postal_code": locker[2],
                "city": locker[3],
            }
            if locker
            else None,
            billing_address={
                "name": buyer["name"],
                "company": company[0],
                "nip": company[1],
                "street": street,
                "postal_code": postal_code,
                "city": city,
                "country": "PL",
            }
            if company
            else None,
            wants_invoice=company is not None,
            payment_method="cod" if cod else ("transfer" if order_source == "manual" else "online"),
            payment_status="paid" if paid or (cod and status == "Dostarczone") else "unpaid",
            notes="Klientka prosi o dołączenie paragonu." if index % 9 == 0 else None,
            customer_message="Proszę o wysyłkę jeszcze w tym tygodniu, to prezent. Dziękuję!"
            if index % 4 == 1
            else None,
            placed_at=placed_at,
        )
    except stock.InsufficientStock:
        return

    if status != "Nowe":
        services.change_status(order, statuses[status])
    # Kilka wpłat częściowych i nadpłat, żeby było widać wszystkie stany płatności.
    if not cod and index % 8 == 3:
        services.update_payment(order, paid_cents=order.total_cents // 2, payment_method=order.payment_method)
    elif not cod and index % 13 == 5:
        services.update_payment(order, paid_cents=order.total_cents + 1_000, payment_method=order.payment_method)
    services.update_custom_fields(
        order,
        {
            priority.id: "Pilny" if index % 4 == 0 else "Normalny",
            gift.id: index % 7 == 0,
            deadline.id: (placed_at + timedelta(days=2)).date().isoformat(),
        },
    )
