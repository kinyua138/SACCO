import csv
import hashlib
import tempfile
from io import BytesIO, StringIO
from unittest.mock import patch

import pymupdf
from openpyxl import load_workbook
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from kombu.exceptions import OperationalError
from PIL import Image

from accounts.models import User
from document_processing.tasks import process_statement
from transactions.models import Transaction
from .models import Statement, StatementPage


class StatementUploadTests(TestCase):
	def setUp(self):
		self.media_dir = tempfile.TemporaryDirectory()
		self.settings_override = override_settings(MEDIA_ROOT=self.media_dir.name)
		self.settings_override.enable()
		user = User.objects.create_user(
			username="accounts-user",
			password="test-password",
			role=User.Role.ACCOUNTS,
		)
		self.client.force_login(user)

	def tearDown(self):
		self.settings_override.disable()
		self.media_dir.cleanup()

	@patch("statements.views.start_statement_processing_async")
	def test_exact_duplicate_uploads_are_saved_once(self, queue_task):
		pdf_content = b"%PDF-1.4\nstatement content"
		response = self.client.post(
			reverse("statements:upload"),
			{
				"source": "Branch A",
				"files": [
					SimpleUploadedFile("first.pdf", pdf_content, content_type="application/pdf"),
					SimpleUploadedFile("copy.pdf", pdf_content, content_type="application/pdf"),
				]
			},
			follow=True,
		)

		self.assertEqual(Statement.objects.count(), 1)
		self.assertEqual(Statement.objects.get().source, "Branch A")
		self.assertContains(response, "1 exact duplicate statement skipped")
		queue_task.assert_called_once()

	@patch("statements.views.start_statement_processing_async", side_effect=RuntimeError("Processor unavailable"))
	def test_statement_remains_archived_when_queue_is_unavailable(self, queue_task):
		with self.assertLogs("statements.views", level="ERROR"):
			response = self.client.post(
				reverse("statements:upload"),
				{"files": [SimpleUploadedFile("offline.pdf", b"%PDF-1.4\nsource", content_type="application/pdf")]},
				follow=True,
			)

		self.assertEqual(Statement.objects.count(), 1)
		self.assertEqual(Statement.objects.get().status, Statement.Status.FAILED)
		self.assertContains(response, "could not be queued")
		queue_task.assert_called_once()

	def test_statement_progress_endpoint_returns_live_page_and_transaction_counts(self):
		admin_user = User.objects.create_superuser(
			username="progress-admin",
			password="test-password",
			role=User.Role.ADMINISTRATOR,
		)
		statement = Statement.objects.create(
			file="statements/progress.pdf",
			original_name="progress.pdf",
			status=Statement.Status.PROCESSING,
			page_count=21,
			processed_pages=1,
		)
		self.client.force_login(admin_user)

		response = self.client.get(reverse("statements:progress", args=[statement.pk]))

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.json()["status"], "processing")
		self.assertEqual(response.json()["page_count"], 21)
		self.assertEqual(response.json()["processed_pages"], 1)

	def test_admin_changelist_exposes_statement_processing_controls(self):
		admin_user = User.objects.create_superuser(
			username="admin-check",
			password="test-password",
			email="admin@example.com",
			role=User.Role.ADMINISTRATOR,
		)
		self.client.force_login(admin_user)
		statement = Statement.objects.create(
			file="statements/admin-check.pdf",
			original_name="admin-check.pdf",
			page_count=12,
			processed_pages=9,
			status=Statement.Status.PROCESSING,
		)

		response = self.client.get(reverse("admin:statements_statement_changelist"))

		self.assertContains(response, "SACCO Intelligence Administration")
		self.assertContains(response, "admin-check.pdf")
		self.assertContains(response, "9/12 pages")
		self.assertContains(response, "Retry processing selected statements")

		admin_index_response = self.client.get(reverse("admin:index"))
		self.assertContains(admin_index_response, "Administration console")
		self.assertContains(admin_index_response, "Queue status")
		self.assertContains(admin_index_response, "Audit journal")

		change_response = self.client.get(
			reverse("admin:statements_statement_change", args=[statement.pk])
		)
		self.assertContains(change_response, "Export CSV")
		self.assertContains(change_response, "Export Excel")
		self.assertContains(change_response, "Export PDF")
		self.assertContains(change_response, "Retry processing")
		self.assertContains(change_response, "name=\"retry_processing\"")
		self.assertContains(change_response, "Status")
		self.assertContains(change_response, "Processing")

	def test_read_only_user_cannot_upload(self):
		user = User.objects.create_user(
			username="reader",
			password="test-password",
			role=User.Role.READ_ONLY,
		)
		self.client.force_login(user)

		response = self.client.get(reverse("statements:upload"))

		self.assertEqual(response.status_code, 403)

	def make_statement(self, content, name):
		user = User.objects.get(username="accounts-user")
		return Statement.objects.create(
			file=ContentFile(content, name=name),
			original_name=name,
			sha256=hashlib.sha256(content).hexdigest(),
			uploaded_by=user,
		)

	def test_digital_pdf_text_is_saved_with_its_source_page(self):
		pdf = pymupdf.open()
		page = pdf.new_page()
		page.insert_text((72, 72), "Synthetic row 1038167#27949877")
		statement = self.make_statement(pdf.tobytes(), "digital.pdf")

		process_statement(statement.pk)

		statement.refresh_from_db()
		page_record = StatementPage.objects.get(statement=statement, page_number=1)
		self.assertEqual(statement.status, Statement.Status.PROCESSED)
		self.assertEqual(statement.processed_pages, 1)
		self.assertEqual(page_record.method, StatementPage.Method.DIGITAL)
		self.assertIn("1038167#27949877", page_record.extracted_text)

	@patch("document_processing.tasks.shutil.which", return_value=None)
	def test_textless_page_is_retained_and_flagged_for_ocr(self, find_tesseract):
		pdf = pymupdf.open()
		pdf.new_page()
		statement = self.make_statement(pdf.tobytes(), "scan.pdf")

		process_statement(statement.pk)

		statement.refresh_from_db()
		page_record = StatementPage.objects.get(statement=statement, page_number=1)
		self.assertEqual(statement.status, Statement.Status.NEEDS_REVIEW)
		self.assertEqual(page_record.status, StatementPage.Status.NEEDS_OCR)
		self.assertIn("Tesseract", page_record.error)
		detail_response = self.client.get(reverse("statements:detail", args=[statement.pk]))
		self.assertContains(detail_response, "OCR required")
		self.assertContains(detail_response, "Tesseract")

	@patch("document_processing.tasks.shutil.which", return_value=None)
	def test_image_dominated_page_with_selectable_header_still_needs_ocr(self, find_tesseract):
		image = Image.new("RGB", (32, 32), "white")
		image_buffer = BytesIO()
		image.save(image_buffer, format="PNG")
		pdf = pymupdf.open()
		page = pdf.new_page()
		page.insert_image(page.rect, stream=image_buffer.getvalue())
		page.insert_text((72, 72), "Selectable header")
		statement = self.make_statement(pdf.tobytes(), "mixed-scan.pdf")

		process_statement(statement.pk)

		page_record = StatementPage.objects.get(statement=statement, page_number=1)
		self.assertEqual(page_record.status, StatementPage.Status.NEEDS_OCR)
		self.assertEqual(page_record.method, StatementPage.Method.DIGITAL)
		self.assertIn("Selectable header", page_record.extracted_text)

	def test_source_pdf_requires_login_and_is_streamed_when_authenticated(self):
		statement = self.make_statement(b"%PDF-1.4\nsource", "private.pdf")
		self.client.logout()

		response = self.client.get(reverse("statements:source", args=[statement.pk]))

		self.assertEqual(response.status_code, 302)
		self.assertEqual(self.client.get(statement.file.url).status_code, 404)
		self.client.force_login(User.objects.get(username="accounts-user"))
		response = self.client.get(reverse("statements:source", args=[statement.pk]))
		try:
			self.assertEqual(response.status_code, 200)
			self.assertEqual(response["Content-Type"], "application/pdf")
		finally:
			response.close()


class StatementReviewTests(TestCase):
	def setUp(self):
		user = User.objects.create_user(
			username="reviewer",
			password="test-password",
			role=User.Role.ACCOUNTS,
		)
		self.client.force_login(user)
		self.statement = Statement.objects.create(
			file="statements/review.pdf",
			original_name="review.pdf",
			status=Statement.Status.NEEDS_REVIEW,
		)
		self.pending = Transaction.objects.create(
			statement=self.statement,
			reference="PENDING-ONLY",
			source_page=1,
			review_status=Transaction.ReviewStatus.PENDING,
		)
		self.review_page = StatementPage.objects.create(
			statement=self.statement,
			page_number=1,
			status=StatementPage.Status.NEEDS_REVIEW,
			extracted_text="Extracted page evidence for audit.",
		)

	def test_review_view_shows_only_unresolved_transactions_for_statement(self):
		Transaction.objects.create(
			statement=self.statement,
			reference="ALREADY-APPROVED",
			review_status=Transaction.ReviewStatus.APPROVED,
		)
		other_statement = Statement.objects.create(
			file="statements/other.pdf",
			original_name="other.pdf",
		)
		Transaction.objects.create(
			statement=other_statement,
			reference="OTHER-STATEMENT",
			review_status=Transaction.ReviewStatus.PENDING,
		)

		response = self.client.get(reverse("statements:detail", args=[self.statement.pk]) + "?review=1")

		self.assertContains(response, "PENDING-ONLY")
		self.assertNotContains(response, "ALREADY-APPROVED")
		self.assertNotContains(response, "OTHER-STATEMENT")
		self.assertNotContains(response, "Extracted text and exceptions")
		self.assertContains(response, 'value="approve"')
		self.assertContains(response, 'value="reject"')

	def test_not_ok_rejects_transaction_and_keeps_review_view_open(self):
		response = self.client.post(
			reverse("statements:detail", args=[self.statement.pk]) + "?review=1",
			{"action": "reject", "transaction_id": self.pending.pk},
		)

		self.pending.refresh_from_db()
		self.assertEqual(self.pending.review_status, Transaction.ReviewStatus.REJECTED)
		self.review_page.refresh_from_db()
		self.assertEqual(self.review_page.status, StatementPage.Status.NEEDS_REVIEW)
		self.assertIn("?review=1", response.url)

	def test_approving_last_transaction_clears_page_review_stat(self):
		response = self.client.post(
			reverse("statements:detail", args=[self.statement.pk]) + "?review=1",
			{"action": "approve", "transaction_id": self.pending.pk},
		)

		self.review_page.refresh_from_db()
		self.assertEqual(self.review_page.status, StatementPage.Status.EXTRACTED)
		self.statement.refresh_from_db()
		self.assertEqual(self.statement.status, Statement.Status.PROCESSED)
		dashboard_response = self.client.get(reverse("dashboard:index"))
		self.assertEqual(dashboard_response.context["review_jobs"], 0)
		self.assertIn("?review=1", response.url)

	def test_audit_exports_include_transaction_and_review_fields(self):
		csv_response = self.client.get(
			reverse("statements:export_audit", args=[self.statement.pk, "csv"])
		)
		csv_rows = list(csv.DictReader(StringIO(csv_response.content.decode("utf-8-sig"))))
		self.assertEqual(csv_response.status_code, 200)
		self.assertEqual(csv_rows[0]["Statement file"], "review.pdf")
		self.assertEqual(csv_rows[0]["Reference"], "PENDING-ONLY")
		self.assertEqual(csv_rows[0]["Review status"], "Needs review")
		self.assertEqual(csv_rows[0]["Record type"], "transaction")
		self.assertEqual(csv_rows[1]["Record type"], "page")
		self.assertEqual(csv_rows[1]["Page extracted text"], "Extracted page evidence for audit.")

		xlsx_response = self.client.get(
			reverse("statements:export_audit", args=[self.statement.pk, "xlsx"])
		)
		workbook = load_workbook(BytesIO(xlsx_response.content), read_only=True, data_only=True)
		self.assertEqual(workbook["Transactions"]["B2"].value, "review.pdf")
		self.assertEqual(workbook["Transactions"]["V2"].value, "PENDING-ONLY")
		self.assertEqual(workbook["Transactions"]["AD2"].value, "Needs review")
		self.assertEqual(workbook["Pages"]["G2"].value, "Extracted page evidence for audit.")
		workbook.close()

		pdf_response = self.client.get(
			reverse("statements:export_audit", args=[self.statement.pk, "pdf"])
		)
		self.assertEqual(pdf_response.status_code, 200)
		self.assertEqual(pdf_response["Content-Type"], "application/pdf")
		self.assertTrue(pdf_response.content.startswith(b"%PDF-"))
