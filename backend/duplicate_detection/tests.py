from django.test import TestCase
from django.urls import reverse

from accounts.models import User


class DuplicateDetectionTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username="duplicate-user", password="test-password", role=User.Role.INVESTIGATOR)
		self.client.force_login(self.user)

	def test_duplicate_page_renders(self):
		response = self.client.get(reverse("duplicate_detection:index"))
		self.assertEqual(response.status_code, 200)
		self.assertContains(response, "Duplicate candidates")
