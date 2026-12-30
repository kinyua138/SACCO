from django.conf import settings
from django.db import models

from members.models import Member
from statements.models import Statement


class Transaction(models.Model):
	class ReviewStatus(models.TextChoices):
		NOT_REQUIRED = "not_required", "Not required"
		PENDING = "pending", "Needs review"
		APPROVED = "approved", "Approved"
		REJECTED = "rejected", "Rejected"

	class ExtractionMethod(models.TextChoices):
		DIGITAL = "digital", "Digital text"
		OCR = "ocr", "OCR"
		MANUAL = "manual", "Manual"

	statement = models.ForeignKey(Statement, on_delete=models.CASCADE, related_name="transactions")
	member = models.ForeignKey(
		Member,
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name="transactions",
	)
	transaction_date = models.DateField(null=True, blank=True, db_index=True)
	value_date = models.DateField(null=True, blank=True)
	description = models.TextField(blank=True)
	payer_name = models.CharField(max_length=200, blank=True, db_index=True)
	member_name = models.CharField(max_length=200, blank=True, db_index=True)
	national_id = models.CharField(max_length=100, blank=True, db_index=True)
	membership_number = models.CharField(max_length=100, blank=True, db_index=True)
	phone = models.CharField(max_length=40, blank=True, db_index=True)
	account_number = models.CharField(max_length=100, blank=True, db_index=True)
	reference = models.CharField(max_length=160, blank=True, db_index=True)
	channel_reference = models.CharField(max_length=160, blank=True, db_index=True)
	debit = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
	credit = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
	balance = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
	source_page = models.PositiveIntegerField(null=True, blank=True)
	source_row = models.PositiveIntegerField(null=True, blank=True)
	raw_text = models.TextField(blank=True)
	extraction_method = models.CharField(
		max_length=10,
		choices=ExtractionMethod.choices,
		default=ExtractionMethod.DIGITAL,
	)
	confidence = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
	extraction_warnings = models.JSONField(default=list, blank=True)
	review_status = models.CharField(max_length=12, choices=ReviewStatus.choices, default=ReviewStatus.NOT_REQUIRED, db_index=True)
	reviewed_at = models.DateTimeField(null=True, blank=True)
	reviewed_by = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name="reviewed_transactions",
	)
	extraction_rule = models.ForeignKey(
		"document_processing.TransactionParsingRule",
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name="transactions",
	)
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ["transaction_date", "pk"]
		indexes = [
			models.Index(fields=["statement", "transaction_date"]),
			models.Index(fields=["reference", "transaction_date"]),
		]
		constraints = [
			models.UniqueConstraint(
				fields=["statement", "source_page", "source_row"],
				condition=models.Q(source_page__isnull=False, source_row__isnull=False),
				name="unique_tx_source_row",
			)
		]

	def __str__(self):
		return self.reference or f"Transaction {self.pk}"
