from typing import Literal

from ninja import Schema

from orders.schemas.orders import StatusTreeOut


class LoginIn(Schema):
    email_address: str
    password: str


class CsrfOut(Schema):
    csrfToken: str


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
    enabled: list[str]
    ordersPanel: bool
    bundle: str | None


class PermissionsOut(Schema):
    owner: bool
    sections: list[str]


class MeOut(Schema):
    """To, co w Railsach trafiało do każdej strony przez `inertia_share`."""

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
    allowed_sections: list[str] | None
    allowed_status_ids: list[int] | None


class SectionOut(Schema):
    key: str
    label: str


class MembersOut(Schema):
    members: list[MemberOut]
    sections: list[SectionOut]
    statusTree: StatusTreeOut
