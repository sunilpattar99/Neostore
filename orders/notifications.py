import logging

from django.conf import settings
from django.core.mail import send_mail

from .models import Order

logger = logging.getLogger(__name__)


def send_order_confirmation(order_id):
    """
    Email must never break payment processing, so failures are logged, not raised.
    """
    try:
        order = Order.objects.select_related('user').prefetch_related('items').get(pk=order_id)
        lines = "\n".join(
            f"  {item.quantity} x {item.product_name} @ {item.unit_price} = {item.line_total}"
            for item in order.items.all()
        )
        send_mail(
            subject=f"NeoStore order {order.order_number} confirmed",
            message=(
                f"Hi {order.shipping_name},\n\n"
                f"Thanks for your order. We received your payment.\n\n"
                f"Order number: {order.order_number}\n{lines}\n\n"
                f"Total: INR {order.total_amount}\n"
                f"Delivering to: {order.shipping_address}, {order.city} {order.postal_code}\n"
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[order.user.email],
        )
    except Exception:
        logger.exception("Could not send confirmation email for order %s", order_id)