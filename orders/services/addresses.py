"""Adresy zamówienia (JSON): dostawa, dane do faktury i punkt odbioru."""

# Pola adresów zamówienia (JSON): dostawa, dane do faktury i punkt odbioru (paczkomat, punkt kurierski).
ADDRESS_FIELDS = {
    "shipping": ["name", "company", "street", "postal_code", "city", "country", "phone"],
    "billing": ["name", "company", "nip", "street", "postal_code", "city", "country"],
    "pickup": ["name", "code", "street", "postal_code", "city"],
}

ADDRESS_COLUMNS = {"shipping": "shipping_address", "billing": "billing_address", "pickup": "pickup_point"}


def clean_address(kind, attrs):
    """Tylko znane klucze adresu, bez pustych, wartości jako tekst bez spacji na brzegach."""
    attrs = attrs or {}
    result = {}
    for key in ADDRESS_FIELDS[kind]:
        value = str(attrs.get(key) or "").strip()
        if value:
            result[key] = value
    return result
