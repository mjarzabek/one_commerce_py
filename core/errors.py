"""Błędy formularzy w jednym formacie dla frontendu: 422 + {"errors": {"pole": ["komunikat", ...]}}.

W Railsach robiła to metoda `inertia_errors(record)`. Tutaj:
  - błędy walidacji schematów Ninja (złe typy, brak pola) są zamieniane automatycznie,
  - logika domenowa rzuca `FormError({"email_address": ["Zajęty"]})`.
Zagnieżdżone pola mają klucze z kropkami, np. "variants.0.sku" - tak jak w Inertii.
"""

from ninja.errors import ValidationError


class ActionError(Exception):
    """Akcja niedozwolona w obecnym stanie danych, np. usunięcie magazynu z towarem.

    Frontend pokazuje komunikat jako czerwony toast (w Railsach: `redirect_to …, alert: "…"`).
    Odpowiedź: 409 + {"detail": "…"}.
    """


class FormError(Exception):
    def __init__(self, errors: dict[str, list[str]]):
        self.errors = errors
        super().__init__(errors)


def _field_key(loc):
    # loc z Pydantic wygląda np. tak: ("body", "payload", "variants", 0, "sku") - pomijamy źródło i nazwę parametru.
    parts = list(loc[2:] if len(loc) > 2 and loc[0] in ("body", "form") else loc[1:])
    return ".".join(str(p) for p in parts) or "base"


def register_error_handlers(api):
    @api.exception_handler(ActionError)
    def action_error(request, exc):
        return api.create_response(request, {"detail": str(exc)}, status=409)

    @api.exception_handler(FormError)
    def form_error(request, exc):
        return api.create_response(request, {"errors": exc.errors}, status=422)

    @api.exception_handler(ValidationError)
    def validation_error(request, exc):
        errors = {}
        for error in exc.errors:
            errors.setdefault(_field_key(error.get("loc", ())), []).append(error.get("msg", "Nieprawidłowa wartość"))
        return api.create_response(request, {"errors": errors}, status=422)
