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
| `core/` | auth sesyjny, uprawnienia, format błędów, `TimestampedModel` | `concerns/`, `Current` |
| `accounts/` | User, Account, Membership, ApiToken, logowanie | `accounts.rb`, `SessionsController` |
| `licensing/` | licencje modułów | `licensing.rb`, `ModuleLicense` |
| `inventory/` | magazyny, katalogi, ceny, kategorie, produkty, stany | `inventory.rb`, `app/models/inventory/` |
| `customers/` | klienci i ich tożsamości w kanałach (bez ekranów) | `customers.rb`, `app/models/customers/` |
| `orders/` | zamówienia, pozycje, statusy, pola dodatkowe, lista z filtrami | `orders.rb`, `app/models/orders/`, `app/policies/orders/` |

W `inventory/`: `services.py` (konfiguracja i ustawienia), `products.py` (zapis karty, warianty, ceny, zdjęcia),
`stock.py` (jedyne miejsce zmieniające stany: przyjęcia, rezerwacje, wydania, zwroty), `search.py` (lista z filtrami),
`money.py` (kwoty), `api/settings.py` i `api/products.py` (endpointy). Zdjęcia trafiają do `media/` (`MEDIA_ROOT`).

W `orders/`: `services.py` (tworzenie zamówień, statusy, płatność, adresy, pozycje z rezerwacjami, ustawienia),
`search.py` (lista), `api.py` (panel i ustawienia), `demo.py` (zamówienia do seeda). Osoba widzi tylko zamówienia
w statusach z `Membership.allowed_status_ids` (`services.visible_orders`).
Osoby konta (Ustawienia › Użytkownicy, tylko właściciel): `accounts/services.py` i `accounts/members_api.py`.

Konwencja API: `GET` zwraca dane ekranu, akcje zwracają `{"message": "…"}` (tworzące także `"id"`).
Błąd pola to `422 {"errors": {...}}` (`FormError`), a niedozwolona akcja to `409 {"detail": "…"}` (`ActionError`).
