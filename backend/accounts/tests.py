from django.test import TestCase
from django.urls import reverse

from .models import User


class AccountLoginTests(TestCase):
	def test_login_page_renders_branded_sign_in_form(self):
		response = self.client.get(reverse("accounts:login"))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, "Statement intelligence for focused investigations.")
		self.assertContains(response, 'id="id_username"')
		self.assertContains(response, 'id="id_password"')


class AccountAdminTests(TestCase):
	def test_admin_lists_and_edits_sacco_users(self):
		admin_user = User.objects.create_superuser(
			username="accounts-admin",
			password="test-password",
			email="admin@example.com",
			role=User.Role.ADMINISTRATOR,
		)
		managed_user = User.objects.create_user(
			username="managed-user",
			password="test-password",
			role=User.Role.ACCOUNTS,
			department="Finance",
			phone="254700000000",
		)
		self.client.force_login(admin_user)

		changelist = self.client.get(reverse("admin:accounts_user_changelist"))
		change = self.client.get(reverse("admin:accounts_user_change", args=[managed_user.pk]))

		self.assertEqual(changelist.status_code, 200)
		self.assertContains(changelist, "managed-user")
		self.assertContains(changelist, "Accounts Staff")
		self.assertEqual(change.status_code, 200)
		self.assertContains(change, "SACCO access")
		self.assertContains(change, "Finance")
