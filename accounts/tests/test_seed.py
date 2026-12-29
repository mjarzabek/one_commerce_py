from django.core.management import call_command

from accounts.models import Membership
from orders.models import Order


def test_seed_runs_twice(db):
    call_command("seed", verbosity=0)
    member = Membership.objects.get(user__email_address="magazyn@example.com")
    assert member.user.check_password("password123")
    assert (member.allowed_sections, len(member.allowed_status_ids)) == (["orders", "inventory"], 2)
    orders = Order.objects.count()
    call_command("seed", verbosity=0)
    assert Order.objects.count() == orders
