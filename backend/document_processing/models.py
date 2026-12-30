import re

from django.core.exceptions import ValidationError
from django.db import models


class TransactionParsingRule(models.Model):
	name = models.CharField(max_length=120, unique=True)
	source_pattern = models.CharField(max_length=255, blank=True)
	header_aliases = models.JSONField(default=dict, blank=True)
	date_formats = models.JSONField(default=list, blank=True)
	priority = models.PositiveSmallIntegerField(default=0)
	enabled = models.BooleanField(default=True)
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ["-priority", "name"]

	def clean(self):
		super().clean()
		if self.source_pattern:
			try:
				re.compile(self.source_pattern)
			except re.error as exc:
				raise ValidationError({"source_pattern": f"Invalid regular expression: {exc}"}) from exc
		if not isinstance(self.header_aliases, dict):
			raise ValidationError({"header_aliases": "Header aliases must be a JSON object."})
		if not isinstance(self.date_formats, list):
			raise ValidationError({"date_formats": "Date formats must be a JSON list."})

	def __str__(self):
		return self.name


class ExtractionCorrection(models.Model):
	statement = models.ForeignKey("statements.Statement", on_delete=models.CASCADE, related_name="extraction_corrections")
	transaction = models.ForeignKey("transactions.Transaction", on_delete=models.CASCADE, related_name="extraction_corrections")
	field_name = models.CharField(max_length=40)
	incorrect_value = models.TextField(blank=True)
	corrected_value = models.TextField(blank=True)
	reviewer = models.ForeignKey(
		"accounts.User",
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name="extraction_corrections",
	)
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ["-created_at", "-pk"]

	def __str__(self):
		return f"{self.field_name}: {self.incorrect_value} -> {self.corrected_value}"
from django.db import models

# Create your models here.
