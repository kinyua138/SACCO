from django.conf import settings
from django.db import models


class AuditEvent(models.Model):
	user = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name="audit_events",
	)
	actor_label = models.CharField(max_length=160, blank=True)
	action = models.CharField(max_length=80, db_index=True)
	target_type = models.CharField(max_length=120, blank=True)
	target_id = models.CharField(max_length=80, blank=True)
	remote_address = models.GenericIPAddressField(null=True, blank=True)
	user_agent = models.CharField(max_length=255, blank=True)
	details = models.JSONField(default=dict, blank=True)
	created_at = models.DateTimeField(auto_now_add=True, db_index=True)

	class Meta:
		ordering = ["-created_at", "-pk"]

	def __str__(self):
		return f"{self.action} by {self.actor_label or 'unknown user'}"
