import logging
import re
import shutil
import threading
import time

import pymupdf
from celery import shared_task
from django.db import OperationalError
from django.db.models import Q
from django.utils import timezone

from members.models import Member
from transactions.models import Transaction
from .models import TransactionParsingRule
from statements.models import Statement, StatementPage
from .transaction_extraction import parse_transaction_page

logger = logging.getLogger(__name__)


def start_statement_processing_async(statement_id):
	thread = threading.Thread(
		target=process_statement,
		args=(statement_id,),
		name=f"statement-processing-{statement_id}",
		daemon=True,
	)
	thread.start()
	return thread


def _database_retry(operation, attempts=8, delay=0.25):
	for attempt in range(attempts):
		try:
			return operation()
		except OperationalError as exc:
			if "locked" not in str(exc).lower() or attempt == attempts - 1:
				raise
			time.sleep(delay * (attempt + 1))


def _save(instance, update_fields):
	return _database_retry(lambda: instance.save(update_fields=update_fields))


def _update_or_create(model, **kwargs):
	return _database_retry(lambda: model.objects.update_or_create(**kwargs))


def _normalize_transaction_reference(value):
	return re.sub(r"[^a-z0-9]", "", (value or "").casefold())


def _normalize_description(value):
	return re.sub(r"[^a-z0-9]", "", (value or "").casefold())


def _find_cross_statement_duplicate(statement, row):
	transaction_date = row.get("transaction_date")
	debit = row.get("debit")
	credit = row.get("credit")
	balance = row.get("balance")
	reference = _normalize_transaction_reference(row.get("reference"))
	if not transaction_date or (debit is None and credit is None):
		return None

	candidates = Transaction.objects.exclude(statement=statement).filter(transaction_date=transaction_date)
	candidates = candidates.filter(debit=debit, credit=credit)

	if reference:
		for candidate in candidates.exclude(reference=""):
			if _normalize_transaction_reference(candidate.reference) == reference:
				return candidate

	if balance is not None:
		identity_values = {
			field: _normalize_transaction_reference(row.get(field))
			for field in ("national_id", "phone")
			if row.get(field)
		}
		for candidate in candidates.filter(balance=balance):
			if any(
				value
				and _normalize_transaction_reference(getattr(candidate, field)) == value
				for field, value in identity_values.items()
			):
				return candidate

	description = _normalize_description(row.get("description"))
	if not description:
		return None
	for candidate in candidates.exclude(description=""):
		if balance is not None and candidate.balance != balance:
			continue
		if _normalize_description(candidate.description) == description:
			return candidate
	return None


def _page_needs_ocr(page, text):
	if not text:
		return True
	text = text.strip()
	if len(text) < 100:
		short_text = True
	else:
		short_text = False
	page_area = page.rect.get_area()
	if not page_area:
		return False
	image_rectangles = [
		rect
		for image_info in page.get_images(full=True)
		for rect in page.get_image_rects(image_info[0])
	]
	image_area = sum(rect.get_area() for rect in image_rectangles)
	image_dominated = image_area / page_area >= 0.3
	return short_text and image_dominated


@shared_task(ignore_result=True)
def process_statement(statement_id, page_number=None):
	try:
		statement = Statement.objects.get(pk=statement_id)
		if page_number is None and statement.status == Statement.Status.PROCESSED:
			logger.info("Statement %s is already %s; duplicate task skipped", statement_id, statement.status)
			return statement.status
		if page_number is None:
			statement.status = Statement.Status.PROCESSING
			statement.processing_error = ""
			statement.processed_pages = 0
			_save(statement, ["status", "processing_error", "processed_pages"])
		parsing_rules = list(TransactionParsingRule.objects.filter(enabled=True))

		with pymupdf.open(statement.file.path) as pdf:
			if pdf.needs_pass:
				statement.status = Statement.Status.NEEDS_REVIEW
				statement.processing_error = "Password-protected PDF. Remove the password or upload an unlocked copy."
				_save(statement, ["status", "processing_error"])
				return statement.status
			statement.page_count = pdf.page_count
			_save(statement, ["page_count"])
			if page_number is not None and not 1 <= page_number <= pdf.page_count:
				logger.warning("Page %s is outside statement %s", page_number, statement_id)
				return statement.status
			from ocr_engine.models import OCRConfiguration
			ocr_config = OCRConfiguration.get_solo()
			ocr_available = shutil.which("tesseract") is not None
			has_ocr_pages = False
			has_review_pages = False
			has_failed_pages = False

			page_numbers = range(1, pdf.page_count + 1) if page_number is None else [page_number]
			for index in page_numbers:
				page = pdf[index - 1]
				text = ""
				method = ""
				status = StatementPage.Status.EXTRACTED
				error = ""
				text_page = None
				try:
					text = page.get_text("text").strip()
					if text:
						method = StatementPage.Method.DIGITAL
					if _page_needs_ocr(page, text):
						if ocr_available:
							text_page = page.get_textpage_ocr(language=ocr_config.language, dpi=ocr_config.dpi, full=ocr_config.use_full_page)
							text = page.get_text("text", textpage=text_page).strip()
							if text:
								method = StatementPage.Method.OCR
							else:
								status = StatementPage.Status.NEEDS_OCR
								error = "OCR completed without producing readable text."
								has_ocr_pages = True
						else:
							status = StatementPage.Status.NEEDS_OCR
							error = "Scanned page detected; install and configure Tesseract OCR."
							has_ocr_pages = True
				except Exception as exc:
					status = StatementPage.Status.FAILED
					error = f"Page extraction failed: {exc}"
					has_failed_pages = True
					logger.exception("Failed to extract statement %s page %s", statement_id, index)

				page_record, _ = _update_or_create(
					StatementPage,
					statement=statement,
					page_number=index,
					defaults={
						"status": status,
						"method": method,
						"extracted_text": text,
						"error": error,
						"processed_at": timezone.now(),
					},
				)
				if text and status != StatementPage.Status.NEEDS_OCR:
					try:
						rows = parse_transaction_page(
							page,
							statement.source,
							index,
							method,
							text_page=text_page,
							rules=parsing_rules,
						)
						for row in rows:
							source_row = row.pop("source_row")
							validation_reasons = row.pop("validation_reasons", [])
							confidence = row.pop("confidence", 0)
							row["confidence"] = confidence
							row["extraction_warnings"] = validation_reasons
							row["review_status"] = (
								Transaction.ReviewStatus.PENDING
								if confidence < 80 or validation_reasons
								else Transaction.ReviewStatus.NOT_REQUIRED
							)
							cross_statement_duplicate = _find_cross_statement_duplicate(statement, row)
							if cross_statement_duplicate:
								logger.info(
									"Skipping cross-statement duplicate for statement %s page %s row %s (existing transaction %s)",
									statement_id,
									index,
									source_row,
									cross_statement_duplicate.pk,
								)
								continue
							transaction, _ = _update_or_create(
								Transaction,
								statement=statement,
								source_page=index,
								source_row=source_row,
								defaults=row,
							)
							member = None
							if confidence >= 80:
								if row.get("national_id"):
									member = Member.objects.filter(national_id=row["national_id"]).first()
								if member is None and row.get("membership_number"):
									member = Member.objects.filter(membership_number=row["membership_number"]).first()
								if member is None and row.get("account_number"):
									member = Member.objects.filter(account_number=row["account_number"]).first()
								if member is None and row.get("phone"):
									member = Member.objects.filter(phone=row["phone"]).first()
								if member is None and row.get("payer_name"):
									payer_name = re.sub(r"[^a-z]", "", row["payer_name"].casefold())
									if payer_name:
										for candidate in Member.objects.exclude(full_name=""):
											if re.sub(r"[^a-z]", "", candidate.full_name.casefold()) == payer_name:
												member = candidate
												break
							if member:
								transaction.member = member
								transaction.member_name = member.full_name
								_save(transaction, ["member", "member_name"])
							elif row.get("payer_name"):
								transaction.member_name = row["payer_name"]
								_save(transaction, ["member_name"])
							if confidence < 80:
								page_record.status = StatementPage.Status.NEEDS_REVIEW
								page_record.error = "Low-confidence extraction; compare the raw PDF before review."
								_save(page_record, ["status", "error"])
								has_review_pages = True
					except Exception as exc:
						has_failed_pages = True
						page_record.status = StatementPage.Status.FAILED
						page_record.error = f"Transaction parsing failed: {exc}"
						_save(page_record, ["status", "error"])
						logger.exception("Failed to parse statement %s page %s", statement_id, index)
				if page_number is None:
					statement.processed_pages = index
					_save(statement, ["processed_pages"])

		if page_number is None:
			if has_failed_pages:
				statement.status = Statement.Status.FAILED
			elif has_ocr_pages or has_review_pages or statement.transactions.filter(
					 review_status__in=[Transaction.ReviewStatus.PENDING, Transaction.ReviewStatus.REJECTED]
				).exists():
				statement.status = Statement.Status.NEEDS_REVIEW
			else:
				statement.status = Statement.Status.PROCESSED
			_save(statement, ["status"])
		else:
			statement.processed_pages = statement.pages.filter(processed_at__isnull=False).count()
			page_needs_attention = statement.pages.filter(
				status__in=[StatementPage.Status.NEEDS_OCR, StatementPage.Status.NEEDS_REVIEW, StatementPage.Status.FAILED]
			).exists()
			transactions_need_attention = statement.transactions.filter(
				review_status__in=[Transaction.ReviewStatus.PENDING, Transaction.ReviewStatus.REJECTED]
			).exists()
			if has_failed_pages or statement.pages.filter(status=StatementPage.Status.FAILED).exists():
				statement.status = Statement.Status.FAILED
			elif page_needs_attention or transactions_need_attention:
				statement.status = Statement.Status.NEEDS_REVIEW
			elif statement.status in {Statement.Status.FAILED, Statement.Status.NEEDS_REVIEW}:
				statement.status = Statement.Status.PROCESSED
				statement.processing_error = ""
			_save(statement, ["processed_pages", "status", "processing_error"])
		return statement.status
	except Statement.DoesNotExist:
		logger.warning("Statement %s no longer exists; processing skipped", statement_id)
		return None
	except Exception as exc:
		logger.exception("Failed to process statement %s", statement_id)
		_database_retry(lambda: Statement.objects.filter(pk=statement_id).update(
			status=Statement.Status.FAILED,
			processing_error=str(exc),
		))
		return Statement.Status.FAILED