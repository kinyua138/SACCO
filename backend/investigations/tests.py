from datetime import date

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from kombu.exceptions import OperationalError

from members.models import Member, MemberImportBatch
from statements.models import Statement
from transactions.models import Transaction
from .models import Investigation, InvestigationMatch, InvestigationSubject
from .services import run_investigation


class InvestigationEngineTests(TestCase):
	def test_independent_identifier_matches_are_deduplicated_and_conflicts_retained(self):
		member = Member.objects.create(
			full_name="Alice Example",
			national_id="1038167#27949877",
			phone="0700-100",
		)
		statement = Statement.objects.create(
			file="statements/investigation-test.pdf",
			original_name="investigation-test.pdf",
			sha256="2" * 64,
		)
		shared_transaction = Transaction.objects.create(
			statement=statement,
			transaction_date=date(2026, 3, 1),
			member_name="Alice E.",
			national_id="1038167#27949877",
			phone="0700 100",
			reference="MULTI-ID",
		)
		Transaction.objects.create(
			statement=statement,
			transaction_date=date(2026, 3, 2),
			member_name="Different Person",
			national_id="999999",
			phone="0700100",
			reference="PHONE-ONLY",
		)
		Transaction.objects.create(
			statement=statement,
			transaction_date=date(2026, 3, 3),
			member_name="Alice Example",
			reference="NAME-ONLY",
		)
		batch = MemberImportBatch.objects.create(
			file="member-imports/investigation-test.csv",
			original_name="investigation-test.csv",
			status=MemberImportBatch.Status.IMPORTED,
		)
		investigation = Investigation.objects.create(title="Identifier trace", import_batch=batch)
		subject = InvestigationSubject.objects.create(
			investigation=investigation,
			member=member,
			full_name=member.full_name,
			identifiers=[
				{"kind": "name", "label": "Full name", "value": member.full_name},
				{"kind": "national_id", "label": "National ID", "value": member.national_id},
				{"kind": "phone", "label": "Telephone", "value": member.phone},
			],
		)

		run_investigation(investigation)
		run_investigation(investigation)

		investigation.refresh_from_db()
		matches = {match.transaction.reference: match for match in InvestigationMatch.objects.filter(subject=subject)}
		self.assertEqual(investigation.status, Investigation.Status.COMPLETED)
		self.assertEqual(subject.matches.count(), 3)
		self.assertEqual(len(matches["MULTI-ID"].matched_identifiers), 2)
		self.assertTrue(matches["MULTI-ID"].name_conflict)
		self.assertTrue(matches["PHONE-ONLY"].identifier_conflict)
		self.assertEqual(matches["NAME-ONLY"].review_status, InvestigationMatch.ReviewStatus.UNREVIEWED)
		self.assertIsNone(shared_transaction.member_id)


class InvestigationViewTests(TestCase):
	def setUp(self):
		self.user = get_user_model().objects.create_user(
			username="investigator",
			password="test-password",
			role=get_user_model().Role.INVESTIGATOR,
		)
		self.client.force_login(self.user)
		self.batch = MemberImportBatch.objects.create(
			file="member-imports/view-test.csv",
			original_name="view-test.csv",
			status=MemberImportBatch.Status.IMPORTED,
		)

	@patch("investigations.views.process_investigation.delay")
	def test_create_from_import(self, delay):
		member = Member.objects.create(full_name="Test Member", national_id="1038167#27949877")
		member.import_batch = self.batch
		member.save(update_fields=["import_batch"])

		response = self.client.post(
			reverse("investigations:create_from_import", args=[self.batch.pk]),
			{"title": "Composite trace", "period_start": "2026-01-01", "period_end": "2026-12-31"},
		)

		investigation = Investigation.objects.get(title="Composite trace")
		self.assertRedirects(response, reverse("investigations:detail", args=[investigation.pk]))
		self.assertEqual(investigation.subjects.count(), 1)
		delay.assert_called_once_with(investigation.pk)

	@patch("investigations.views.process_investigation.delay")
	def test_invalid_date_does_not_create_investigation(self, delay):
		Member.objects.create(full_name="Test Member", import_batch=self.batch)
		response = self.client.post(
			reverse("investigations:create_from_import", args=[self.batch.pk]),
			{"title": "Bad dates", "period_start": "2026-12-31", "period_end": "2026-01-01"},
		)
		self.assertRedirects(
			response,
			reverse("members:import_detail", args=[self.batch.pk]),
			fetch_redirect_response=False,
		)
		self.assertFalse(Investigation.objects.exists())
		delay.assert_not_called()

	@patch("investigations.views.process_investigation.delay", side_effect=OperationalError("Redis unavailable"))
	def test_retry_handles_queue_failure(self, delay):
		investigation = Investigation.objects.create(
			title="Retry test",
			import_batch=self.batch,
			status=Investigation.Status.FAILED,
		)
		response = self.client.post(reverse("investigations:retry", args=[investigation.pk]))
		investigation.refresh_from_db()
		self.assertEqual(investigation.status, Investigation.Status.QUEUED)
		self.assertRedirects(response, reverse("investigations:detail", args=[investigation.pk]))
		delay.assert_called_once_with(investigation.pk)

	def test_manual_match_review(self):
		investigation = Investigation.objects.create(title="Review test", import_batch=self.batch)
		member = Member.objects.create(full_name="Review Member", import_batch=self.batch)
		subject = InvestigationSubject.objects.create(
			investigation=investigation,
			member=member,
			full_name=member.full_name,
			identifiers=[{"kind": "name", "label": "Full name", "value": member.full_name}],
		)
		statement = Statement.objects.create(
			file="statements/review-test.pdf",
			original_name="review-test.pdf",
			sha256="3" * 64,
		)
		matched_transaction = Transaction.objects.create(
			statement=statement,
			member_name=member.full_name,
			reference="REVIEW-1",
		)
		match = InvestigationMatch.objects.create(subject=subject, transaction=matched_transaction)

		response = self.client.post(
			reverse("investigations:review_match", args=[investigation.pk, subject.pk, match.pk]),
			{"status": InvestigationMatch.ReviewStatus.CONFIRMED},
		)

		match.refresh_from_db()
		self.assertEqual(match.review_status, InvestigationMatch.ReviewStatus.CONFIRMED)
		self.assertEqual(match.reviewed_by, self.user)
		self.assertRedirects(response, reverse("investigations:subject", args=[investigation.pk, subject.pk]))
