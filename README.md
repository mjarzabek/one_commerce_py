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

- Dokumentacja API (Swagger): http://localhost:8000/api/docs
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

| Plik | Rola | Odpowiednik w Railsach (Inertia) |
|---|---|---|
| `src/router.tsx` | mapa ekranów | `config/routes/*.rb` + `render inertia:` |
| `src/lib/api.ts` | `api.get/post/...`, CSRF, błędy 422 | `router.post`, `useForm` |
| `src/lib/session.ts` | `useShared()`, logowanie, wylogowanie | `usePage().props` (`inertia_share`) |
| `src/lib/page-data.tsx` | `withPageData(path, Page)` - dane ekranu z API | propsy z `render inertia:` |
| `src/lib/actions.ts` | `useAction()` - akcja + toast + odświeżenie danych | `router.patch`, `useForm`, flash `notice`/`alert` |
| `src/components/guards.tsx` | dostęp: logowanie, moduły, zakładki | `require_authentication`, `requires_module`, `requires_section` |
| `src/components/link.tsx`, `head.tsx` | `Link href`, `Head title` | `@inertiajs/react` |
| `src/lib/inertia.ts` | `router` i `useForm` o API Inertii (mutacje przez API, `redirect` po sukcesie) | `@inertiajs/react` |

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

W `inventory/`: `services.py` (konfiguracja i ustawienia), `products.py` (zapis karty, warianty, ceny, zdjęcia),
`stock.py` (jedyne miejsce zmieniające stany: przyjęcia, rezerwacje, wydania, zwroty), `search.py` (filtry i sortowanie listy),
`selectors/` (odczyt: dane listy i kart), `schemas/` (wejście i wyjście), `money.py` (kwoty), `api/` (endpointy: produkty,
warianty, zdjęcia, rezerwacje, ustawienia). Zdjęcia trafiają do `media/` (`MEDIA_ROOT`).

W `orders/` (wzorzec, do którego dojdą pozostałe aplikacje):

- `api/` - endpointy, tylko HTTP: `orders.py` (lista i karta), `items.py` (pozycje), `settings.py` (ustawienia),
- `schemas/` - schematy wejścia i wyjścia oraz parametry listy,
- `selectors.py` - odczyt: widoczność (`visible_orders` - tylko statusy z `Membership.allowed_status_ids`), lista, karta,
- `services/` - zapis, plik na temat: tworzenie zamówień, statusy, płatność i dostawa, adresy, pozycje, pola dodatkowe,
- `demo.py` - zamówienia do seeda.

Nowe konto dostaje domyślne statusy, magazyn, katalog i grupę cenową od razu przy utworzeniu (`signals.py` →
`services.create_defaults`); kontom sprzed tej zmiany uzupełniają je migracje.

Osoby konta (Ustawienia › Użytkownicy, tylko właściciel): `accounts/services.py` i `accounts/members_api.py`.

Konwencja API (lista i karta zamówienia): każdy endpoint ma `response=`, kwoty to tekst z kropką
w obie strony (`"99.90"`, `core/money.py`; w bazie i serwisach - grosze). Na ekranie też kropka: `1 299.90 PLN`.
Słowniki mają osobne endpointy, a akcje zwracają zmieniony zasób. Nazwy, komunikaty i adresy ekranów należą do frontendu.
Starsza konwencja (`inventory`, `accounts`, ustawienia zamówień): `GET` zwraca dane ekranu, akcje `{"message": "…"}`.
Błąd pola to `422 {"errors": {...}}` (`FormError`), a niedozwolona akcja to `409 {"detail": "…"}` (`ActionError`).
