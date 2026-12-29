from typing import Literal

from ninja import Schema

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


class MemberIn(Schema):
    name: str = ""
    email_address: str = ""
    password: str = ""
    # true - bez ograniczeń (None w bazie), false - tylko zaznaczone.
    all_sections: bool = True
    allowed_sections: list[str] = []
    all_statuses: bool = True
    allowed_status_ids: list[int] = []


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
