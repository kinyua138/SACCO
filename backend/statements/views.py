import csv
import hashlib
import io
import json
import logging
import pymupdf
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_POST
from kombu.exceptions import OperationalError
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from accounts.decorators import role_required
from audit.services import record_event
from document_processing.tasks import process_statement, start_statement_processing_async
from .models import Statement, StatementPage
from transactions.models import Transaction

logger = logging.getLogger(__name__)

AUDIT_EXPORT_COLUMNS = (
	("statement_id", "Statement ID"),
	("statement_file", "Statement file"),
	("statement_source", "Statement source"),
	("statement_sha256", "Statement SHA-256"),
	("statement_status", "Statement status"),
	("uploaded_at", "Uploaded at"),
	("uploaded_by", "Uploaded by"),
	("transaction_id", "Transaction ID"),
	("transaction_date", "Posting date"),
	("value_date", "Value date"),
	("member_id", "Matched member ID"),
	("member_name", "Member name"),
	("payer_name", "Payer name"),
	("national_id", "National ID"),
	("membership_number", "Membership number"),
	("phone", "Phone"),
	("account_number", "Account number"),
	("description", "Description"),
	("debit", "Debit"),
	("credit", "Credit"),
	("balance", "Balance"),
	("reference", "Reference"),
	("channel_reference", "Channel reference"),
	("source_page", "Source page"),
	("source_row", "Source row"),
	("raw_text", "Raw extracted text"),
	("extraction_method", "Extraction method"),
	("confidence", "Extraction confidence"),
	("extraction_warnings", "Extraction warnings"),
	("review_status", "Review status"),
	("reviewed_at", "Reviewed at"),
	("reviewed_by", "Reviewed by"),
	("page_id", "Page record ID"),
	("page_number", "Page number"),
	("page_status", "Page status"),
	("page_method", "Page extraction method"),
	("page_confidence", "Page confidence"),
	("page_error", "Page processing note"),
	("page_extracted_text", "Page extracted text"),
	("page_processed_at", "Page processed at"),
	("record_type", "Record type"),
)


def _export_text(value):
	if value is None:
		return ""
	if hasattr(value, "isoformat"):
		return value.isoformat()
	if isinstance(value, Decimal):
		return format(value, "f")
	if isinstance(value, (list, dict)):
		return json.dumps(value, ensure_ascii=False, sort_keys=True)
	return str(value)


def _audit_export_records(statement):
	uploader = statement.uploaded_by.get_full_name() or statement.uploaded_by.username if statement.uploaded_by else ""
	uploaded_at = statement.uploaded_at.isoformat() if statement.uploaded_at else ""
	pages = {page.page_number: page for page in statement.pages.all()}
	for item in statement.transactions.select_related("member", "reviewed_by").order_by("transaction_date", "pk"):
		reviewer = item.reviewed_by.get_full_name() or item.reviewed_by.username if item.reviewed_by else ""
		page = pages.get(item.source_page)
		yield {
			"statement_id": statement.pk,
			"statement_file": statement.original_name,
			"statement_source": statement.source,
			"statement_sha256": statement.sha256,
			"statement_status": statement.get_status_display(),
			"uploaded_at": uploaded_at,
			"uploaded_by": uploader,
			"transaction_id": item.pk,
			"transaction_date": item.transaction_date,
			"value_date": item.value_date,
			"member_id": item.member_id,
			"member_name": item.member_name,
			"payer_name": item.payer_name,
			"national_id": item.national_id,
			"membership_number": item.membership_number,
			"phone": item.phone,
			"account_number": item.account_number,
			"description": item.description,
			"debit": item.debit,
			"credit": item.credit,
			"balance": item.balance,
			"reference": item.reference,
			"channel_reference": item.channel_reference,
			"source_page": item.source_page,
			"source_row": item.source_row,
			"raw_text": item.raw_text,
			"extraction_method": item.get_extraction_method_display(),
			"confidence": item.confidence,
			"extraction_warnings": item.extraction_warnings,
			"review_status": item.get_review_status_display(),
			"reviewed_at": item.reviewed_at,
			"reviewed_by": reviewer,
			"page_id": page.pk if page else "",
			"page_number": page.page_number if page else "",
			"page_status": page.get_status_display() if page else "",
			"page_method": page.get_method_display() if page else "",
			"page_confidence": page.confidence if page else "",
			"page_error": page.error if page else "",
			"page_extracted_text": page.extracted_text if page else "",
			"page_processed_at": page.processed_at if page else "",
			"record_type": "transaction",
		}


def _audit_page_records(statement):
	for page in statement.pages.order_by("page_number"):
		yield {
			"page_id": page.pk,
			"page_number": page.page_number,
			"page_status": page.get_status_display(),
			"page_method": page.get_method_display(),
			"page_confidence": page.confidence,
			"page_error": page.error,
			"page_extracted_text": page.extracted_text,
			"page_processed_at": page.processed_at,
			"record_type": "page",
		}


def _audit_csv(statement, records):
	response = HttpResponse(content_type="text/csv; charset=utf-8")
	response.write("\ufeff")
	writer = csv.writer(response)
	writer.writerow([label for _, label in AUDIT_EXPORT_COLUMNS])
	for record in records:
		writer.writerow([_export_text(record[key]) for key, _ in AUDIT_EXPORT_COLUMNS])
	for page_record in _audit_page_records(statement):
		record = {key: "" for key, _ in AUDIT_EXPORT_COLUMNS}
		record.update(page_record)
		record.update({
			"statement_id": statement.pk,
			"statement_file": statement.original_name,
			"statement_source": statement.source,
			"statement_sha256": statement.sha256,
			"statement_status": statement.get_status_display(),
		})
		writer.writerow([_export_text(record[key]) for key, _ in AUDIT_EXPORT_COLUMNS])
	return response


def _audit_xlsx(statement, records):
	workbook = Workbook()
	workbook.properties.creator = "SACCO Intelligence"
	workbook.properties.title = f"Audit export - {statement.original_name}"
	metadata = workbook.active
	metadata.title = "Statement"
	metadata.append(["Statement audit export", ""])
	metadata.append(["Statement ID", statement.pk])
	metadata.append(["File", statement.original_name])
	metadata.append(["Source", statement.source or "Not specified"])
	metadata.append(["SHA-256", statement.sha256 or ""])
	metadata.append(["Status", statement.get_status_display()])
	metadata.append(["Uploaded at", _export_text(statement.uploaded_at)])
	metadata.append(["Transactions", len(records)])
	metadata.append(["Pages", statement.pages.count()])
	metadata.append(["Exported at", timezone.now().isoformat()])
	metadata.column_dimensions["A"].width = 24
	metadata.column_dimensions["B"].width = 64
	metadata["A1"].font = Font(bold=True, color="FFFFFF", size=14)
	metadata["A1"].fill = PatternFill("solid", fgColor="12243A")
	metadata["B1"].fill = PatternFill("solid", fgColor="12243A")

	worksheet = workbook.create_sheet("Transactions")
	labels = [label for _, label in AUDIT_EXPORT_COLUMNS]
	worksheet.append(labels)
	for cell in worksheet[1]:
		cell.font = Font(bold=True, color="FFFFFF")
		cell.fill = PatternFill("solid", fgColor="12243A")
		cell.alignment = Alignment(vertical="top", wrap_text=True)
	for record in records:
		worksheet.append([_export_text(record[key]) for key, _ in AUDIT_EXPORT_COLUMNS])
	for column_cells in worksheet.columns:
		column_letter = column_cells[0].column_letter
		worksheet.column_dimensions[column_letter].width = min(
			max(max(len(str(cell.value or "")) for cell in column_cells[:100]) + 2, 14), 42
		)
	for row in worksheet.iter_rows(min_row=2):
		for cell in row:
			cell.data_type = "s"
			cell.alignment = Alignment(vertical="top", wrap_text=cell.column in {18, 26, 29})
	worksheet.freeze_panes = "A2"
	worksheet.auto_filter.ref = worksheet.dimensions
	page_sheet = workbook.create_sheet("Pages")
	page_fields = (
		("page_id", "Page record ID"),
		("page_number", "Page number"),
		("page_status", "Page status"),
		("page_method", "Extraction method"),
		("page_confidence", "Confidence"),
		("page_error", "Processing note"),
		("page_extracted_text", "Extracted page text"),
		("page_processed_at", "Processed at"),
	)
	page_sheet.append([label for _, label in page_fields])
	for cell in page_sheet[1]:
		cell.font = Font(bold=True, color="FFFFFF")
		cell.fill = PatternFill("solid", fgColor="12243A")
	for page_record in _audit_page_records(statement):
		page_sheet.append([_export_text(page_record.get(key)) for key, _ in page_fields])
	for column_cells in page_sheet.columns:
		column_letter = column_cells[0].column_letter
		page_sheet.column_dimensions[column_letter].width = 64 if column_letter in {"F", "G"} else 20
	for row in page_sheet.iter_rows(min_row=2):
		for cell in row:
			cell.data_type = "s"
			cell.alignment = Alignment(vertical="top", wrap_text=True)
	page_sheet.freeze_panes = "A2"
	page_sheet.auto_filter.ref = page_sheet.dimensions
	output = io.BytesIO()
	workbook.save(output)
	return output.getvalue()


def _audit_pdf(statement, records):
	output = io.BytesIO()
	document = SimpleDocTemplate(
		output,
		pagesize=landscape(A4),
		leftMargin=12 * mm,
		rightMargin=12 * mm,
		topMargin=12 * mm,
		bottomMargin=14 * mm,
		title=f"Audit export - {statement.original_name}",
		author="SACCO Intelligence",
	)
	styles = getSampleStyleSheet()
	styles.add(ParagraphStyle(name="AuditTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=17, leading=20, textColor=colors.HexColor("#12243A"), alignment=TA_LEFT, spaceAfter=5))
	styles.add(ParagraphStyle(name="AuditMeta", parent=styles["Normal"], fontSize=8, leading=11, textColor=colors.HexColor("#44536A"), spaceAfter=2))
	styles.add(ParagraphStyle(name="AuditCell", parent=styles["BodyText"], fontSize=6.4, leading=8, textColor=colors.HexColor("#19283B"), wordWrap="CJK"))
	styles.add(ParagraphStyle(name="AuditHead", parent=styles["AuditCell"], fontName="Helvetica-Bold", fontSize=6.5, leading=8, textColor=colors.white))
	story = [Paragraph("Statement audit ledger", styles["AuditTitle"])]
	uploader = statement.uploaded_by.get_full_name() or statement.uploaded_by.username if statement.uploaded_by else "Not recorded"
	for label, value in (
		("Statement", f"#{statement.pk} · {statement.original_name}"),
		("Source", statement.source or "Not specified"),
		("SHA-256", statement.sha256 or "Not available"),
		("Status / uploaded", f"{statement.get_status_display()} · {_export_text(statement.uploaded_at)} · {uploader}"),
		("Transactions / export time", f"{len(records)} · {_export_text(timezone.now())}"),
	):
		story.append(Paragraph(f"<b>{label}:</b> {html_escape(str(value))}", styles["AuditMeta"]))
	story.append(Spacer(1, 5 * mm))
	page_records = list(_audit_page_records(statement))
	if page_records:
		story.append(Paragraph("Page extraction evidence", styles["Heading2"]))
		page_data = [[Paragraph(label, styles["AuditHead"]) for label in ("Page", "Status / method", "Confidence", "Processing note", "Extracted page text")]]
		for page in page_records:
			page_data.append([
				Paragraph(_export_text(page["page_number"]), styles["AuditCell"]),
				Paragraph(f"{html_escape(str(page['page_status']))}<br/>{html_escape(str(page['page_method']))}", styles["AuditCell"]),
				Paragraph(_export_text(page["page_confidence"]), styles["AuditCell"]),
				Paragraph(html_escape(str(page["page_error"] or "-")), styles["AuditCell"]),
				Paragraph(html_escape(str(page["page_extracted_text"] or "-")), styles["AuditCell"]),
			])
		page_table = LongTable(page_data, colWidths=[13 * mm, 33 * mm, 20 * mm, 52 * mm, 155 * mm], repeatRows=1, splitByRow=1)
		page_table.setStyle(TableStyle([
			("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#28665D")),
			("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D6DEE8")),
			("VALIGN", (0, 0), (-1, -1), "TOP"),
			("LEFTPADDING", (0, 0), (-1, -1), 4),
			("RIGHTPADDING", (0, 0), (-1, -1), 4),
			("TOPPADDING", (0, 0), (-1, -1), 4),
			("BOTTOMPADDING", (0, 0), (-1, -1), 4),
		]))
		story.extend([page_table, Spacer(1, 5 * mm), Paragraph("Transaction ledger", styles["Heading2"])])

	labels = ["Transaction", "Dates and member", "Description and references", "Amounts", "Extraction evidence", "Review and source"]
	data = [[Paragraph(label, styles["AuditHead"]) for label in labels]]
	for record in records:
		member_parts = [f"Member record: {record['member_id']}" if record["member_id"] else "", record["member_name"], record["national_id"], record["membership_number"], record["phone"], record["account_number"]]
		reference_parts = [record["description"], f"Payer: {record['payer_name']}" if record["payer_name"] else "", f"Reference: {record['reference']}" if record["reference"] else "", f"Channel: {record['channel_reference']}" if record["channel_reference"] else ""]
		extraction_parts = [f"Method: {record['extraction_method']}", f"Confidence: {_export_text(record['confidence'])}%", f"Warnings: {_export_text(record['extraction_warnings'])}", f"Raw: {record['raw_text']}"]
		review_parts = [f"Status: {record['review_status']}", f"By: {record['reviewed_by']}", f"At: {_export_text(record['reviewed_at'])}", f"Page / row: {record['source_page']} / {record['source_row']}"]
		values = [
			f"#{record['transaction_id']}",
			f"Posting: {_export_text(record['transaction_date'])}<br/>Value: {_export_text(record['value_date'])}<br/>{'<br/>'.join(html_escape(str(value)) for value in member_parts if value)}",
			"<br/>".join(html_escape(str(value)) for value in reference_parts if value),
			f"Debit: {_export_text(record['debit'])}<br/>Credit: {_export_text(record['credit'])}<br/>Balance: {_export_text(record['balance'])}",
			"<br/>".join(html_escape(str(value)) for value in extraction_parts if value),
			"<br/>".join(html_escape(str(value)) for value in review_parts),
		]
		data.append([Paragraph(value or "-", styles["AuditCell"]) for value in values])
	table = LongTable(data, colWidths=[19 * mm, 43 * mm, 57 * mm, 26 * mm, 73 * mm, 48 * mm], repeatRows=1, splitByRow=1)
	table.setStyle(TableStyle([
		("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#12243A")),
		("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D6DEE8")),
		("VALIGN", (0, 0), (-1, -1), "TOP"),
		("LEFTPADDING", (0, 0), (-1, -1), 4),
		("RIGHTPADDING", (0, 0), (-1, -1), 4),
		("TOPPADDING", (0, 0), (-1, -1), 4),
		("BOTTOMPADDING", (0, 0), (-1, -1), 4),
		("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F4F7FA")]),
	]))
	story.append(table)
	document.build(story)
	return output.getvalue()


def html_escape(value):
	from xml.sax.saxutils import escape

	return escape(value).replace("\n", "<br/>")


def _refresh_statement_review_status(statement):
	needs_review = statement.pages.filter(
		status__in=[StatementPage.Status.NEEDS_OCR, StatementPage.Status.NEEDS_REVIEW, StatementPage.Status.FAILED]
	).exists() or statement.transactions.filter(
		review_status__in=[Transaction.ReviewStatus.PENDING, Transaction.ReviewStatus.REJECTED]
	).exists()
	if needs_review and statement.status not in {Statement.Status.PENDING, Statement.Status.PROCESSING, Statement.Status.FAILED}:
		statement.status = Statement.Status.NEEDS_REVIEW
		statement.save(update_fields=["status"])
	elif not needs_review and statement.status == Statement.Status.NEEDS_REVIEW:
		statement.status = Statement.Status.PROCESSED
		statement.save(update_fields=["status"])


def _resolve_transaction_review_page(item):
	if item.source_page is not None:
		page = StatementPage.objects.filter(
			statement=item.statement,
			page_number=item.source_page,
			status=StatementPage.Status.NEEDS_REVIEW,
		).first()
		if page and not Transaction.objects.filter(
			statement=item.statement,
			source_page=item.source_page,
			review_status__in=[Transaction.ReviewStatus.PENDING, Transaction.ReviewStatus.REJECTED],
		).exists():
			page.status = StatementPage.Status.EXTRACTED
			page.error = ""
			page.save(update_fields=["status", "error"])
	_refresh_statement_review_status(item.statement)


@role_required("administrator", "accounts")
def upload(request):
	if request.method == "POST":
		uploads = request.FILES.getlist("files")
		if not uploads:
			messages.error(request, "Choose at least one PDF statement to upload.")
			return redirect("statements:upload")
		source_name = request.POST.get("source", "").strip()
		if len(source_name) > 160:
			messages.error(request, "Source names must be 160 characters or fewer.")
			return redirect("statements:upload")

		hashed_uploads = []
		for uploaded_file in uploads:
			if Path(uploaded_file.name).suffix.lower() != ".pdf":
				messages.error(request, f"{uploaded_file.name} is not a PDF.")
				return redirect("statements:upload")
			if uploaded_file.read(5) != b"%PDF-":
				messages.error(request, f"{uploaded_file.name} does not contain a valid PDF signature.")
				return redirect("statements:upload")
			uploaded_file.seek(0)
			digest = hashlib.sha256()
			for chunk in uploaded_file.chunks():
				digest.update(chunk)
			uploaded_file.seek(0)
			hashed_uploads.append((uploaded_file, digest.hexdigest()))

		added = 0
		skipped = 0
		created_ids = []
		with transaction.atomic():
			known_hashes = set(
				Statement.objects.filter(sha256__in=[digest for _, digest in hashed_uploads])
				.values_list("sha256", flat=True)
			)
			for uploaded_file, digest in hashed_uploads:
				if digest in known_hashes:
					skipped += 1
					continue
				statement = Statement.objects.create(
					file=uploaded_file,
					original_name=Path(uploaded_file.name).name,
					sha256=digest,
					source=source_name,
					status=Statement.Status.PROCESSING,
					uploaded_by=request.user,
				)
				created_ids.append(statement.pk)
				known_hashes.add(digest)
				added += 1

		if added:
			queue_failures = 0
			for statement_id in created_ids:
				try:
					start_statement_processing_async(statement_id)
				except (RuntimeError, OSError):
					statement = Statement.objects.get(pk=statement_id)
					try:
						with statement.file.open("rb") as source:
							valid_pdf = source.read(5) == b"%PDF-"
					except OSError:
						valid_pdf = False
					if valid_pdf:
						try:
							with pymupdf.open(statement.file.path) as pdf:
								valid_pdf = pdf.page_count > 0
						except (pymupdf.FileDataError, OSError):
							valid_pdf = False
					if valid_pdf:
						process_statement(statement_id)
						statement.refresh_from_db()
						if statement.status == Statement.Status.FAILED:
							queue_failures += 1
							logger.exception("Could not queue or process statement %s", statement_id)
					else:
						queue_failures += 1
						statement.status = Statement.Status.FAILED
						statement.processing_error = "The archived file is not a valid PDF. Re-upload an unlocked PDF."
						statement.save(update_fields=["status", "processing_error"])
						logger.error("Could not queue statement %s because its stored file is not a valid PDF", statement_id)
			if queue_failures:
				messages.warning(
					request,
					f"{added} statement{'s' if added != 1 else ''} archived; {queue_failures} could not be queued. Start Redis and retry from the statement record.",
				)
			else:
				messages.success(request, f"{added} statement{'s' if added != 1 else ''} added to archive and processing started immediately.")
		if skipped:
			messages.warning(request, f"{skipped} exact duplicate statement{'s' if skipped != 1 else ''} skipped.")
		record_event(
			request,
			"statement.upload",
			details={"created_count": added, "duplicate_count": skipped, "statement_ids": created_ids},
		)
		return redirect("dashboard:index")

	return render(request, "statements/upload.html")


@login_required
def progress(request, statement_id):
	statement = get_object_or_404(Statement, pk=statement_id)
	pages = list(
		statement.pages.order_by("page_number")
		.values("page_number", "status", "error", "processed_at")
	)
	return JsonResponse({
		"id": statement.pk,
		"status": statement.status,
		"status_label": statement.get_status_display(),
		"page_count": statement.page_count,
		"processed_pages": statement.processed_pages,
		"transaction_count": statement.transactions.count(),
		"processing_error": statement.processing_error,
		"pages": pages,
	})


@login_required
def detail(request, statement_id):
	statement = get_object_or_404(Statement, pk=statement_id)
	if request.method == "POST":
		action = request.POST.get("action")
		if action in {"approve_page", "reject_page", "reprocess_page"}:
			if not (request.user.role in {"administrator", "accounts"} or request.user.is_superuser):
				return redirect("accounts:login")
			page = get_object_or_404(StatementPage, pk=request.POST.get("page_id"), statement=statement)
			if action == "approve_page":
				page.status = StatementPage.Status.EXTRACTED
				page.error = ""
				page.save(update_fields=["status", "error"])
				_refresh_statement_review_status(statement)
				messages.success(request, f"Page {page.page_number} marked acceptable.")
			elif action == "reject_page":
				page.error = "Reviewer marked this page not acceptable."
				page.save(update_fields=["error"])
				_refresh_statement_review_status(statement)
				messages.warning(request, f"Page {page.page_number} remains under review.")
			else:
				try:
					process_statement.delay(statement.pk, page.page_number)
				except OperationalError:
					process_statement(statement.pk, page.page_number)
					messages.success(request, f"Page {page.page_number} was re-extracted.")
				else:
					messages.success(request, f"Page {page.page_number} extraction has been queued.")
		else:
			if not (request.user.role in {"administrator", "accounts"} or request.user.is_superuser):
				return redirect("accounts:login")
			item = get_object_or_404(Transaction, pk=request.POST.get("transaction_id"), statement=statement)
			action = request.POST.get("action")
			if action == "approve":
				item.review_status = Transaction.ReviewStatus.APPROVED
				item.reviewed_at = timezone.now()
				item.reviewed_by = request.user
				item.save(update_fields=["review_status", "reviewed_at", "reviewed_by"])
				_resolve_transaction_review_page(item)
				messages.success(request, "Transaction approved.")
			elif action == "reject":
				item.review_status = Transaction.ReviewStatus.REJECTED
				item.reviewed_at = timezone.now()
				item.reviewed_by = request.user
				item.save(update_fields=["review_status", "reviewed_at", "reviewed_by"])
				_refresh_statement_review_status(statement)
				messages.warning(request, "Transaction marked for correction.")
			elif action == "save_edit":
				from document_processing.models import ExtractionCorrection

				for field in ("member_name", "national_id", "membership_number", "phone", "account_number", "reference", "channel_reference", "description", "payer_name"):
					if field in request.POST:
						corrected_value = request.POST.get(field, "").strip()
						incorrect_value = str(getattr(item, field, "") or "")
						setattr(item, field, corrected_value)
						if incorrect_value != corrected_value:
							ExtractionCorrection.objects.create(
								statement=statement,
								transaction=item,
								field_name=field,
								incorrect_value=incorrect_value,
								corrected_value=corrected_value,
								reviewer=request.user,
							)
				for field in ("transaction_date", "value_date"):
					value = request.POST.get(field, "").strip()
					setattr(item, field, date.fromisoformat(value) if value else None)
				for field in ("debit", "credit", "balance"):
					value = request.POST.get(field, "").strip()
					try:
						setattr(item, field, Decimal(value) if value else None)
					except (InvalidOperation, ValueError):
						setattr(item, field, None)
				item.review_status = Transaction.ReviewStatus.APPROVED
				item.reviewed_at = timezone.now()
				item.reviewed_by = request.user
				item.save()
				_resolve_transaction_review_page(item)
				messages.success(request, "Transaction corrected and approved.")
			record_event(request, "statement.transaction_review", statement, {"transaction_id": item.pk, "action": action})
		if request.GET.get("review") == "1":
			return redirect(f"{request.path}?review=1")
		return redirect("statements:detail", statement_id=statement.pk)

	record_event(request, "statement.view", statement)
	review_only = request.GET.get("review") == "1"
	review_transactions = []
	for item in statement.transactions.exclude(review_status=Transaction.ReviewStatus.NOT_REQUIRED).exclude(review_status=Transaction.ReviewStatus.APPROVED).select_related("member"):
		if item.review_status in {Transaction.ReviewStatus.PENDING, Transaction.ReviewStatus.REJECTED}:
			review_transactions.append(item)
	for item in statement.transactions.filter(review_status=Transaction.ReviewStatus.NOT_REQUIRED, confidence__lt=80):
		item.review_status = Transaction.ReviewStatus.PENDING
		item.save(update_fields=["review_status"])
		review_transactions.append(item)

	review_pages = statement.pages.filter(
		status__in=[StatementPage.Status.NEEDS_OCR, StatementPage.Status.NEEDS_REVIEW, StatementPage.Status.FAILED]
	)
	page_obj = Paginator(
		statement.pages.exclude(
			status__in=[StatementPage.Status.NEEDS_OCR, StatementPage.Status.NEEDS_REVIEW, StatementPage.Status.FAILED]
		),
		25,
	).get_page(request.GET.get("page"))
	return render(
		request,
		"statements/detail.html",
		{
			"statement": statement,
			"pages": page_obj,
			"review_pages": review_pages,
			"review_transactions": review_transactions,
			"review_only": review_only,
		},
	)


@login_required
def export_audit(request, statement_id, export_format):
	statement = get_object_or_404(Statement, pk=statement_id)
	if export_format not in {"csv", "xlsx", "pdf"}:
		raise Http404("Unsupported audit export format.")
	records = list(_audit_export_records(statement))
	filename = slugify(Path(statement.original_name).stem) or f"statement-{statement.pk}"
	if export_format == "csv":
		response = _audit_csv(statement, records)
		extension = "csv"
	elif export_format == "xlsx":
		response = HttpResponse(
			_audit_xlsx(statement, records),
			content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
		)
		extension = "xlsx"
	else:
		response = HttpResponse(_audit_pdf(statement, records), content_type="application/pdf")
		extension = "pdf"
	response["Content-Disposition"] = f'attachment; filename="{filename}-audit.{extension}"'
	record_event(
		request,
		"statement.audit_export",
		statement,
		{"format": export_format, "transaction_count": len(records)},
	)
	return response


@login_required
def source(request, statement_id):
	statement = get_object_or_404(Statement, pk=statement_id)
	record_event(request, "statement.source_view", statement)
	return FileResponse(
		statement.file.open("rb"),
		content_type="application/pdf",
		as_attachment=False,
		filename=statement.original_name,
	)


@role_required("administrator", "accounts")
@require_POST
def retry(request, statement_id):
	statement = get_object_or_404(Statement, pk=statement_id)
	if statement.status not in {
		Statement.Status.PENDING,
		Statement.Status.FAILED,
	}:
		messages.error(request, "This statement is not currently eligible for retry.")
		return redirect("statements:detail", statement_id=statement.pk)

	statement.status = Statement.Status.PROCESSING
	statement.processing_error = ""
	statement.save(update_fields=["status", "processing_error"])
	queued = False
	processed_locally = False
	try:
		start_statement_processing_async(statement.pk)
		queued = True
		messages.success(request, "Statement processing started immediately.")
	except (RuntimeError, OSError):
		try:
			with statement.file.open("rb") as source:
				valid_pdf = source.read(5) == b"%PDF-"
		except OSError:
			valid_pdf = False
		if valid_pdf:
			logger.warning("Redis unavailable; processing statement %s synchronously", statement.pk)
			process_statement(statement.pk)
			processed_locally = True
			statement.refresh_from_db()
			if statement.status == Statement.Status.FAILED:
				messages.error(request, "Redis is unavailable and local processing failed. Review the statement errors.")
			else:
				messages.success(request, "Redis is unavailable, so the statement was processed locally.")
		else:
			statement.status = Statement.Status.FAILED
			statement.processing_error = "The archived file is not a valid PDF."
			statement.save(update_fields=["status", "processing_error"])
			messages.error(request, "Redis is unavailable and the archived file is not a valid PDF.")
	record_event(request, "statement.retry", statement, {"queued": queued, "processed_locally": processed_locally})
	return redirect("statements:detail", statement_id=statement.pk)
