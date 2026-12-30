from django.test import TestCase
from django.urls import reverse

from accounts.models import User


class ReportTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username="report-user", password="test-password", role=User.Role.READ_ONLY)
		self.client.force_login(self.user)

	def test_report_page_and_csv_export(self):
		page = self.client.get(reverse("reports:index"))
		self.assertEqual(page.status_code, 200)
		export = self.client.get(reverse("reports:export", args=["csv"]))
		self.assertEqual(export.status_code, 200)
		self.assertEqual(export["Content-Type"], "text/csv")
