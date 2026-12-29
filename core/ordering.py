"""Kolejność rekordów ustawiana przeciąganiem (statusy, grupy, magazyny, katalogi…)."""

from django.db.models import Max


def next_position(queryset):
    """Pozycja na końcu. Liczba rekordów nie wystarczy - po usunięciu któregoś pozycje by się powtarzały."""
    last = queryset.aggregate(m=Max("position"))["m"]
    return 0 if last is None else last + 1


def apply_order(queryset, ids, *, start=0, **attrs):
    """Kolejność po przeciągnięciu: `ids` w nowej kolejności (rekordy spoza `queryset` są pomijane). `attrs` -
    dodatkowe kolumny (np. grupa statusu). Pozycje od `start`; zwraca następną wolną."""
    records = {r.id: r for r in queryset.filter(pk__in=ids or [])}
    position = start
    for record_id in dict.fromkeys(int(i) for i in ids or []):
        record = records.get(record_id)
        if record is None:
            continue
        changes = {"position": position, **attrs}
        if any(getattr(record, k) != v for k, v in changes.items()):
            queryset.filter(pk=record.pk).update(**changes)
        position += 1
    return position
