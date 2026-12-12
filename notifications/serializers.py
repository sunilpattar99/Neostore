from rest_framework import serializers

from .models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ['id', 'event_type', 'channel', 'subject', 'body',
                  'status', 'created_at', 'sent_at']
        read_only_fields = fields