from django.apps import AppConfig


class OrdersConfig(AppConfig):
    name = "orders"
    verbose_name = "Zamówienia"

    def ready(self):
        from . import signals  # noqa: F401
