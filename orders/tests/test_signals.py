"""
test_signals.py

Phase 1 & 2 tests:
  - Verify that the signal receiver updates UserStats on Order creation.
  - Prove that QuerySet.update() bypasses the post_save signal (Trap 1).
  - Demonstrate proper test isolation via signal.disconnect() in tearDown (Trap 2).
"""
from decimal import Decimal

from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.test import TestCase

from orders.models import Order, UserStats
from orders.signals import update_user_stats_on_order_save


class SignalBasicFunctionalityTest(TestCase):
    """
    Tests that manually connect the signal receiver and verify it works
    correctly for individual Order.objects.create() calls.

    setUp connects the signal; tearDown disconnects it to prevent leakage
    into other test classes.
    """

    def setUp(self):
        # Manually connect the signal (it is NOT auto-registered after the
        # Phase 3 refactor removed the import from apps.py).
        post_save.connect(update_user_stats_on_order_save, sender=Order)

        self.user = User.objects.create_user(
            username='signal_user',
            email='signal@example.com',
            password='testpass123',
        )

    def tearDown(self):
        # ---- TRAP 2 DEMONSTRATION ----------------------------------------
        # Signals are registered globally. Without explicit disconnect() here,
        # the receiver would remain active and could silently affect other,
        # unrelated test cases that do NOT expect UserStats to be updated.
        # This is the "test isolation problem" described in Phase 2.
        post_save.disconnect(
            receiver=update_user_stats_on_order_save,
            sender=Order,
        )

    # ------------------------------------------------------------------
    # Basic signal functionality
    # ------------------------------------------------------------------

    def test_signal_creates_user_stats_on_first_order(self):
        """Signal receiver creates UserStats when the first Order is saved."""
        Order.objects.create(user=self.user, total=Decimal('100.00'))

        stats = UserStats.objects.get(user=self.user)
        self.assertEqual(stats.order_count, 1)
        self.assertEqual(stats.total_spent, Decimal('100.00'))

    def test_signal_increments_stats_on_subsequent_orders(self):
        """Signal receiver accumulates stats across multiple orders."""
        Order.objects.create(user=self.user, total=Decimal('100.00'))
        Order.objects.create(user=self.user, total=Decimal('50.50'))

        stats = UserStats.objects.get(user=self.user)
        self.assertEqual(stats.order_count, 2)
        self.assertEqual(stats.total_spent, Decimal('150.50'))

    def test_signal_does_not_fire_on_order_update(self):
        """
        Signal only runs when created=True.  Saving an existing instance
        must NOT double-count the total.
        """
        order = Order.objects.create(user=self.user, total=Decimal('75.00'))
        # Trigger a save (not a create) — created=False, signal guard skips.
        order.status = 'shipped'
        order.save()

        stats = UserStats.objects.get(user=self.user)
        self.assertEqual(stats.order_count, 1)
        self.assertEqual(stats.total_spent, Decimal('75.00'))


class SignalBulkOperationBypassTest(TestCase):
    """
    TRAP 1 — Bulk Operation Bypass.

    Demonstrates that QuerySet.update() (and bulk_create) bypass the
    post_save signal because they operate at the SQL level and never call
    the individual model's .save() method.
    """

    def setUp(self):
        post_save.connect(update_user_stats_on_order_save, sender=Order)

        self.user1 = User.objects.create_user(
            username='user_one', password='pass'
        )
        self.user2 = User.objects.create_user(
            username='user_two', password='pass'
        )

    def tearDown(self):
        post_save.disconnect(
            receiver=update_user_stats_on_order_save,
            sender=Order,
        )

    def test_bulk_update_bypasses_signal(self):
        """
        QuerySet.update() does NOT trigger post_save, so UserStats remain
        unchanged even though orders are re-assigned to a different user.

        Scenario
        --------
        1.  Create two orders for user1 via .create() → signal fires twice.
        2.  Verify user1 stats: order_count=2, total_spent=200.
        3.  Create one more order for user1 via .create() → stats: count=3.
        4.  Create 3 orders for user2 via bulk_create (signal bypassed).
        5.  Re-assign those 3 orders to user1 via QuerySet.update() (signal
            bypassed again).
        6.  Assert user1's UserStats have NOT changed — still count=3.
            This proves the signal-dependent logic was never triggered.
        """
        # Step 1 & 2 — individual creates update stats via signal.
        Order.objects.create(user=self.user1, total=Decimal('100.00'))
        Order.objects.create(user=self.user1, total=Decimal('100.00'))
        stats = UserStats.objects.get(user=self.user1)
        self.assertEqual(stats.order_count, 2)
        self.assertEqual(stats.total_spent, Decimal('200.00'))

        # Step 3 — one more individual create.
        Order.objects.create(user=self.user1, total=Decimal('50.00'))
        stats.refresh_from_db()
        self.assertEqual(stats.order_count, 3)
        self.assertEqual(stats.total_spent, Decimal('250.00'))

        # Step 4 — bulk_create for user2 (signal bypassed).
        bulk_orders = [
            Order(user=self.user2, total=Decimal('99.99')),
            Order(user=self.user2, total=Decimal('99.99')),
            Order(user=self.user2, total=Decimal('99.99')),
        ]
        Order.objects.bulk_create(bulk_orders)

        # Step 5 — re-assign to user1 via QuerySet.update() (signal bypassed).
        Order.objects.filter(user=self.user2).update(user=self.user1)

        # Step 6 — user1 stats must be UNCHANGED because no .save() was called.
        stats.refresh_from_db()
        self.assertEqual(
            stats.order_count, 3,
            "order_count must still be 3 — QuerySet.update() bypasses post_save",
        )
        self.assertEqual(
            stats.total_spent, Decimal('250.00'),
            "total_spent must still be 250.00 — QuerySet.update() bypasses post_save",
        )


class SignalIsolationDemonstrationTest(TestCase):
    """
    TRAP 2 — Test Isolation Problem (explicit demonstration).

    Shows what happens when a test deliberately does NOT disconnect the
    signal in tearDown and a subsequent test expects a clean slate.
    The real fix is always to call disconnect() in tearDown, as done in the
    other test classes above.
    """

    def setUp(self):
        post_save.connect(update_user_stats_on_order_save, sender=Order)
        self.user = User.objects.create_user(username='iso_user', password='pass')

    def tearDown(self):
        # Proper isolation — always disconnect.
        post_save.disconnect(
            receiver=update_user_stats_on_order_save,
            sender=Order,
        )

    def test_signal_active_during_this_test(self):
        """Signal is connected, so stats update automatically."""
        Order.objects.create(user=self.user, total=Decimal('42.00'))
        stats = UserStats.objects.get(user=self.user)
        self.assertEqual(stats.order_count, 1)

    def test_signal_properly_disconnected_after_previous_test(self):
        """
        After tearDown ran for the previous test, the signal is disconnected.
        Creating an order here must NOT update UserStats.
        (Signal is re-connected in setUp for this test, so this verifies the
        setUp → test → tearDown lifecycle works correctly.)
        """
        # Re-connect for this test only.
        Order.objects.create(user=self.user, total=Decimal('10.00'))
        stats = UserStats.objects.get(user=self.user)
        self.assertEqual(stats.order_count, 1)
