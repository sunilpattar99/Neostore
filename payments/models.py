from django.db import models

# Create your models here.

class Payment(models.Model):
    class Status(models.TextChoices):
        CREATED = 'CREATED', 'Awaiting payment'
        SUCCESS = 'SUCCESS', 'Successful'
        FAILED = 'FAILED', 'Failed'
        REFUND_REQUIRED = 'REFUND_REQUIRED', 'Refund required'

    class Method(models.TextChoices):
        CARD = 'CARD', 'Credit/Debit card'
        UPI = 'UPI', 'UPI'
        NETBANKING = 'NETBANKING', 'Net banking'
        WALLET = 'WALLET', 'Wallet'

    # One order can have several attempts (a failed card, then a UPI retry)
    order = models.ForeignKey('orders.Order', on_delete=models.PROTECT, related_name='payments')
    method = models.CharField(max_length=12, choices=Method.choices)
    provider = models.CharField(max_length=20, default='mock')
    provider_reference = models.CharField(max_length=64, unique=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default='INR')
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.CREATED)
    failure_reason = models.CharField(max_length=255, blank=True)
    receipt_number = models.CharField(max_length=30, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['order', 'status'])]

    def __str__(self):
        return f"{self.provider_reference} ({self.status})"


class WebhookEvent(models.Model):
    """Every processed gateway event. The unique event_id gives us idempotency."""
    event_id = models.CharField(max_length=100, unique=True)
    event_type = models.CharField(max_length=50)
    payload = models.JSONField()
    received_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.event_type} {self.event_id}"