from datetime import date
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from members.models import Member
from statements.models import Statement
from .models import Transaction


class TransactionWorkspaceTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(
			username="investigator-workspace",
			password="test-password",
			role=User.Role.INVESTIGATOR,
		)
		self.client.force_login(self.user)
		self.statement = Statement.objects.create(
			file="statements/workspace.pdf",
			original_name="workspace.pdf",
			sha256="1" * 64,
		)

	def test_transaction_admin_accepts_large_bulk_selection_payload(self):
		admin_user = User.objects.create_superuser(
			username="transaction-admin",
			password="test-password",
			role=User.Role.ADMINISTRATOR,
		)
		self.client.force_login(admin_user)
		payload = {"csrfmiddlewaretoken": "test", "_selected_action": [str(index) for index in range(1504, 1804)]}

		with self.settings(DATA_UPLOAD_MAX_NUMBER_FIELDS=10000):
			response = self.client.post(reverse("admin:transactions_transaction_changelist"), payload)

		self.assertNotEqual(response.status_code, 500)

	def test_deleting_statement_cascades_to_related_transactions(self):
		Transaction.objects.create(statement=self.statement, reference="DELETE-ME")

		self.statement.delete()

		self.assertFalse(Transaction.objects.filter(reference="DELETE-ME").exists())

	def test_deduplicate_command_matches_identity_when_references_differ(self):
		other_statement = Statement.objects.create(
			file="statements/other.pdf",
			original_name="other.pdf",
		)
		shared = {
			"transaction_date": date(2026, 1, 15),
			"national_id": "1038167#0009",
			"phone": "254741611676",
			"debit": Decimal("0.00"),
			"credit": Decimal("5000.00"),
			"balance": Decimal("462281.30"),
		}
		first = Transaction.objects.create(statement=self.statement, reference="CB1119385260115", **shared)
		duplicate = Transaction.objects.create(statement=other_statement, reference="CB1119385", **shared)

		call_command("deduplicate_transactions", stdout=StringIO())

		self.assertTrue(Transaction.objects.filter(pk=first.pk).exists())
		self.assertFalse(Transaction.objects.filter(pk=duplicate.pk).exists())

	def test_workspace_filters_transactions_by_text_date_and_amount(self):
		Transaction.objects.create(
			statement=self.statement,
			transaction_date=date(2026, 2, 10),
			description="Target deposit",
			reference="TARGET-REF",
			debit=Decimal("0.00"),
			credit=Decimal("125.00"),
			source_page=4,
		)
		Transaction.objects.create(
			statement=self.statement,
			transaction_date=date(2025, 2, 10),
			reference="OLD-REF",
			debit=Decimal("0.00"),
			credit=Decimal("500.00"),
		)

		response = self.client.get(
			reverse("transactions:index"),
			{
				"q": "TARGET",
				"start_date": "2026-02-01",
				"end_date": "2026-02-28",
				"min_amount": "100",
				"max_amount": "150",
			},
		)

		self.assertContains(response, "TARGET-REF")
		self.assertContains(response, "p. 4")
		self.assertNotContains(response, "OLD-REF")

	def test_description_highlights_lp_initial_marker(self):
		Transaction.objects.create(
			statement=self.statement,
			description="UKA812LA23 1038167#0066LP 254713159136",
			reference="UKA812LA23",
		)

		response = self.client.get(reverse("transactions:index"), {"q": "0066"})

		self.assertContains(response, '<span class="initial-marker">LP</span>', html=True)
		self.assertContains(response, "1038167#0066")

	def test_workspace_paginates_large_result_sets(self):
		Transaction.objects.bulk_create([
			Transaction(statement=self.statement, reference=f"BULK-{index:03}")
			for index in range(51)
		])

		response = self.client.get(reverse("transactions:index"), {"q": "BULK", "page": "2"})

		self.assertContains(response, "51 records")
		self.assertContains(response, "Page 2 of 2")

	def test_member_profile_totals_and_manual_verification(self):
		member = Member.objects.create(full_name="Profile member", national_id="1038167#27949877")
		Transaction.objects.create(
			statement=self.statement,
			member=member,
			transaction_date=date(2026, 1, 5),
			debit=Decimal("10.00"),
			credit=Decimal("0.00"),
		)
		Transaction.objects.create(
			statement=self.statement,
			member=member,
			transaction_date=date(2026, 1, 6),
			debit=Decimal("0.00"),
			credit=Decimal("50.00"),
		)

		response = self.client.get(reverse("members:profile", args=[member.pk]))
		self.assertContains(response, "Profile member")
		self.assertContains(response, "50.00")
		self.assertContains(response, "10.00")

		response = self.client.post(
			reverse("members:update_verification", args=[member.pk]),
			{"status": Member.VerificationStatus.VERIFIED},
			follow=True,
		)
		member.refresh_from_db()
		self.assertEqual(member.verification_status, Member.VerificationStatus.VERIFIED)
		self.assertEqual(member.verified_by, self.user)
		self.assertContains(response, "Verified")
