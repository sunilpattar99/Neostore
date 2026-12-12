import os

from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'neostore.settings')

app = Celery('neostore')
# Read every CELERY_* setting from Django's settings.py
app.config_from_object('django.conf:settings', namespace='CELERY')
# Find tasks.py in every installed app
app.autodiscover_tasks()