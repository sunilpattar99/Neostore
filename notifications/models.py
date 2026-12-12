from django.db import models

# Create your models here.
from django.conf import settings

class Notification(models.Model):
    """One message to one person. It doubles as the delivery log and the dedupe record."""

    class Channel(models.TextChoices):
        EMAIL = 'EMAIL', 'Email'

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        SENT = 'SENT', 'Sent'
        FAILED = 'FAILED', 'Failed'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications',
    )
    event_type = models.CharField(max_length=50)
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.EMAIL)
    recipient = models.EmailField()          # address at the time of the event
    subject = models.CharField(max_length=200)
    body = models.TextField()

    # "<event type>:<entity id>:<channel>" - one message per event, however many times it is replayed
    dedupe_key = models.CharField(max_length=120, unique=True)

    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', '-created_at']),
            models.Index(fields=['status', 'created_at']),
        ]

    def __str__(self):
        return f"{self.event_type} -> {self.recipient} ({self.status})"