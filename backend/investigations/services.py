import re
from difflib import SequenceMatcher

from django.db.models import F, Q, Value
from django.db.models.functions import Lower, Replace
from django.utils import timezone

from transactions.models import Transaction


TRANSACTION_FIELDS = (
	"member_name",
	"national_id",
	"membership_number",
	"phone",
	"account_number",
	"reference",
	"channel_reference",
	"description",
)
IDENTIFIER_FIELD = {
	"national_id": "national_id",
	"membership": "membership_number",
	"phone": "phone",
	"account": "account_number",
}


def _normalize(value):
	return re.sub(r"[^a-z0-9]", "", (value or "").casefold())


def _compact_expression(field):
	expression = Lower(F(field))
	for character in (" ", "#", "-", "/", "(", ")", ".", "+"):
		expression = Replace(expression, Value(character), Value(""))
	return expression


def _field_query(field, value, compact_value):
	query = Q(**{f"{field}__icontains": value})
	if compact_value:
		alias = f"compact_{field}"
		query |= Q(**{f"{alias}__icontains": compact_value})
	return query


def _transactions_for_identifier(identifier, investigation):
	value = identifier.get("value", "").strip()
	if not value:
		return Transaction.objects.none()
	kind = identifier.get("kind", "other")
	compact_value = _normalize(value)
	queryset = Transaction.objects.all()
	if kind == "name":
		query = Q(member_name__icontains=value)
	elif kind in IDENTIFIER_FIELD:
		field = IDENTIFIER_FIELD[kind]
		queryset = queryset.annotate(**{f"compact_{field}": _compact_expression(field)})
		query = _field_query(field, value, compact_value)
	else:
		query = Q()
		annotations = {f"compact_{field}": _compact_expression(field) for field in TRANSACTION_FIELDS}
		queryset = queryset.annotate(**annotations)
		for field in TRANSACTION_FIELDS:
			query |= _field_query(field, value, compact_value)
	if investigation.period_start:
		queryset = queryset.filter(transaction_date__gte=investigation.period_start)
	if investigation.period_end:
		queryset = queryset.filter(transaction_date__lte=investigation.period_end)
	return queryset.filter(query).select_related("statement").distinct()


def _name_conflict(expected, observed):
	if not expected or not observed:
		return False
	expected_tokens = sorted(re.findall(r"[a-z0-9]+", expected.casefold()))
	observed_tokens = sorted(re.findall(r"[a-z0-9]+", observed.casefold()))
	expected_compact = "".join(expected_tokens)
	observed_compact = "".join(observed_tokens)
	similarity = SequenceMatcher(None, expected_compact, observed_compact).ratio() * 100
	from system_settings.models import SystemSetting
	threshold = SystemSetting.get_solo().fuzzy_name_threshold
	return similarity < threshold


def _identifier_conflict(identifiers, transaction):
	observed = {
		"national_id": transaction.national_id,
		"membership": transaction.membership_number,
		"phone": transaction.phone,
		"account": transaction.account_number,
	}
	for kind, actual in observed.items():
		expected = {_normalize(item.get("value", "")) for item in identifiers if item.get("kind") == kind}
		if expected and actual and _normalize(actual) not in expected:
			return True
	return False


def run_investigation(investigation):
	from .models import Investigation, InvestigationMatch, InvestigationSubject

	investigation.status = Investigation.Status.PROCESSING
	investigation.error_message = ""
	investigation.processed_members = 0
	investigation.found_members = 0
	investigation.transaction_matches = 0
	investigation.save(
		update_fields=[
			"status", "error_message", "processed_members", "found_members", "transaction_matches", "updated_at",
		]
	)

	for subject in investigation.subjects.all().iterator(chunk_size=100):
		try:
			matches = {}
			for identifier in subject.identifiers:
				label = identifier.get("label", identifier.get("kind", "Identifier"))
				for transaction in _transactions_for_identifier(identifier, investigation).iterator(chunk_size=500):
					match = matches.setdefault(transaction.pk, {"transaction": transaction, "identifiers": []})
					entry = {"kind": identifier.get("kind", "other"), "label": label, "value": identifier.get("value", "")}
					if entry not in match["identifiers"]:
						match["identifiers"].append(entry)

			existing = {match.transaction_id: match for match in subject.matches.all()}
			to_create = []
			to_update = []
			conflict_count = 0
			for transaction_id, match_data in matches.items():
				transaction = match_data["transaction"]
				matched_identifiers = match_data["identifiers"]
				name_conflict = _name_conflict(subject.full_name, transaction.member_name)
				identifier_conflict = _identifier_conflict(subject.identifiers, transaction)
				conflict_count += bool(name_conflict or identifier_conflict)
				if transaction_id in existing:
					match = existing[transaction_id]
					match.matched_identifiers = matched_identifiers
					match.name_conflict = name_conflict
					match.identifier_conflict = identifier_conflict
					to_update.append(match)
				else:
					to_create.append(
						InvestigationMatch(
							subject=subject,
							transaction=transaction,
							matched_identifiers=matched_identifiers,
							name_conflict=name_conflict,
							identifier_conflict=identifier_conflict,
						)
					)
			if to_update:
				InvestigationMatch.objects.bulk_update(
					to_update,
					["matched_identifiers", "name_conflict", "identifier_conflict"],
					batch_size=500,
				)
			if to_create:
				InvestigationMatch.objects.bulk_create(to_create, batch_size=500)
			subject.transaction_count = len(matches)
			subject.conflict_count = conflict_count
			subject.status = InvestigationSubject.Status.FOUND if matches else InvestigationSubject.Status.NOT_FOUND
			subject.error_message = ""
			subject.processed_at = timezone.now()
			subject.save(
				update_fields=["transaction_count", "conflict_count", "status", "error_message", "processed_at"]
			)
		except Exception as exc:
			subject.status = InvestigationSubject.Status.FAILED
			subject.error_message = str(exc)
			subject.processed_at = timezone.now()
			subject.save(update_fields=["status", "error_message", "processed_at"])

		investigation.processed_members += 1
		investigation.save(update_fields=["processed_members", "updated_at"])

	investigation.found_members = investigation.subjects.filter(status=InvestigationSubject.Status.FOUND).count()
	investigation.transaction_matches = InvestigationMatch.objects.filter(subject__investigation=investigation).count()
	failed_subject = investigation.subjects.filter(status=InvestigationSubject.Status.FAILED).first()
	if failed_subject:
		investigation.status = Investigation.Status.FAILED
		investigation.error_message = f"{failed_subject.full_name or 'A subject'} could not be processed: {failed_subject.error_message}"
		investigation.completed_at = None
	else:
		investigation.status = Investigation.Status.COMPLETED
		investigation.error_message = ""
		investigation.completed_at = timezone.now()
	investigation.save(
		update_fields=["found_members", "transaction_matches", "status", "error_message", "completed_at", "updated_at"]
	)
	return investigation