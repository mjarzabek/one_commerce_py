from django.contrib import admin

from .models import Customer, Identity


class IdentityInline(admin.TabularInline):
    model = Identity
    extra = 0


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "email", "phone", "account"]
    search_fields = ["name", "email", "phone"]
    list_filter = ["account"]
    inlines = [IdentityInline]
