from typing import Annotated, Literal

from ninja import Field, Schema

from core.schemas import error_message
from orders.schemas.orders import StatusTreeOut

from .models import Section

Module = Literal["live", "multichannel", "chat"]


class LoginIn(Schema):
    email_address: str
    password: str


class CsrfOut(Schema):
    csrf_token: str


class AppOut(Schema):
    name: str


class UserOut(Schema):
    id: int
    name: str
    email_address: str
    initials: str


class AuthOut(Schema):
    user: UserOut


class AccountOut(Schema):
    id: int
    name: str


class ModulesOut(Schema):
    enabled: list[Module]
    orders_panel: bool
    bundle: Literal["one"] | None


class PermissionsOut(Schema):
    owner: bool
    sections: list[Section]


class MeOut(Schema):
    """Dane zalogowanego użytkownika, potrzebne na każdym ekranie panelu."""

    app: AppOut
    auth: AuthOut
    account: AccountOut | None
    modules: ModulesOut
    permissions: PermissionsOut


# --- Osoby konta --------------------------------------------------------------------------------


AllowedSections = Annotated[list[Section], error_message("Zawierają nieznaną zakładkę")]


class MemberCreateIn(Schema):
    """`all_*`: true - bez ograniczeń, false - tylko zaznaczone. Wymagane, żeby pełny dostęp był zawsze świadomy."""

    name: str = ""
    email_address: str = ""
    password: str = ""
    all_sections: bool
    allowed_sections: AllowedSections = []
    all_statuses: bool
    allowed_status_ids: list[int] = []


class MemberUpdateIn(Schema):
    """Tylko zmieniane pola. Sama lista `allowed_*` ogranicza dostęp do zaznaczonych; puste hasło - bez zmiany.
    Pole można pominąć, ale nie wysłać null - stąd typy bez `| None`."""

    name: str = Field(None)  # pyright: ignore[reportAssignmentType]
    email_address: str = Field(None)  # pyright: ignore[reportAssignmentType]
    password: str = ""
    all_sections: bool = Field(None)  # pyright: ignore[reportAssignmentType]
    allowed_sections: AllowedSections = Field(None)  # pyright: ignore[reportAssignmentType]
    all_statuses: bool = Field(None)  # pyright: ignore[reportAssignmentType]
    allowed_status_ids: list[int] = Field(None)  # pyright: ignore[reportAssignmentType]


class MemberOut(Schema):
    """`allowed_*` = null - bez ograniczeń."""

    id: int
    name: str
    email_address: str
    initials: str
    role: Literal["owner", "member"]
    self: bool
    allowed_sections: list[Section] | None
    allowed_status_ids: list[int] | None


class MembersOut(Schema):
    members: list[MemberOut]
    status_tree: StatusTreeOut
