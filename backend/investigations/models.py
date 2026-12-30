from django.conf import settings
from django.db import models

from members.models import Member, MemberImportBatch
from transactions.models import Transaction


class Investigation(models.Model):
	class Status(models.TextChoices):
		DRAFT = "draft", "Draft"
		QUEUED = "queued", "Queued"
		PROCESSING = "processing", "Processing"
		COMPLETED = "completed", "Completed"
		FAILED = "failed", "Failed"

	title = models.CharField(max_length=200)
	status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT, db_index=True)
	import_batch = models.ForeignKey(
		MemberImportBatch,
		on_delete=models.PROTECT,
		related_name="investigations",
	)
	created_by = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name="investigations",
	)
	period_start = models.DateField(null=True, blank=True)
	period_end = models.DateField(null=True, blank=True)
	total_members = models.PositiveIntegerField(default=0)
	processed_members = models.PositiveIntegerField(default=0)
	found_members = models.PositiveIntegerField(default=0)
	transaction_matches = models.PositiveIntegerField(default=0)
	error_message = models.TextField(blank=True)
	created_at = models.DateTimeField(auto_now_add=True)
	updated_at = models.DateTimeField(auto_now=True)
	completed_at = models.DateTimeField(null=True, blank=True)

	class Meta:
		ordering = ["-created_at", "-pk"]

	def __str__(self):
		return self.title


class InvestigationSubject(models.Model):
	class Status(models.TextChoices):
		PENDING = "pending", "Pending"
		FOUND = "found", "Found"
		NOT_FOUND = "not_found", "Not found"
		FAILED = "failed", "Failed"

	investigation = models.ForeignKey(Investigation, on_delete=models.CASCADE, related_name="subjects")
	member = models.ForeignKey(Member, on_delete=models.SET_NULL, null=True, blank=True, related_name="investigation_subjects")
	full_name = models.CharField(max_length=200, blank=True)
	identifiers = models.JSONField(default=list)
	status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
	transaction_count = models.PositiveIntegerField(default=0)
	conflict_count = models.PositiveIntegerField(default=0)
	error_message = models.TextField(blank=True)
	processed_at = models.DateTimeField(null=True, blank=True)
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ["full_name", "pk"]
		constraints = [
			models.UniqueConstraint(fields=["investigation", "member"], condition=models.Q(member__isnull=False), name="unique_investigation_member")
		]

	def __str__(self):
		return self.full_name or f"Subject {self.pk}"


class InvestigationMatch(models.Model):
	class ReviewStatus(models.TextChoices):
		UNREVIEWED = "unreviewed", "Unreviewed"
		CONFIRMED = "confirmed", "Confirmed"
		REJECTED = "rejected", "Rejected"

	subject = models.ForeignKey(InvestigationSubject, on_delete=models.CASCADE, related_name="matches")
	transaction = models.ForeignKey(Transaction, on_delete=models.PROTECT, related_name="investigation_matches")
	matched_identifiers = models.JSONField(default=list)
	name_conflict = models.BooleanField(default=False)
	identifier_conflict = models.BooleanField(default=False)
	review_status = models.CharField(max_length=16, choices=ReviewStatus.choices, default=ReviewStatus.UNREVIEWED, db_index=True)
	reviewed_by = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name="investigation_match_reviews",
	)
	reviewed_at = models.DateTimeField(null=True, blank=True)
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ["transaction__transaction_date", "pk"]
		constraints = [
			models.UniqueConstraint(fields=["subject", "transaction"], name="unique_subject_transaction_match")
		]

	def __str__(self):
		return f"{self.subject} -> transaction {self.transaction_id}"
