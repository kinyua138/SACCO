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
		self.assertContains(response, 'accounts/signup/')

	def test_signup_creates_inactive_read_only_account_for_approval(self):
		User.objects.create_superuser(username="existing-admin", password="test-password")
		response = self.client.post(reverse("accounts:signup"), {
			"username": "pending-user",
			"first_name": "Pending",
			"last_name": "User",
			"email": "pending@example.com",
			"department": "Finance",
			"phone": "254700000000",
			"password1": "Strong-password-123",
			"password2": "Strong-password-123",
		})

		self.assertRedirects(response, reverse("accounts:login"))
		user = User.objects.get(username="pending-user")
		self.assertFalse(user.is_active)
		self.assertFalse(user.is_staff)
		self.assertFalse(user.is_superuser)
		self.assertEqual(user.role, User.Role.READ_ONLY)


	def test_first_signup_is_active_administrator(self):
		response = self.client.post(reverse("accounts:signup"), {
			"username": "first-president",
			"first_name": "First",
			"last_name": "President",
			"email": "president@example.com",
			"department": "Executive",
			"phone": "254700000001",
			"password1": "Strong-password-123",
			"password2": "Strong-password-123",
		})

		self.assertRedirects(response, reverse("accounts:login"))
		user = User.objects.get(username="first-president")
		self.assertTrue(user.is_active)
		self.assertTrue(user.is_staff)
		self.assertTrue(user.is_superuser)
		self.assertEqual(user.role, User.Role.ADMINISTRATOR)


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

	def test_admin_can_approve_pending_signup_accounts_in_bulk(self):
		admin_user = User.objects.create_superuser(
			username="approval-admin",
			password="test-password",
			role=User.Role.ADMINISTRATOR,
		)
		pending = User.objects.create_user(
			username="pending-signup",
			password="test-password",
			role=User.Role.READ_ONLY,
			is_active=False,
		)
		self.client.force_login(admin_user)

		response = self.client.post(reverse("admin:accounts_user_changelist"), {
			"action": "approve_accounts",
			"_selected_action": [str(pending.pk)],
		})

		pending.refresh_from_db()
		self.assertRedirects(response, reverse("admin:accounts_user_changelist"))
		self.assertTrue(pending.is_active)
