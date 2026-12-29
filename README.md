# One Commerce (Django Ninja)

Port backendu `one_commerce` (Rails) na Django + Django Ninja. Frontend: React SPA w katalogu `frontend/`.

## Start

```bash
cp .env.example .env              # uzupełnij SECRET_KEY
createdb one_commerce_py_development
uv sync
uv run manage.py migrate
uv run manage.py seed             # konta demo, hasło: password123
uv run manage.py createsuperuser  # opcjonalnie, do /admin/
uv run manage.py runserver
```

- Dokumentacja API (Swagger): http://localhost:8000/api/docs (przy `DEBUG=false` tylko dla osób z dostępem do `/admin/`)
- Panel admina: http://localhost:8000/admin/

## Frontend (React)

W drugim terminalu:

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173 (logowanie: one@example.com / password123)
npm run check      # sprawdzenie typów TypeScript
npm run api:types  # typy z OpenAPI → src/lib/api-schema.d.ts (po każdej zmianie schematów w backendzie)
```

Vite przekazuje `/api` i `/admin` do Django na :8000, więc oba serwery muszą działać.

Najważniejsze pliki:

| Plik | Rola |
|---|---|
| `src/router.tsx` | mapa ekranów |
| `src/lib/api.ts` | `api.get/post/...`, CSRF, błędy 422 |
| `src/lib/api-schema.d.ts` | typy z OpenAPI (generowane) |
| `src/lib/session.ts` | `useShared()`, logowanie, wylogowanie |
| `src/lib/page-data.tsx` | `withPageData(path, Page)` - dane ekranu z API |
| `src/lib/actions.ts` | `useAction()` - akcja, toast, błędy pól, odświeżenie danych |
| `src/components/guards.tsx` | dostęp: logowanie, moduły, zakładki |

## Testy i lint

```bash
uv run pytest
uv run ruff check . && uv run ruff format .
```

## Struktura

| Katalog | Zawartość | Odpowiednik w Railsach |
|---|---|---|
| `config/` | settings, urls, `api.py` (NinjaAPI) | `config/`, `routes.rb` |
| `core/` | kwoty, nazwy, format błędów, `TimestampedModel`; nie importuje aplikacji | `concerns/` |
| `panel/` | dostęp do panelu: auth sesyjny i uprawnienia | `Current`, `require_authentication` |
| `accounts/` | User, Account, Membership, ApiToken, logowanie | `accounts.rb`, `SessionsController` |
| `licensing/` | licencje modułów | `licensing.rb`, `ModuleLicense` |
| `inventory/` | magazyny, katalogi, ceny, kategorie, produkty, stany | `inventory.rb`, `app/models/inventory/` |
| `customers/` | klienci i ich tożsamości w kanałach (bez ekranów) | `customers.rb`, `app/models/customers/` |
| `orders/` | zamówienia, pozycje, statusy, pola dodatkowe, lista z filtrami | `orders.rb`, `app/models/orders/`, `app/policies/orders/` |

`orders/` i `inventory/` mają ten sam układ:

- `api/` - endpointy, tylko HTTP, plik na temat (zamówienia, pozycje, produkty, warianty, zdjęcia, ustawienia…),
- `schemas/` - schematy wejścia i wyjścia oraz parametry list; tu są typy, limity i komunikaty błędów pól,
- `selectors` - odczyt. W `orders/` widoczność zamówień (`visible_orders` - tylko statusy
  z `Membership.allowed_status_ids`), lista, karta. W `inventory/` pakiet: `config.py` (magazyny, katalogi, grupy
  cenowe), `product_list.py`, `product_card.py`, `settings.py`, `sellable.py` (migawki produktów dla zamówień),
- `services/` - zapis, plik na temat, z eksportem w `__init__.py`,
- `inventory/stock.py` - jedyne miejsce zmieniające stany: przyjęcia, rezerwacje, wydania, zwroty,
- `orders/demo.py` - zamówienia do seeda.

Zdjęcia trafiają do `media/` (`MEDIA_ROOT`).

Nowe konto dostaje domyślne statusy, magazyn, katalog i grupę cenową od razu przy utworzeniu (`signals.py` →
`services.create_defaults`); kontom sprzed tej zmiany uzupełniają je migracje.

Osoby konta (Ustawienia › Użytkownicy, tylko właściciel): `accounts/services.py` i `accounts/members_api.py`.

Konwencja API: każdy endpoint ma `response=`, pola są w snake_case, a kwoty to tekst z kropką
w obie strony (`"99.90"`, `core/money.py`; w bazie i serwisach - grosze). Na ekranie też kropka: `1 299.90 PLN`.
`PATCH` zmienia tylko przesłane pola (`exclude_unset`), a null czyści pole, które może być puste.
Akcje zwracają zmieniony zasób, usunięcie `204`. Nazwy wartości, komunikaty i adresy ekranów należą do frontendu.
Błąd pola to `422 {"errors": {...}}` (`FormError`), a niedozwolona akcja to `409 {"detail": "…"}` (`ActionError`).
