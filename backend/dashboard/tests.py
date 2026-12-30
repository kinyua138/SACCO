from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from audit.models import AuditEvent
from statements.models import Statement
from transactions.models import Transaction


class DashboardTests(TestCase):
	def test_dashboard_shows_persisted_audit_activity(self):
		user = User.objects.create_user(username="dashboard-user", password="test-password")
		self.client.force_login(user)
		AuditEvent.objects.create(
			user=user,
			actor_label=user.username,
			action="search.query",
			target_type="",
			target_id="",
			details={"query": "synthetic"},
		)

		response = self.client.get(reverse("dashboard:index"))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, "Recent activity")
		self.assertContains(response, "Search.Query")

	def test_dashboard_filters_uploaded_statements_by_status(self):
		user = User.objects.create_user(username="statement-admin", password="test-password")
		self.client.force_login(user)
		Statement.objects.create(file="statements/failed.pdf", original_name="failed.pdf", status=Statement.Status.FAILED)
		Statement.objects.create(file="statements/processed.pdf", original_name="processed.pdf", status=Statement.Status.PROCESSED)

		response = self.client.get(reverse("dashboard:index"), {"statement_status": "failed"})

		self.assertContains(response, "failed.pdf")
		self.assertNotContains(response, "processed.pdf")
		self.assertContains(response, "Uploaded statements")

	def test_dashboard_shows_accurate_month_to_date_ledger_totals(self):
		user = User.objects.create_user(username="ledger-user", password="test-password")
		self.client.force_login(user)
		statement = Statement.objects.create(
			file="statements/monthly.pdf",
			original_name="monthly.pdf",
			status=Statement.Status.PROCESSED,
		)
		Transaction.objects.create(
			statement=statement,
			transaction_date=timezone.localdate(),
			reference="CREDIT-001",
			credit=Decimal("125.50"),
		)
		Transaction.objects.create(
			statement=statement,
			transaction_date=timezone.localdate(),
			reference="DEBIT-001",
			debit=Decimal("25.25"),
		)

		response = self.client.get(reverse("dashboard:index"))

		self.assertEqual(response.context["month_credit_total"], Decimal("125.50"))
		self.assertEqual(response.context["month_debit_total"], Decimal("25.25"))
		self.assertEqual(response.context["month_transaction_count"], 2)
		self.assertContains(response, "SACCO operations")
