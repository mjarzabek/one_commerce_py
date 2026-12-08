from django.contrib import admin

from .models import Catalog, Category, PriceGroup, Product, SourceSetting, Warehouse


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ["name", "account", "strict_control", "position"]
    list_filter = ["account"]


@admin.register(PriceGroup)
class PriceGroupAdmin(admin.ModelAdmin):
    list_display = ["name", "account", "currency", "default", "position"]
    list_filter = ["account"]


@admin.register(Catalog)
class CatalogAdmin(admin.ModelAdmin):
    list_display = ["name", "account", "position"]
    list_filter = ["account"]


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "account", "catalog", "parent", "source"]
    list_filter = ["account", "source"]


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "sku", "account", "catalog", "parent", "status"]
    list_filter = ["account", "status"]
    search_fields = ["name", "sku", "ean"]


@admin.register(SourceSetting)
class SourceSettingAdmin(admin.ModelAdmin):
    list_display = ["account", "source", "enabled", "warehouse"]
