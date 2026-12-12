from django.contrib import admin

# Register your models here.
from .models import Notification
from .tasks import deliver_notification


@admin.action(description="Retry delivery of selected notifications")
def retry_delivery(modeladmin, request, queryset):
    ids = list(queryset.exclude(status=Notification.Status.SENT).values_list('pk', flat=True))
    for notification_id in ids:
        deliver_notification.delay(notification_id)
    modeladmin.message_user(request, f"Queued {len(ids)} notification(s) for delivery.")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ['id', 'event_type', 'recipient', 'status', 'attempts', 'created_at', 'sent_at']
    list_filter = ['status', 'event_type']
    search_fields = ['recipient', 'subject', 'dedupe_key']
    readonly_fields = [field.name for field in Notification._meta.fields]
    actions = [retry_delivery]

    def has_add_permission(self, request):
        return False