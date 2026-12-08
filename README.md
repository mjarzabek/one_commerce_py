# One Commerce (Django Ninja)

Port backendu `one_commerce` (Rails) na Django + Django Ninja. Frontend: React SPA (katalog `frontend/`, w przygotowaniu).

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
