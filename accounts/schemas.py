from ninja import Schema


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
