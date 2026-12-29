"""Źródła zamówień (live / ecommerce / manual): magazyn i rezerwacje."""

from core.errors import FormError

from ..models import SourceSetting


def update_source_setting(account, source, *, enabled=None, warehouse=None):
    if source not in SourceSetting.SOURCES:
        raise FormError({"source": ["Nieznane źródło zamówień"]})
    setting, _ = SourceSetting.objects.get_or_create(account=account, source=source)
    if enabled is not None:
        setting.enabled = enabled
    if warehouse is not None:
        setting.warehouse = warehouse
    setting.save()
    return setting
