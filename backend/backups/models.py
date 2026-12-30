from django.conf import settings
from django.db import models


class BackupRecord(models.Model):
	class Status(models.TextChoices):
		RUNNING = "running", "Running"
		COMPLETED = "completed", "Completed"
		FAILED = "failed", "Failed"

	kind = models.CharField(max_length=40, default="database_and_media")
	status = models.CharField(max_length=16, choices=Status.choices, default=Status.RUNNING)
	filename = models.CharField(max_length=255, blank=True)
	archive_path = models.CharField(max_length=500, blank=True)
	sha256 = models.CharField(max_length=64, blank=True)
	byte_size = models.PositiveBigIntegerField(default=0)
	error = models.TextField(blank=True)
	created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
	started_at = models.DateTimeField(auto_now_add=True)
	completed_at = models.DateTimeField(null=True, blank=True)

	class Meta:
		ordering = ["-started_at", "-pk"]

	def __str__(self):
		return self.filename or f"Backup {self.pk}"
