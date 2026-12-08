from django.db import models


class TimestampedModel(models.Model):
    """Odpowiednik `t.timestamps` z migracji Rails: created_at / updated_at ustawiane automatycznie."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
