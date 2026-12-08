from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import Account, ApiToken, Membership, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ["email_address"]
    list_display = ["email_address", "name", "is_staff", "date_joined"]
    search_fields = ["email_address", "name"]
    fieldsets = [
        (None, {"fields": ["email_address", "password"]}),
        ("Dane", {"fields": ["name"]}),
        ("Uprawnienia admina", {"fields": ["is_active", "is_staff", "is_superuser", "groups", "user_permissions"]}),
        ("Daty", {"fields": ["last_login", "date_joined"]}),
    ]
    add_fieldsets = [(None, {"classes": ["wide"], "fields": ["email_address", "name", "password1", "password2"]})]


class MembershipInline(admin.TabularInline):
    model = Membership
    extra = 0
    autocomplete_fields = ["user"]


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ["name", "created_at"]
    search_fields = ["name"]
    inlines = [MembershipInline]


@admin.register(ApiToken)
class ApiTokenAdmin(admin.ModelAdmin):
    list_display = ["name", "account", "token_hint", "scopes", "last_used_at", "revoked_at"]
    readonly_fields = ["token_digest", "token_hint", "last_used_at"]
