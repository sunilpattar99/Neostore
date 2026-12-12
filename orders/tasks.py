from celery import shared_task

from .services import expire_unpaid_orders


@shared_task(name='orders.expire_unpaid_orders')
def expire_unpaid_orders_task():
    """Runs every minute from Celery beat. Overlapping runs are safe: each order is
    re-checked under a row lock before it is cancelled."""
    return expire_unpaid_orders()