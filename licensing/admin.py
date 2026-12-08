from django.contrib import admin

from .models import ModuleLicense


@admin.register(ModuleLicense)
class ModuleLicenseAdmin(admin.ModelAdmin):
    list_display = ["account", "module_key", "status", "plan", "trial_ends_at"]
    list_filter = ["module_key", "status"]
