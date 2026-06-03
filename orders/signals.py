"""
Phase 1: Signal-based implementation.

NOTE: After the Phase 3 refactor, this signal is NO LONGER registered in
orders/apps.py. It is kept here so that the test suite (test_signals.py) can
manually connect/disconnect it to demonstrate signal behaviour and isolation.
"""
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Order, UserStats


@receiver(post_save, sender=Order)
def update_user_stats_on_order_save(sender, instance, created, **kwargs):
    """
    Update UserStats whenever a new Order is created.

    This receiver demonstrates the signal-based approach and its pitfalls:
    - It is bypassed by QuerySet.update() and bulk_create().
    - It requires careful teardown in tests to avoid cross-test contamination.
    """
    if created:
        user = instance.user
        stats, _ = UserStats.objects.get_or_create(user=user)
        stats.order_count += 1
        stats.total_spent += instance.total
        stats.save()
