from django.conf import settings
from django.db import models


class Statement(models.Model):
	class Status(models.TextChoices):
		PENDING = "pending", "Pending"
		PROCESSING = "processing", "Processing"
		PROCESSED = "processed", "Processed"
		NEEDS_REVIEW = "needs_review", "Needs review"
		FAILED = "failed", "Failed"

	file = models.FileField(upload_to="statements/%Y/%m/")
	original_name = models.CharField(max_length=255)
	sha256 = models.CharField(max_length=64, unique=True, null=True, blank=True)
	source = models.CharField(max_length=160, blank=True)
	period_start = models.DateField(null=True, blank=True)
	period_end = models.DateField(null=True, blank=True)
	status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
	page_count = models.PositiveIntegerField(default=0)
	processed_pages = models.PositiveIntegerField(default=0)
	processing_error = models.TextField(blank=True)
	uploaded_by = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name="uploaded_statements",
	)
	uploaded_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ["-uploaded_at", "original_name"]

	def __str__(self):
		return self.original_name


class StatementPage(models.Model):
	class Status(models.TextChoices):
		EXTRACTED = "extracted", "Text extracted"
		NEEDS_OCR = "needs_ocr", "OCR required"
		NEEDS_REVIEW = "needs_review", "Review required"
		FAILED = "failed", "Extraction failed"

	class Method(models.TextChoices):
		DIGITAL = "digital", "Digital text"
		OCR = "ocr", "OCR"

	statement = models.ForeignKey(Statement, on_delete=models.CASCADE, related_name="pages")
	page_number = models.PositiveIntegerField()
	status = models.CharField(max_length=16, choices=Status.choices, default=Status.NEEDS_OCR)
	method = models.CharField(max_length=10, choices=Method.choices, blank=True)
	extracted_text = models.TextField(blank=True)
	confidence = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
	error = models.TextField(blank=True)
	processed_at = models.DateTimeField(null=True, blank=True)

	class Meta:
		ordering = ["statement_id", "page_number"]
		constraints = [
			models.UniqueConstraint(fields=["statement", "page_number"], name="unique_statement_page")
		]

	def __str__(self):
		return f"{self.statement.original_name} - page {self.page_number}"
