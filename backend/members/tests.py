import csv
import tempfile
from io import BytesIO, StringIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from openpyxl import Workbook

from accounts.models import User
from .models import Member, MemberIdentifier, MemberImportBatch


class MemberImportTests(TestCase):
	def setUp(self):
		self.media_dir = tempfile.TemporaryDirectory()
		self.settings_override = override_settings(MEDIA_ROOT=self.media_dir.name)
		self.settings_override.enable()
		self.user = User.objects.create_user(
			username="accounts-importer",
			password="test-password",
			role=User.Role.ACCOUNTS,
		)
		self.client.force_login(self.user)

	def tearDown(self):
		self.settings_override.disable()
		self.media_dir.cleanup()

	def test_csv_mapping_preserves_composite_ids_and_does_not_merge_people(self):
		csv_stream = StringIO()
		writer = csv.writer(csv_stream)
		writer.writerow(["Full Name", "National ID", "Phone", "Other ID"])
		writer.writerow(["", "1038167#27949877", "0712345678", "ALT-001"])
		writer.writerow(["Member Two", "1038167#27949877", "0712345678", "ALT-002"])
		writer.writerow(["", "", "", ""])
		response = self.client.post(
			reverse("members:import_upload"),
			{"file": SimpleUploadedFile("members.csv", csv_stream.getvalue().encode("utf-8"), content_type="text/csv")},
			follow=True,
		)
		batch = MemberImportBatch.objects.get()
		self.assertContains(response, "Map source columns")

		response = self.client.post(
			reverse("members:import_detail", args=[batch.pk]),
			{
				"column_full_name": "0",
				"column_national_id": "1",
				"column_phone": "2",
				"column_membership_number": "",
				"column_account_number": "",
				"alternate_columns": ["3"],
			},
			follow=True,
		)

		self.assertEqual(Member.objects.count(), 2)
		self.assertEqual(Member.objects.filter(national_id="1038167#27949877").count(), 2)
		self.assertEqual(Member.objects.get(full_name="").national_id, "1038167#27949877")
		self.assertEqual(MemberIdentifier.objects.count(), 2)
		batch.refresh_from_db()
		self.assertEqual(batch.status, MemberImportBatch.Status.IMPORTED)
		self.assertEqual(batch.imported_count, 2)
		self.assertEqual(batch.skipped_count, 1)
		self.assertContains(response, "Imported 2 member records")

	def test_xlsx_upload_provides_a_column_preview(self):
		workbook = Workbook()
		sheet = workbook.active
		sheet.append(["Name", "Member ID"])
		sheet.append(["Example Member", "SAC001"])
		content = BytesIO()
		workbook.save(content)

		response = self.client.post(
			reverse("members:import_upload"),
			{"file": SimpleUploadedFile("members.xlsx", content.getvalue())},
			follow=True,
		)

		self.assertContains(response, "Example Member")
		self.assertContains(response, "Member ID")

	def test_read_only_user_cannot_open_member_import(self):
		reader = User.objects.create_user(
			username="read-only-import",
			password="test-password",
			role=User.Role.READ_ONLY,
		)
		self.client.force_login(reader)

		response = self.client.get(reverse("members:import_upload"))

		self.assertEqual(response.status_code, 403)

# Create your tests here.
