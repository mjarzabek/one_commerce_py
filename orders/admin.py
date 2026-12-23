from django.contrib import admin

from .models import CustomField, Item, Order, Status, StatusChange, StatusGroup


class ItemInline(admin.TabularInline):
    model = Item
    extra = 0


class StatusChangeInline(admin.TabularInline):
    model = StatusChange
    extra = 0
    readonly_fields = ["from_status", "to_status", "user", "note", "created_at"]
    fields = readonly_fields  # pyright: ignore


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ["number", "account", "source", "customer_name", "status", "payment_status", "total_cents"]
    list_filter = ["account", "source", "payment_status"]
    search_fields = ["number", "customer_name", "customer_email"]
    inlines = [ItemInline, StatusChangeInline]


admin.site.register(Status)
admin.site.register(StatusGroup)
admin.site.register(CustomField)
