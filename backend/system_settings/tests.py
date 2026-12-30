from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from .models import SystemSetting


class SystemSettingTests(TestCase):
	def setUp(self):
		self.admin = User.objects.create_superuser(username="settings-admin", password="test-password", role=User.Role.ADMINISTRATOR)
		self.client.force_login(self.admin)

	def test_settings_can_be_updated(self):
		response = self.client.post(reverse("system_settings:index"), {
			"statement_retention_days": "900",
			"audit_retention_days": "365",
			"duplicate_confidence_threshold": "85",
			"fuzzy_name_threshold": "88",
			"login_lockout_attempts": "4",
			"mfa_required": "1",
		})
		self.assertEqual(response.status_code, 302)
		setting = SystemSetting.get_solo()
		self.assertEqual(setting.audit_retention_days, 365)
		self.assertTrue(setting.mfa_required)
