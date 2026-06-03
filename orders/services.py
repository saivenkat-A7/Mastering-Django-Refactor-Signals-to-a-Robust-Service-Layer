"""
Phase 3: Service Layer.

This module replaces the signal-based approach with explicit, testable,
and transactionally safe business logic functions.
"""
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import F

from .models import Order, UserStats


def create_order(user: User, total: float) -> Order:
    """
    Create an order and atomically update the user's aggregate statistics.

    This is the single, controlled entry point for the "create order" business
    process.  Wrapping both writes in transaction.atomic() guarantees that the
    database is never left in a partially-updated state: if the UserStats write
    fails, the Order insert is rolled back automatically.

    Advantages over the signal-based approach:
    - Explicit: callers know exactly what side-effects occur.
    - Testable: no global signal state to manage between tests.
    - Transactionally safe: all-or-nothing semantics via atomic().
    - Bulk-friendly: callers can choose to use bulk helpers (see
      benchmark_updates management command) and update stats once.

    Args:
        user:  The User who is placing the order.
        total: The monetary value of the order.

    Returns:
        The newly created Order instance.
    """
    with transaction.atomic():
        order = Order.objects.create(user=user, total=total)

        stats, _ = UserStats.objects.get_or_create(user=user)
        stats.order_count += 1
        stats.total_spent += Decimal(str(total))
        stats.save()

    return order


def bulk_create_orders_optimized(user: User, totals: list) -> list:
    """
    Create many orders for a user and update stats with a single DB hit.

    Uses bulk_create() for the inserts and a single UPDATE with F() expressions
    for the stats — the optimized pattern benchmarked in benchmark_updates.

    Args:
        user:   The User who is placing the orders.
        totals: A list of monetary values (float or Decimal).

    Returns:
        The list of created Order instances (without PKs on some DBs; PKs are
        populated on PostgreSQL 9.1+).
    """
    order_objects = [Order(user=user, total=Decimal(str(t))) for t in totals]

    with transaction.atomic():
        created_orders = Order.objects.bulk_create(order_objects)

        total_amount = sum(Decimal(str(t)) for t in totals)
        count = len(totals)

        stats, _ = UserStats.objects.get_or_create(user=user)
        UserStats.objects.filter(user=user).update(
            order_count=F('order_count') + count,
            total_spent=F('total_spent') + total_amount,
        )

    return created_orders
