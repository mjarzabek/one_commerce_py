"""Domyślne statusy dla kont sprzed sygnału `orders.signals` (wcześniej powstawały przy pierwszym wejściu do panelu)."""

from django.db import migrations

GROUPS = ["Do realizacji", "Zakończone"]
STATUSES = [
    ("Nowe", "blue", "Do realizacji"),
    ("Potwierdzone", "violet", "Do realizacji"),
    ("W realizacji", "amber", "Do realizacji"),
    ("Wysłane", "sky", "Zakończone"),
    ("Dostarczone", "green", "Zakończone"),
    ("Anulowane", "red", None),
    ("Zwrócone", "gray", None),
]


def create_defaults(apps, schema_editor):
    Account = apps.get_model("accounts", "Account")
    Status = apps.get_model("orders", "Status")
    StatusGroup = apps.get_model("orders", "StatusGroup")
    for account in Account.objects.all():
        statuses = Status.objects.filter(account=account)
        if statuses.filter(default=True).exists():
            continue
        first = statuses.order_by("position", "id").first()
        if first:
            Status.objects.filter(pk=first.pk).update(default=True)
            continue
        groups = {
            name: StatusGroup.objects.get_or_create(account=account, name=name, defaults={"position": i})[0]
            for i, name in enumerate(GROUPS)
        }
        for index, (name, color, group) in enumerate(STATUSES):
            Status.objects.create(
                account=account,
                name=name,
                color=color,
                status_group=groups.get(group),
                position=index,
                default=index == 0,
            )


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial"), ("orders", "0001_initial")]
    operations = [migrations.RunPython(create_defaults, migrations.RunPython.noop)]
