from django.conf import settings
from django.db import models


class Member(models.Model):
	class VerificationStatus(models.TextChoices):
		UNVERIFIED = "unverified", "Unverified"
		IN_REVIEW = "in_review", "In review"
		VERIFIED = "verified", "Verified"
		CONFLICT = "conflict", "Identity conflict"

	full_name = models.CharField(max_length=200, blank=True, db_index=True)
	national_id = models.CharField(max_length=100, blank=True, db_index=True)
	membership_number = models.CharField(max_length=100, blank=True, db_index=True)
	phone = models.CharField(max_length=40, blank=True, db_index=True)
	account_number = models.CharField(max_length=100, blank=True, db_index=True)
	import_batch = models.ForeignKey(
		"MemberImportBatch",
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name="members",
	)
	verification_status = models.CharField(
		max_length=16,
		choices=VerificationStatus.choices,
		default=VerificationStatus.UNVERIFIED,
		db_index=True,
	)
	verified_by = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name="verified_members",
	)
	verified_at = models.DateTimeField(null=True, blank=True)
	notes = models.TextField(blank=True)
	created_at = models.DateTimeField(auto_now_add=True)
	updated_at = models.DateTimeField(auto_now=True)

	class Meta:
		ordering = ["full_name", "pk"]

	def __str__(self):
		return self.full_name or f"Member {self.pk}"


class MemberIdentifier(models.Model):
	class Kind(models.TextChoices):
		NATIONAL_ID = "national_id", "National ID"
		MEMBERSHIP = "membership", "Membership number"
		PHONE = "phone", "Telephone number"
		ACCOUNT = "account", "Account number"
		OTHER = "other", "Other"

	member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="identifiers")
	kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.OTHER)
	value = models.CharField(max_length=160, db_index=True)
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ["kind", "value"]
		indexes = [models.Index(fields=["kind", "value"])]

	def __str__(self):
		return f"{self.get_kind_display()}: {self.value}"


class MemberImportBatch(models.Model):
	class Status(models.TextChoices):
		MAPPING = "mapping", "Awaiting column mapping"
		IMPORTED = "imported", "Imported"
		FAILED = "failed", "Failed"

	file = models.FileField(upload_to="member-imports/%Y/%m/")
	original_name = models.CharField(max_length=255)
	status = models.CharField(max_length=16, choices=Status.choices, default=Status.MAPPING, db_index=True)
	mapping = models.JSONField(default=dict, blank=True)
	total_rows = models.PositiveIntegerField(default=0)
	imported_count = models.PositiveIntegerField(default=0)
	skipped_count = models.PositiveIntegerField(default=0)
	errors = models.JSONField(default=list, blank=True)
	error_message = models.TextField(blank=True)
	created_by = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name="member_import_batches",
	)
	created_at = models.DateTimeField(auto_now_add=True)
	completed_at = models.DateTimeField(null=True, blank=True)

	class Meta:
		ordering = ["-created_at", "-pk"]

	def __str__(self):
		return self.original_name
