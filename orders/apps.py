from django.apps import AppConfig


class OrdersConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'orders'

    def ready(self):
        # Phase 1: Signal registration.
        # import orders.signals   <-- REMOVED in Phase 3 refactor.
        # The signal receiver still exists in orders/signals.py so that the
        # test suite can manually connect/disconnect it for demonstration
        # purposes (test_signals.py), but it is no longer wired up
        # automatically on app startup.
        pass
