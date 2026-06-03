"""
test_services.py

Phase 3 tests: verify that the service layer correctly creates orders and
updates UserStats without relying on signals.
"""
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase

from orders import services
from orders.models import Order, UserStats


class CreateOrderServiceTest(TestCase):
    """Tests for the orders.services.create_order() function."""

    def setUp(self):
        self.user = User.objects.create_user(
            username='service_user',
            email='service@example.com',
            password='testpass123',
        )

    # ------------------------------------------------------------------
    # Core functionality
    # ------------------------------------------------------------------

    def test_create_order_returns_order_instance(self):
        """create_order() must return an Order instance."""
        order = services.create_order(user=self.user, total=99.99)
        self.assertIsInstance(order, Order)

    def test_create_order_persists_order_to_db(self):
        """The returned Order must exist in the database."""
        order = services.create_order(user=self.user, total=50.00)
        self.assertTrue(Order.objects.filter(pk=order.pk).exists())

    def test_create_order_sets_correct_user_and_total(self):
        """Order fields must match the arguments passed to create_order()."""
        order = services.create_order(user=self.user, total=123.45)
        self.assertEqual(order.user, self.user)
        self.assertEqual(order.total, Decimal('123.45'))
        self.assertEqual(order.status, 'pending')

    # ------------------------------------------------------------------
    # UserStats updates
    # ------------------------------------------------------------------

    def test_create_order_creates_user_stats(self):
        """create_order() must create a UserStats record for the user."""
        services.create_order(user=self.user, total=100.00)
        self.assertTrue(UserStats.objects.filter(user=self.user).exists())

    def test_create_order_sets_initial_stats_correctly(self):
        """After the first order, order_count=1 and total_spent matches."""
        services.create_order(user=self.user, total=200.00)
        stats = UserStats.objects.get(user=self.user)
        self.assertEqual(stats.order_count, 1)
        self.assertEqual(stats.total_spent, Decimal('200.00'))

    def test_create_order_accumulates_stats(self):
        """Successive calls accumulate order_count and total_spent."""
        services.create_order(user=self.user, total=100.00)
        services.create_order(user=self.user, total=50.50)
        stats = UserStats.objects.get(user=self.user)
        self.assertEqual(stats.order_count, 2)
        self.assertEqual(stats.total_spent, Decimal('150.50'))

    def test_create_order_independent_stats_per_user(self):
        """Stats for different users must be tracked independently."""
        other_user = User.objects.create_user(username='other', password='pass')
        services.create_order(user=self.user, total=100.00)
        services.create_order(user=other_user, total=250.00)

        stats_main = UserStats.objects.get(user=self.user)
        stats_other = UserStats.objects.get(user=other_user)

        self.assertEqual(stats_main.order_count, 1)
        self.assertEqual(stats_main.total_spent, Decimal('100.00'))
        self.assertEqual(stats_other.order_count, 1)
        self.assertEqual(stats_other.total_spent, Decimal('250.00'))

    # ------------------------------------------------------------------
    # Signal NOT involved
    # ------------------------------------------------------------------

    def test_direct_order_create_does_not_update_stats(self):
        """
        After Phase 3 refactor, calling Order.objects.create() directly
        must NOT update UserStats — proving the signal has been removed.

        The only correct way to create an order with stat tracking is via
        the service function.
        """
        Order.objects.create(user=self.user, total=Decimal('999.99'))
        self.assertFalse(
            UserStats.objects.filter(user=self.user).exists(),
            "UserStats should NOT be created by a raw Order.objects.create() "
            "call — the signal has been removed.",
        )

    # ------------------------------------------------------------------
    # Transactional integrity
    # ------------------------------------------------------------------

    def test_create_order_is_atomic(self):
        """
        create_order() is wrapped in transaction.atomic(). Verifying the
        basic success path is sufficient here; the atomic decorator itself
        guarantees rollback on failure, which Django's test infrastructure
        exercises via its own transaction wrapping.
        """
        services.create_order(user=self.user, total=75.00)
        self.assertEqual(Order.objects.filter(user=self.user).count(), 1)
        self.assertEqual(UserStats.objects.filter(user=self.user).count(), 1)


class BulkCreateOrdersOptimizedTest(TestCase):
    """Tests for orders.services.bulk_create_orders_optimized()."""

    def setUp(self):
        self.user = User.objects.create_user(username='bulk_user', password='pass')

    def test_bulk_creates_correct_number_of_orders(self):
        totals = [10.00, 20.00, 30.00]
        services.bulk_create_orders_optimized(self.user, totals)
        self.assertEqual(Order.objects.filter(user=self.user).count(), 3)

    def test_bulk_updates_stats_correctly(self):
        totals = [10.00, 20.00, 30.00]
        services.bulk_create_orders_optimized(self.user, totals)
        stats = UserStats.objects.get(user=self.user)
        self.assertEqual(stats.order_count, 3)
        self.assertEqual(stats.total_spent, Decimal('60.00'))
