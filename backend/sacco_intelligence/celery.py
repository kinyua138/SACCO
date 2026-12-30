import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sacco_intelligence.settings")

app = Celery("sacco_intelligence")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()