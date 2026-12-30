from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from members.models import Member
from .models import SearchHistory
from statements.models import Statement
from transactions.models import Transaction


class UniversalSearchTests(TestCase):
	def setUp(self):
		self.user = User.objects.create_user(username="investigator", password="test-password")
		self.client.force_login(self.user)

	def test_search_preserves_composite_identifier_as_text(self):
		Member.objects.create(full_name="Composite ID member", national_id="1038167#27949877")

		response = self.client.get(reverse("search:index"), {"q": "1038167#27949877"})

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, "Composite ID member")
		self.assertContains(response, "1038167#27949877")
		self.assertContains(response, "National ID")

	def test_search_matches_composite_identifier_with_different_punctuation(self):
		Member.objects.create(full_name="Composite ID member", national_id="1038167#27949877")

		response = self.client.get(reverse("search:index"), {"q": "1038167 27949877"})

		self.assertContains(response, "Composite ID member")
		self.assertTrue(SearchHistory.objects.filter(user=self.user, query="1038167 27949877").exists())

	def test_search_matches_wrapped_name_across_whitespace(self):
		Member.objects.create(full_name="TONNY KINYUA")

		response = self.client.get(reverse("search:index"), {"q": "TONNY K INYUA"})

		self.assertContains(response, "TONNY KINYUA")

	def test_search_suggests_related_names(self):
		Member.objects.create(full_name="MARTIN MUNENE")
		Member.objects.create(full_name="MARY MUNENE")
		Member.objects.create(full_name="JOHN KAMAU")

		response = self.client.get(reverse("search:suggestions"), {"q": "Mu"})

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, "MARTIN MUNENE")
		self.assertContains(response, "MARY MUNENE")
		self.assertNotContains(response, "JOHN KAMAU")

	def test_search_matches_international_phone_from_local_format(self):
		Member.objects.create(full_name="Phone member", phone="254713159136")

		response = self.client.get(reverse("search:index"), {"q": "0713159136"})

		self.assertContains(response, "Phone member")
		self.assertContains(response, "254713159136")

	def test_phone_search_suggests_transaction_phone_number(self):
		statement = Statement.objects.create(
			file="statements/phone-suggestion.pdf",
			original_name="phone-suggestion.pdf",
			sha256="c" * 64,
		)
		Transaction.objects.create(statement=statement, phone="254713159136", reference="PHONE-001")

		response = self.client.get(reverse("search:suggestions"), {"q": "713159"})

		self.assertContains(response, "254713159136")

	def test_search_matches_split_name_in_existing_description(self):
		statement = Statement.objects.create(
			file="statements/split-munene.pdf",
			original_name="split-munene.pdf",
			sha256="b" * 64,
		)
		Transaction.objects.create(
			statement=statement,
			transaction_date=date(2026, 1, 15),
			description="MPESAC2B_400222 MERCY MU NENE",
			reference="MU-NENE-001",
		)

		response = self.client.get(reverse("search:index"), {"q": "MUNENE"})

		self.assertContains(response, "MU-NENE-001")

	def test_search_matches_wrapped_payer_name(self):
		statement = Statement.objects.create(
			file="statements/wrapped-payer.pdf",
			original_name="wrapped-payer.pdf",
			sha256="a" * 64,
		)
		Transaction.objects.create(
			statement=statement,
			transaction_date=date(2026, 1, 15),
			payer_name="TONNY KINYUA",
			reference="WRAPPED-001",
		)

		response = self.client.get(reverse("search:index"), {"q": "KINYUA"})

		self.assertContains(response, "WRAPPED-001")

	def test_date_and_amount_filters_apply_without_text_query(self):
		statement = Statement.objects.create(
			file="statements/search-test.pdf",
			original_name="search-test.pdf",
			sha256="f" * 64,
		)
		Transaction.objects.create(
			statement=statement,
			transaction_date=date(2026, 1, 15),
			member_name="In-range member",
			reference="IN-RANGE-001",
			debit=Decimal("0.00"),
			credit=Decimal("125.00"),
		)
		Transaction.objects.create(
			statement=statement,
			transaction_date=date(2025, 1, 15),
			member_name="Out-of-range member",
			reference="OUT-OF-RANGE-001",
			debit=Decimal("0.00"),
			credit=Decimal("500.00"),
		)

		response = self.client.get(
			reverse("search:index"),
			{"start_date": "2026-01-01", "end_date": "2026-01-31", "min_amount": "100", "max_amount": "150"},
		)

		self.assertContains(response, "IN-RANGE-001")
		self.assertNotContains(response, "OUT-OF-RANGE-001")

	def test_member_results_are_paginated(self):
		Member.objects.bulk_create([Member(full_name=f"Pagination member {index}") for index in range(27)])

		response = self.client.get(reverse("search:index"), {"q": "Pagination", "members_page": "2"})

		self.assertContains(response, "27 results")
		self.assertContains(response, "Page 2 of 2")
