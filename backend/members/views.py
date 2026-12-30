import csv
import logging
from pathlib import Path
from zipfile import BadZipFile

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import DecimalField, F, Q, Sum, Value
from django.db.models.functions import Abs, Coalesce, Greatest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from openpyxl.utils.exceptions import InvalidFileException

from accounts.decorators import role_required
from audit.services import record_event
from search_engine.forms import UniversalSearchForm
from transactions.models import Transaction
from .importing import IMPORT_FIELDS, import_members, read_preview, validate_mapping
from .models import Member, MemberImportBatch

logger = logging.getLogger(__name__)
MAX_IMPORT_SIZE = 25 * 1024 * 1024


@role_required("administrator", "accounts")
def import_upload(request):
	if request.method == "POST":
		uploaded_file = request.FILES.get("file")
		if not uploaded_file:
			messages.error(request, "Choose a CSV or XLSX file.")
			return redirect("members:import_upload")
		if Path(uploaded_file.name).suffix.casefold() not in {".csv", ".xlsx"}:
			messages.error(request, "Only CSV and XLSX files are supported.")
			return redirect("members:import_upload")
		if uploaded_file.size > MAX_IMPORT_SIZE:
			messages.error(request, "Member import files must be 25 MB or smaller.")
			return redirect("members:import_upload")

		batch = MemberImportBatch.objects.create(
			file=uploaded_file,
			original_name=Path(uploaded_file.name).name,
			created_by=request.user,
		)
		record_event(request, "member_import.upload", batch, {"original_name": batch.original_name})
		try:
			read_preview(batch)
		except (BadZipFile, csv.Error, InvalidFileException, OSError, UnicodeDecodeError, ValueError):
			logger.exception("Could not preview member import %s", batch.pk)
			batch.status = MemberImportBatch.Status.FAILED
			batch.error_message = "The file could not be read as a valid CSV or XLSX table."
			batch.completed_at = timezone.now()
			batch.save(update_fields=["status", "error_message", "completed_at"])
		return redirect("members:import_detail", batch_id=batch.pk)

	return render(request, "members/import_upload.html")


@role_required("administrator", "accounts")
def import_detail(request, batch_id):
	batch = get_object_or_404(MemberImportBatch, pk=batch_id)
	headers = []
	sample_rows = []
	mapping_errors = []
	try:
		headers, sample_rows = read_preview(batch)
	except (BadZipFile, csv.Error, InvalidFileException, OSError, UnicodeDecodeError, ValueError):
		if batch.status != MemberImportBatch.Status.FAILED:
			logger.exception("Could not read member import preview %s", batch.pk)
			batch.status = MemberImportBatch.Status.FAILED
			batch.error_message = "The stored file could not be read for preview."
			batch.completed_at = timezone.now()
			batch.save(update_fields=["status", "error_message", "completed_at"])

	if request.method == "POST" and batch.status == MemberImportBatch.Status.MAPPING and headers:
		mapping = {}
		for field in IMPORT_FIELDS:
			selected = request.POST.get(f"column_{field}", "")
			try:
				mapping[field] = int(selected) if selected else None
			except ValueError:
				mapping[field] = -1
		alternate_columns = []
		for selected in request.POST.getlist("alternate_columns"):
			try:
				alternate_columns.append(int(selected))
			except ValueError:
				alternate_columns.append(-1)
		mapping_errors = validate_mapping(mapping, alternate_columns, len(headers))
		if not mapping_errors:
			try:
				with transaction.atomic():
					result = import_members(batch, mapping, alternate_columns)
					batch.mapping = {"fields": mapping, "alternate_columns": alternate_columns}
					batch.total_rows = result["total_rows"]
					batch.imported_count = result["imported_count"]
					batch.skipped_count = result["skipped_count"]
					batch.errors = result["errors"]
					batch.status = MemberImportBatch.Status.IMPORTED
					batch.completed_at = timezone.now()
					batch.save(
						update_fields=[
							"mapping", "total_rows", "imported_count", "skipped_count",
							"errors", "status", "completed_at",
						]
					)
			except Exception:
				logger.exception("Member import batch %s failed", batch.pk)
				batch.status = MemberImportBatch.Status.FAILED
				batch.error_message = "The import failed and no member rows were committed. Review the file and retry with a new batch."
				batch.completed_at = timezone.now()
				batch.save(update_fields=["status", "error_message", "completed_at"])
			else:
				record_event(
					request,
					"member_import.complete",
					batch,
					{"imported_count": batch.imported_count, "skipped_count": batch.skipped_count},
				)
				messages.success(request, f"Imported {batch.imported_count} member records.")
			return redirect("members:import_detail", batch_id=batch.pk)

	field_specs = [{"key": key, "label": value[0]} for key, value in IMPORT_FIELDS.items()]
	stored_mapping = batch.mapping.get("fields", {}) if isinstance(batch.mapping, dict) else {}
	selected_alternates = batch.mapping.get("alternate_columns", []) if isinstance(batch.mapping, dict) else []
	if request.method == "POST" and mapping_errors:
		stored_mapping = mapping
		selected_alternates = alternate_columns
	for field_spec in field_specs:
		field_spec["selected"] = stored_mapping.get(field_spec["key"], "")
	column_options = [
		{"index": index, "label": label, "selected_alternate": index in selected_alternates}
		for index, label in enumerate(headers)
	]
	return render(
		request,
		"members/import_detail.html",
		{
			"batch": batch,
			"headers": headers,
			"sample_rows": sample_rows,
			"column_options": column_options,
			"field_specs": field_specs,
			"stored_mapping": stored_mapping,
			"selected_alternates": selected_alternates,
			"mapping_errors": mapping_errors,
		},
	)


@login_required
def profile(request, member_id):
	member = get_object_or_404(Member.objects.prefetch_related("identifiers"), pk=member_id)
	record_event(request, "member.profile_view", member)
	form = UniversalSearchForm(request.GET or None)
	transactions = member.transactions.select_related("statement")
	query = ""
	if form.is_valid():
		data = form.cleaned_data
		query = data["q"].strip()
		if query:
			transactions = transactions.filter(
				Q(member_name__icontains=query)
				| Q(national_id__icontains=query)
				| Q(membership_number__icontains=query)
				| Q(phone__icontains=query)
				| Q(account_number__icontains=query)
				| Q(reference__icontains=query)
				| Q(channel_reference__icontains=query)
				| Q(description__icontains=query)
			)
		if data["start_date"]:
			transactions = transactions.filter(transaction_date__gte=data["start_date"])
		if data["end_date"]:
			transactions = transactions.filter(transaction_date__lte=data["end_date"])
		if data["min_amount"] is not None or data["max_amount"] is not None:
			amount_field = DecimalField(max_digits=18, decimal_places=2)
			transactions = transactions.annotate(
				profile_amount=Greatest(
					Coalesce(Abs(F("debit")), Value(0), output_field=amount_field),
					Coalesce(Abs(F("credit")), Value(0), output_field=amount_field),
				)
			)
			if data["min_amount"] is not None:
				transactions = transactions.filter(profile_amount__gte=data["min_amount"])
			if data["max_amount"] is not None:
				transactions = transactions.filter(profile_amount__lte=data["max_amount"])

	amount_field = DecimalField(max_digits=18, decimal_places=2)
	totals = member.transactions.aggregate(
		total_deposits=Coalesce(Sum("credit"), Value(0), output_field=amount_field),
		total_withdrawals=Coalesce(Sum("debit"), Value(0), output_field=amount_field),
	)
	page_obj = Paginator(transactions.order_by("transaction_date", "pk"), 50).get_page(request.GET.get("page"))
	return render(
		request,
		"members/profile.html",
		{
			"member": member,
			"verification_choices": Member.VerificationStatus.choices,
			"form": form,
			"query": query,
			"transactions": page_obj,
			"transaction_count": member.transactions.count(),
			"statement_count": member.transactions.values("statement_id").distinct().count(),
			**totals,
		},
	)


@role_required("administrator", "investigator")
@require_POST
def update_verification(request, member_id):
	member = get_object_or_404(Member, pk=member_id)
	previous_status = member.verification_status
	status = request.POST.get("status")
	if status not in Member.VerificationStatus.values:
		messages.error(request, "Select a valid verification status.")
		return redirect("members:profile", member_id=member.pk)
	member.verification_status = status
	member.verified_by = request.user if status == Member.VerificationStatus.VERIFIED else None
	member.verified_at = timezone.now() if status == Member.VerificationStatus.VERIFIED else None
	member.save(update_fields=["verification_status", "verified_by", "verified_at", "updated_at"])
	record_event(
		request,
		"member.verification_update",
		member,
		{"previous_status": previous_status, "new_status": status},
	)
	messages.success(request, "Member verification status updated.")
	return redirect("members:profile", member_id=member.pk)
