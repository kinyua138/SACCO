from django.test import TestCase
from django.urls import reverse

from accounts.models import User


class BackupTests(TestCase):
	def setUp(self):
		self.admin = User.objects.create_superuser(username="backup-admin", password="test-password", role=User.Role.ADMINISTRATOR)
		self.client.force_login(self.admin)

	def test_admin_can_open_backup_page(self):
		response = self.client.get(reverse("backups:index"))
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, "Database and media backups")
