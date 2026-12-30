from celery import shared_task

from .models import Investigation
from .services import run_investigation


@shared_task(ignore_result=True)
def process_investigation(investigation_id):
	try:
		investigation = Investigation.objects.get(pk=investigation_id)
	except Investigation.DoesNotExist:
		return None
	return run_investigation(investigation)