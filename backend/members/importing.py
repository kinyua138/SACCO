import csv
import io
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

from .models import Member, MemberIdentifier

IMPORT_FIELDS = {
	"full_name": ("Full name", 200),
	"national_id": ("National ID", 100),
	"membership_number": ("SACCO membership number", 100),
	"phone": ("Telephone number", 40),
	"account_number": ("Account number", 100),
}
IDENTITY_FIELDS = ("national_id", "membership_number", "phone", "account_number")
CHUNK_SIZE = 500
MAX_RECORDED_ERRORS = 100


def _raw_rows(batch):
	with batch.file.open("rb") as source:
		if Path(batch.original_name).suffix.casefold() == ".csv":
			text_file = io.TextIOWrapper(source, encoding="utf-8-sig", newline="")
			try:
				yield from csv.reader(text_file)
			finally:
				text_file.detach()
		else:
			workbook = load_workbook(source, read_only=True, data_only=True)
			try:
				worksheet = workbook.active
				yield from worksheet.iter_rows(values_only=True)
			finally:
				workbook.close()


def _cell_text(value):
	if value is None:
		return ""
	if isinstance(value, (datetime, date)):
		return value.isoformat()
	if isinstance(value, float) and value.is_integer():
		return str(int(value))
	return str(value).strip()


def _unique_headers(row):
	seen = {}
	headers = []
	for index, value in enumerate(row):
		label = _cell_text(value) or f"Column {index + 1}"
		seen[label] = seen.get(label, 0) + 1
		headers.append(label if seen[label] == 1 else f"{label} ({seen[label]})")
	return headers


def read_preview(batch, limit=12):
	rows = iter(_raw_rows(batch))
	try:
		header = next(rows)
	except StopIteration as exc:
		raise ValueError("The uploaded file is empty.") from exc
	headers = _unique_headers(header)
	if not any(header.strip() for header in headers):
		raise ValueError("The first row must contain column headings.")
	sample = [[_cell_text(value) for value in row] for row in (next(rows, None) for _ in range(limit)) if row is not None]
	return headers, sample


def validate_mapping(mapping, alternate_columns, column_count):
	errors = []
	selected = []
	for field, index in mapping.items():
		if index is None:
			continue
		if not isinstance(index, int) or index < 0 or index >= column_count:
			errors.append(f"Invalid column selected for {IMPORT_FIELDS[field][0]}.")
		else:
			selected.append((field, index))
	selected_indexes = [index for _, index in selected]
	if len(selected_indexes) != len(set(selected_indexes)):
		errors.append("Each member field must use a different spreadsheet column.")
	if not any(mapping.get(field) is not None for field in ("full_name", *IDENTITY_FIELDS)) and not alternate_columns:
		errors.append("Map at least one name or identifier column before importing.")
	for index in alternate_columns:
		if not isinstance(index, int) or index < 0 or index >= column_count:
			errors.append("An alternative identifier column selection is invalid.")
		elif index in selected_indexes:
			errors.append("Alternative identifier columns cannot duplicate a mapped member field.")
	return errors


def import_members(batch, mapping, alternate_columns):
	rows = iter(_raw_rows(batch))
	next(rows, None)
	pending = []
	errors = []
	imported_count = 0
	skipped_count = 0
	total_rows = 0

	def flush():
		if not pending:
			return 0
		created = Member.objects.bulk_create([item[0] for item in pending], batch_size=CHUNK_SIZE)
		identifiers = [
			MemberIdentifier(member=member, kind=MemberIdentifier.Kind.OTHER, value=value)
			for member, (_, values) in zip(created, pending)
			for value in values
		]
		if identifiers:
			MemberIdentifier.objects.bulk_create(identifiers, batch_size=CHUNK_SIZE)
		count = len(created)
		pending.clear()
		return count

	for row_number, row in enumerate(rows, start=2):
		total_rows += 1
		values = {
			field: _cell_text(row[index]) if index is not None and index < len(row) else ""
			for field, index in mapping.items()
		}
		alternatives = [
			_cell_text(row[index]) for index in alternate_columns
			if index < len(row) and _cell_text(row[index])
		]
		if not any(values.values()) and not alternatives:
			skipped_count += 1
			continue
		if not values.get("full_name") and not any(values.get(field) for field in IDENTITY_FIELDS) and not alternatives:
			skipped_count += 1
			if len(errors) < MAX_RECORDED_ERRORS:
				errors.append({"row": row_number, "message": "Row has no name or identifier and was skipped."})
			continue
		too_long = [
			IMPORT_FIELDS[field][0]
			for field, value in values.items()
			if value and len(value) > IMPORT_FIELDS[field][1]
		]
		if any(len(value) > 160 for value in alternatives):
			too_long.append("Alternative identifier")
		if too_long:
			skipped_count += 1
			if len(errors) < MAX_RECORDED_ERRORS:
				errors.append({"row": row_number, "message": f"Value exceeds field limit: {', '.join(too_long)}."})
			continue
		member = Member(**values, import_batch=batch)
		pending.append((member, alternatives))
		if len(pending) >= CHUNK_SIZE:
			imported_count += flush()
	imported_count += flush()
	return {
		"total_rows": total_rows,
		"imported_count": imported_count,
		"skipped_count": skipped_count,
		"errors": errors,
	}