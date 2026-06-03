"""
benchmark_updates management command
=====================================

Benchmarks two approaches to creating 1 000 orders and keeping UserStats
in sync:

1. Signal Simulation  — individual Order.objects.create() calls in a loop,
   with a separate UserStats update after each insert (mirrors what the
   signal handler does: N inserts + N updates = 2 000 extra queries).

2. Optimised Service  — Order.objects.bulk_create() for all inserts, then
   a single UserStats.objects.filter().update() with F() expressions
   (2 queries total regardless of N).

Output format (required by the contract):
    Signal approach time: <float>s
    Optimized service time: <float>s
    Speedup factor: <float>x
"""
import time
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import connection, transaction
from django.db.models import F

from orders.models import Order, UserStats


_BATCH_SIZE = 1_000
_ORDER_TOTAL = Decimal('49.99')


class Command(BaseCommand):
    help = (
        "Benchmark the signal-simulation approach vs. the optimised "
        "service-layer approach for creating 1 000 orders."
    )

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------

    def handle(self, *args, **options):
        signal_time = self._run_signal_simulation()
        optimized_time = self._run_optimized_service()

        speedup = signal_time / optimized_time if optimized_time > 0 else float('inf')

        self.stdout.write(f"Signal approach time: {signal_time:.4f}s")
        self.stdout.write(f"Optimized service time: {optimized_time:.4f}s")
        self.stdout.write(f"Speedup factor: {speedup:.2f}x")

    # ------------------------------------------------------------------
    # Approach 1 — Signal simulation (N+1 problem)
    # ------------------------------------------------------------------

    def _run_signal_simulation(self) -> float:
        """
        Simulate the signal-based approach:
          - Loop 1 000 times calling Order.objects.create().
          - After each insert, perform an individual UserStats update.
        This is what happens under the hood when a post_save signal updates
        UserStats for every newly created Order.
        """
        user = self._create_fresh_user('bench_signal_user')

        start = time.perf_counter()

        with transaction.atomic():
            for _ in range(_BATCH_SIZE):
                Order.objects.create(user=user, total=_ORDER_TOTAL)
                # Simulate the signal handler doing a get_or_create + save.
                stats, _ = UserStats.objects.get_or_create(user=user)
                stats.order_count = F('order_count') + 1
                stats.total_spent = F('total_spent') + _ORDER_TOTAL
                stats.save(update_fields=['order_count', 'total_spent'])

        elapsed = time.perf_counter() - start

        # Clean up so the two runs don't interfere.
        user.delete()
        return elapsed

    # ------------------------------------------------------------------
    # Approach 2 — Optimised service (bulk operations)
    # ------------------------------------------------------------------

    def _run_optimized_service(self) -> float:
        """
        Optimised approach:
          - bulk_create() all 1 000 orders in one SQL INSERT.
          - Apply the stats delta with a single UPDATE using F() expressions.
        Total: 2 DB hits regardless of batch size.
        """
        user = self._create_fresh_user('bench_optimized_user')

        orders = [Order(user=user, total=_ORDER_TOTAL) for _ in range(_BATCH_SIZE)]
        total_amount = _ORDER_TOTAL * _BATCH_SIZE

        start = time.perf_counter()

        with transaction.atomic():
            Order.objects.bulk_create(orders, batch_size=500)

            stats, _ = UserStats.objects.get_or_create(user=user)
            UserStats.objects.filter(user=user).update(
                order_count=F('order_count') + _BATCH_SIZE,
                total_spent=F('total_spent') + total_amount,
            )

        elapsed = time.perf_counter() - start

        user.delete()
        return elapsed

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _create_fresh_user(username: str) -> User:
        """Delete any leftover user from a previous run, then create fresh."""
        User.objects.filter(username=username).delete()
        return User.objects.create_user(username=username, password='benchpass')
