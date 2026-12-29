"""Źródła zamówień (live / ecommerce / manual): magazyn i rezerwacje."""

from ..models import SourceSetting


def update_source_setting(account, source, *, enabled=None, warehouse=None):
    setting, _ = SourceSetting.objects.get_or_create(account=account, source=source)
    if enabled is not None:
        setting.enabled = enabled
    if warehouse is not None:
        setting.warehouse = warehouse
    setting.save()
    return setting
