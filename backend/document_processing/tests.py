import hashlib
import tempfile
from datetime import date
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

import pymupdf
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings

from statements.models import Statement, StatementPage
from transactions.models import Transaction
from .models import TransactionParsingRule
from .tasks import _page_needs_ocr, process_statement
from .transaction_extraction import parse_transaction_page, _parse_amount, enrich_embedded_identity


def add_transaction_table(page, include_repeated_deposit=False):
	header = [
		(44, "Posting"), (66, "Date"), (114, "Value"), (131, "Date"),
		(184, "Core"), (199, "Ref"), (246, "Channel"), (270, "REF"),
		(318, "Narration"), (379, "Debit"), (395, "Amount"),
		(445, "Credit"), (464, "Amount"), (510, "Running"), (534, "Balance"),
	]
	for x, label in header:
		page.insert_text((x, 116), label, fontsize=8)

	first_row = [
		(30, "01-Jan-2026"), (97, "02-Jan-2026"), (164, "CORE-001"),
		(231, "CHAN-001"), (299, "Monthly"), (418, "25.00"), (501, "100.50"),
	]
	for x, value in first_row:
		page.insert_text((x, 146), value, fontsize=8)
	page.insert_text((299, 158), "savings contribution", fontsize=8)

	second_row = [
		(30, "03-Jan-2026"), (97, "03-Jan-2026"), (164, "CORE-002"),
		(231, "CHAN-002"), (299, "Member deposit"), (473, "125.00"), (501, "225.50"),
	]
	for x, value in second_row:
		page.insert_text((x, 181), value, fontsize=8)
	if include_repeated_deposit:
		for x, value in [(30, "03-Jan-2026"), (97, "03-Jan-2026"), (164, "CORE-003"), (231, "CHAN-003"), (299, "Member deposit"), (473, "125.00"), (501, "350.50")]:
			page.insert_text((x, 216), value, fontsize=8)


def make_transaction_pdf(include_repeated_deposit=False):
	pdf = pymupdf.open()
	add_transaction_table(pdf.new_page(), include_repeated_deposit)
	return pdf.tobytes()


class EmbeddedIdentityExtractionTests(TestCase):
	def test_incomplete_row_is_low_confidence_and_warned(self):
		from .transaction_extraction import validate_extracted_row

		row = validate_extracted_row({
			"description": "partial narration",
			"transaction_date": None,
			"reference": "",
			"debit": None,
			"credit": None,
			"balance": None,
		})

		self.assertLess(row["confidence"], 80)
		self.assertIn("Missing posting date", row["validation_reasons"])
		self.assertIn("Missing core reference", row["validation_reasons"])
	def test_narration_recovers_identifier_but_not_counterparty_name(self):
		from .transaction_extraction import enrich_embedded_identity

		row = enrich_embedded_identity({
			"description": "734~MPESAC2B_400222~CECILIA MURIIRA UF4KQ71QHI~10381 67#0001LP~254721963980",
		})

		self.assertEqual(row["national_id"], "1038167#0001")
		self.assertEqual(row["phone"], "254721963980")
		self.assertNotIn("member_name", row)

	def test_wrapped_kenneth_description_has_no_tildes_or_split_wrapped_text(self):
		from .transaction_extraction import enrich_embedded_identity

		row = enrich_embedded_identity({
			"channel_reference": "UA1KQ2R8RM",
			"description": "UA1KQ2R8RM~1038 167#0001LP~254721 963980~MPESAC2B_ 400222~KENNETH RI UNGU",
		})

		self.assertEqual(row["national_id"], "1038167#0001")
		self.assertEqual(row["phone"], "254721963980")
		self.assertEqual(row["payer_name"], "KENNETH RIUNGU")
		self.assertEqual(row["description"], "UA1KQ2R8RM 1038167#0001LP 254721963980 MPESAC2B_400222 KENNETH RIUNGU")

	def test_wrapped_tonny_narration_preserves_full_identity(self):
		from .transaction_extraction import enrich_embedded_identity

		row = enrich_embedded_identity({
			"description": "UG681B02EQ~10381 67#0066LP~254713 159136~MPESAC2B_ 400222~TONNY GITO NGA",
		})

		self.assertEqual(row["national_id"], "1038167#0066")
		self.assertEqual(row["phone"], "254713159136")

	def test_wrapped_mu_nene_surname_is_rejoined(self):
		from .transaction_extraction import enrich_embedded_identity

		row = enrich_embedded_identity({
			"description": "UA12~1038167#0219~254700000001~MPESAC2B_400222~MERCY MU NENE",
		})

		self.assertEqual(row["payer_name"], "MERCY MUNENE")
		self.assertEqual(row["description"].replace("UA121038167", "UA12 1038167"), "UA12 1038167#0219 254700000001 MPESAC2B_400222 MERCY MUNENE")

	def test_wrapped_initial_and_surname_are_rejoined(self):
		from .transaction_extraction import enrich_embedded_identity

		row = enrich_embedded_identity({
			"description": "UG681B02EQ~1038167#0066~254713159136~MPESAC2B_400222~TONNY K INYUA",
		})

		self.assertEqual(row["payer_name"], "TONNY KINYUA")
		self.assertEqual(row["description"], "UG681B02EQ 1038167#0066 254713159136 MPESAC2B_400222 TONNY KINYUA")

	def test_wrapped_kenneth_narration_is_normalized_without_tildes(self):
		from .transaction_extraction import enrich_embedded_identity

		row = enrich_embedded_identity({
			"channel_reference": "UA1KQ2R8RM",
			"national_id": "1038167#0001",
			"phone": "254721963980",
			"description": "UA1KQ2R8RM~1038 167#0001LP~254721 963980~MPESAC2B_ 400222~KENNETH RI UNGU",
		})

		self.assertEqual(row["channel_reference"], "UA1KQ2R8RM")
		self.assertEqual(row["national_id"], "1038167#0001")
		self.assertEqual(row["phone"], "254721963980")
		self.assertEqual(row["payer_name"], "KENNETH RIUNGU")

	def test_payer_is_separate_from_account_holder(self):
		from .transaction_extraction import enrich_embedded_identity

		row = enrich_embedded_identity({
			"member_name": "KENNETH RIUNGU",
			"national_id": "1038167#0001",
			"description": "UHUL44J5LI~1038167#0001~254714843728~MPESAC2B_400222~EVANS MWENDIA UHUL44J5LI",
		})

		self.assertEqual(row["member_name"], "KENNETH RIUNGU")
		self.assertEqual(row["payer_name"], "EVANS MWENDIA")

	def test_narration_normalizes_another_sacco_identifier(self):
		from .transaction_extraction import enrich_embedded_identity

		row = enrich_embedded_identity({
			"description": "587247~MPESAC2B_400222~Eric Mwenda UIC0P65LBT~1038167 #0009~25474161167",
		})

		self.assertEqual(row["national_id"], "1038167#0009")
		self.assertNotIn("member_name", row)

	def test_short_phone_is_cleared_and_marked_incomplete(self):
		from .transaction_extraction import validate_extracted_row

		row = validate_extracted_row({"phone": "2547219639"})
		self.assertEqual(row["phone"], "")
		self.assertIn("Phone number format is incomplete", row["validation_reasons"])

	def test_wrapped_phone_last_digit_is_rejoined_and_complete(self):
		row = enrich_embedded_identity({"description": "UL3224XJJ5 1038167#0040 2547021213 11 MPESAC2B_400222 MURITHI RIMBERE"})
		self.assertEqual(row["phone"], "254702121311")
		self.assertEqual(row["national_id"], "1038167#0040")
		from .transaction_extraction import validate_extracted_row
		row = validate_extracted_row(row)
		self.assertNotIn("Phone number format is incomplete", row["validation_reasons"])

	def test_split_sacco_prefix_is_rejoined(self):
		row = enrich_embedded_identity({"description": "UL32 10381 67#443219276 2547052481 MPESAC2B_400222 ALICE NKATHA"})
		self.assertEqual(row["national_id"], "1038167#443219276")

	def test_split_sacco_suffix_is_rejoined(self):
		row = enrich_embedded_identity({"description": "UL32 10381 67#443219276 2547052481 MPESAC2B_400222 ALICE NKATHA"})
		self.assertEqual(row["national_id"], "1038167#443219276")
		from .transaction_extraction import validate_extracted_row
		row = validate_extracted_row(row)
		self.assertNotIn("Unrecognized SACCO ID format", row["validation_reasons"])

	def test_narration_reconstructs_december_report_wrap_variants(self):
		row = enrich_embedded_identity({"description": "UKS394CI79 1038167#7760807 25471124 9215 MPESAC2B_4 00222 JULIUS KAUME", "channel_reference": "UKS394CI79"})
		self.assertEqual(row["description"], "UKS394CI79 1038167#7760807 254711249215 MPESAC2B_400222 JULIUS KAUME")
		self.assertEqual(row["payer_name"], "JULIUS KAUME")
		self.assertEqual(row["phone"], "254711249215")

	def test_narration_reconstructs_wrapped_mpesa_and_phone_values(self):
		row = enrich_embedded_identity({"description": "UF1HU6000S 1038167#0029 2547009179 94 MPESAC2B_40022 2 Dennis Mukiri"})
		self.assertEqual(row["description"], "UF1HU6000S 1038167#0029 254700917994 MPESAC2B_400222 Dennis Mukiri")
		self.assertEqual(row["phone"], "254700917994")
		self.assertEqual(row["payer_name"], "Dennis Mukiri")

	def test_narration_removes_wrapped_mpesa_payer_prefix(self):
		row = enrich_embedded_identity({
			"channel_reference": "TK58098KY9",
			"description": "TK58098KY9 1038167#254728248579 MPESAC2B_400222 CMPESA ATHERINE MAKENA",
		})
		self.assertEqual(row["payer_name"], "ATHERINE MAKENA")

	def test_narration_recovers_payer_when_mpesa_marker_contains_wrapped_channel_text(self):
		row = enrich_embedded_identity({
			"description": "UAF0P3V73D 1038167#0009 254741611676 MPESAC2B_4002 MPESA 22 KENNETH GUANTAI",
		})
		self.assertEqual(row["description"], "UAF0P3V73D 1038167#0009 254741611676 MPESAC2B_400222 KENNETH GUANTAI")
		self.assertEqual(row["payer_name"], "KENNETH GUANTAI")

	def test_narration_normalizes_single_letter_split_name_and_phone(self):
		row = enrich_embedded_identity({"description": "M ENENE 254 700 123 456"})
		self.assertEqual(row["description"], "MENENE 254700123456")

	def test_narration_normalizes_split_composite_id_phone_and_name(self):
		from .transaction_extraction import enrich_embedded_identity

		row = enrich_embedded_identity({
			"channel_reference": "UB4625SAOP",
			"description": "UB4625SAOP 1038157#2966919 254713612060 MPESAC2B_400222 KATHURE R EGINA",
		})

		self.assertEqual(row["national_id"], "1038157#2966919")
		self.assertEqual(row["phone"], "254713612060")
		self.assertEqual(row["payer_name"], "KATHURE REGINA")
		self.assertEqual(
			row["description"],
			"UB4625SAOP 1038157#2966919 254713612060 MPESAC2B_400222 KATHURE REGINA",
		)


class PageOCRDetectionTests(TestCase):
	def test_selectable_text_prevents_ocr_even_when_page_has_images(self):
		page = SimpleNamespace(
			rect=SimpleNamespace(get_area=lambda: 40000),
			get_images=lambda full=True: [(1,)],
			get_image_rects=lambda image_id: [SimpleNamespace(get_area=lambda: 40000)],
		)

		self.assertFalse(_page_needs_ocr(page, "Selectable text " * 12))


class CoordinateTransactionExtractionTests(TestCase):
	def test_parse_amount_supports_spaces_and_european_formatting(self):
		self.assertEqual(_parse_amount("1 234 567.50"), Decimal("1234567.50"))
		self.assertEqual(_parse_amount("1.234.567,50"), Decimal("1234567.50"))

	def test_header_driven_parser_keeps_amount_sides_and_joins_narration(self):
		pdf = pymupdf.open()
		page = pdf.new_page()
		add_transaction_table(page)

		rows = parse_transaction_page(page, "Synthetic format", 1, "digital", rules=[])

		self.assertEqual(len(rows), 2)
		self.assertEqual(rows[0]["transaction_date"], date(2026, 1, 1))
		self.assertEqual(rows[0]["value_date"], date(2026, 1, 2))
		self.assertEqual(rows[0]["debit"], 25)
		self.assertIsNone(rows[0]["credit"])
		self.assertEqual(rows[0]["balance"], 100.5)
		self.assertIn("savings contribution", rows[0]["description"])
		self.assertEqual(rows[1]["credit"], 125)
		self.assertIsNone(rows[1]["debit"])

	def test_alternate_transaction_headers_are_detected_automatically(self):
		pdf = pymupdf.open()
		page = pdf.new_page()
		alternate_header = [
			(30, "Txn Date"), (97, "Value Date"), (164, "Chq/Ref"),
			(299, "Particulars"), (395, "Withdrawals"), (473, "Deposits"),
			(534, "Available Balance"),
		]
		for x, label in alternate_header:
			page.insert_text((x, 116), label, fontsize=8)
		page.insert_text((30, 146), "01-Jan-2026", fontsize=8)
		page.insert_text((97, 146), "02-Jan-2026", fontsize=8)
		page.insert_text((164, 146), "ALT-001", fontsize=8)
		page.insert_text((299, 146), "Customer deposit", fontsize=8)
		page.insert_text((473, 146), "125.00", fontsize=8)
		page.insert_text((534, 146), "225.50", fontsize=8)

		rows = parse_transaction_page(page, "Unknown bank format", 1, "digital", rules=[])

		self.assertEqual(len(rows), 1)
		self.assertEqual(rows[0]["transaction_date"], date(2026, 1, 1))
		self.assertEqual(rows[0]["reference"], "ALT-001")
		self.assertEqual(rows[0]["credit"], Decimal("125.00"))
		self.assertEqual(rows[0]["balance"], Decimal("225.50"))
		self.assertIn("Customer deposit", rows[0]["description"])

	def test_headerless_layout_falls_back_to_date_and_amount_rows(self):
		pdf = pymupdf.open()
		page = pdf.new_page()
		page.insert_text((30, 146), "31.12.2026 Cash deposit 125.00 225.50", fontsize=8)

		rows = parse_transaction_page(page, "Unknown statement", 1, "digital", rules=[])

		self.assertEqual(len(rows), 1)
		self.assertEqual(rows[0]["transaction_date"], date(2026, 12, 31))
		self.assertEqual(rows[0]["credit"], Decimal("125.00"))
		self.assertEqual(rows[0]["balance"], Decimal("225.50"))
		self.assertIn("Cash deposit", rows[0]["description"])
		self.assertIn("layout values need verification", " ".join(rows[0]["validation_reasons"]))

	def test_source_specific_rule_overrides_default_header_aliases(self):
		pdf = pymupdf.open()
		page = pdf.new_page()
		add_transaction_table(page)
		rule = TransactionParsingRule.objects.create(
			name="Synthetic source layout",
			source_pattern="Synthetic Branch",
			header_aliases={
				"posting_date": ["Posting Date"],
				"description": ["Narration"],
			},
			date_formats=["%d-%b-%Y"],
		)

		rows = parse_transaction_page(page, "Synthetic Branch A", 1, "digital")

		self.assertEqual(len(rows), 2)
		self.assertEqual(rows[0]["extraction_rule"], rule)


class TransactionWorkerTests(TestCase):
	def setUp(self):
		self.media_dir = tempfile.TemporaryDirectory()
		self.settings_override = override_settings(MEDIA_ROOT=self.media_dir.name)
		self.settings_override.enable()

	def tearDown(self):
		self.settings_override.disable()
		self.media_dir.cleanup()

	def test_worker_persists_parsed_rows_with_source_coordinates(self):
		content = make_transaction_pdf(include_repeated_deposit=True)
		statement = Statement.objects.create(
			file=ContentFile(content, name="synthetic-statement.pdf"),
			original_name="synthetic-statement.pdf",
			sha256=hashlib.sha256(content).hexdigest(),
		)

		process_statement(statement.pk)
		process_statement(statement.pk)

		statement.refresh_from_db()
		rows = list(Transaction.objects.filter(statement=statement).order_by("source_row"))
		self.assertEqual(statement.status, Statement.Status.PROCESSED)
		self.assertEqual(len(rows), 3)
		self.assertEqual(rows[0].source_page, 1)
		self.assertEqual(rows[0].source_row, 1)
		self.assertEqual(rows[0].reference, "CORE-001")
		self.assertEqual(rows[0].channel_reference, "CHAN-001")
		self.assertEqual(rows[0].debit, 25)
		self.assertIsNone(rows[0].credit)
		self.assertEqual(rows[1].credit, 125)
		self.assertEqual(rows[2].credit, 125)
		self.assertEqual(rows[2].source_row, 3)

	def test_worker_skips_cross_statement_duplicates(self):
		content = make_transaction_pdf(include_repeated_deposit=False)
		first = Statement.objects.create(
			file=ContentFile(content, name="monthly.pdf"),
			original_name="monthly.pdf",
			sha256="1" * 64,
		)
		second = Statement.objects.create(
			file=ContentFile(content, name="yearly.pdf"),
			original_name="yearly.pdf",
			sha256="2" * 64,
		)

		process_statement(first.pk)
		process_statement(second.pk)

		self.assertEqual(first.transactions.count(), 2)
		self.assertEqual(second.transactions.count(), 0)
		self.assertEqual(Transaction.objects.count(), 2)

	def test_cross_statement_duplicate_matches_identity_when_references_differ(self):
		from .tasks import _find_cross_statement_duplicate

		first = Statement.objects.create(file="statements/first.pdf", original_name="first.pdf")
		second = Statement.objects.create(file="statements/second.pdf", original_name="second.pdf")
		existing = Transaction.objects.create(
			statement=first,
			transaction_date=date(2026, 1, 15),
			reference="CB1119385260115",
			national_id="1038167#0009",
			phone="254741611676",
			debit=Decimal("0.00"),
			credit=Decimal("5000.00"),
			balance=Decimal("462281.30"),
		)

		duplicate = _find_cross_statement_duplicate(second, {
			"transaction_date": date(2026, 1, 15),
			"reference": "CB1119385",
			"national_id": "1038167#0009",
			"phone": "254741611676",
			"debit": Decimal("0.00"),
			"credit": Decimal("5000.00"),
			"balance": Decimal("462281.30"),
		})

		self.assertEqual(duplicate, existing)

	def test_worker_processes_statement_already_marked_processing(self):
		content = make_transaction_pdf(include_repeated_deposit=False)
		statement = Statement.objects.create(
			file=ContentFile(content, name="processing-statement.pdf"),
			original_name="processing-statement.pdf",
			sha256=hashlib.sha256(content).hexdigest(),
			status=Statement.Status.PROCESSING,
		)

		process_statement(statement.pk)

		statement.refresh_from_db()
		self.assertEqual(statement.status, Statement.Status.PROCESSED)
		self.assertEqual(statement.processed_pages, 1)
		self.assertEqual(statement.transactions.count(), 2)

	def test_worker_can_reprocess_only_the_selected_page(self):
		pdf = pymupdf.open()
		first_page = pdf.new_page()
		first_page.insert_text((72, 72), "First page content")
		second_page = pdf.new_page()
		second_page.insert_text((72, 72), "Second page content")
		statement = Statement.objects.create(
			file=ContentFile(pdf.tobytes(), name="two-pages.pdf"),
			original_name="two-pages.pdf",
			status=Statement.Status.PROCESSED,
			page_count=2,
			processed_pages=2,
		)
		first_record = StatementPage.objects.create(
			statement=statement,
			page_number=1,
			status=StatementPage.Status.EXTRACTED,
			extracted_text="Keep this first-page text unchanged.",
		)
		StatementPage.objects.create(
			statement=statement,
			page_number=2,
			status=StatementPage.Status.NEEDS_OCR,
		)

		with patch("document_processing.tasks.parse_transaction_page", return_value=[]) as parse_page:
			process_statement(statement.pk, 2)

		first_record.refresh_from_db()
		second_record = StatementPage.objects.get(statement=statement, page_number=2)
		self.assertEqual(first_record.extracted_text, "Keep this first-page text unchanged.")
		self.assertEqual(second_record.extracted_text, "Second page content")
		self.assertEqual(second_record.status, StatementPage.Status.EXTRACTED)
		parse_page.assert_called_once()
