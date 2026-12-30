from django.db import models


class SystemSetting(models.Model):
	statement_retention_days = models.PositiveIntegerField(default=3650)
	audit_retention_days = models.PositiveIntegerField(default=3650)
	duplicate_confidence_threshold = models.PositiveSmallIntegerField(default=80)
	fuzzy_name_threshold = models.PositiveSmallIntegerField(default=82)
	mfa_required = models.BooleanField(default=False)
	login_lockout_attempts = models.PositiveSmallIntegerField(default=5)
	updated_at = models.DateTimeField(auto_now=True)

	class Meta:
		verbose_name = "System setting"
		verbose_name_plural = "System settings"

	def save(self, *args, **kwargs):
		self.pk = 1
		return super().save(*args, **kwargs)

	@classmethod
	def get_solo(cls):
		return cls.objects.get_or_create(pk=1)[0]

	def __str__(self):
		return "SACCO Intelligence settings"
