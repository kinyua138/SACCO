from datetime import date
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from kombu.exceptions import OperationalError

from accounts.decorators import role_required
from audit.services import record_event
from members.models import Member, MemberIdentifier, MemberImportBatch
from .models import Investigation, InvestigationMatch, InvestigationSubject
from .tasks import process_investigation

logger = logging.getLogger(__name__)


def _subject_identifiers(member):
	identifiers = []
	for kind, label, value in (
		("name", "Full name", member.full_name),
		("national_id", "National ID", member.national_id),
		("membership", "Membership number", member.membership_number),
		("phone", "Telephone", member.phone),
		("account", "Account number", member.account_number),
	):
		if value:
			identifiers.append({"kind": kind, "label": label, "value": value})
	kind_labels = {
		MemberIdentifier.Kind.NATIONAL_ID: ("national_id", "National ID"),
		MemberIdentifier.Kind.MEMBERSHIP: ("membership", "Membership number"),
		MemberIdentifier.Kind.PHONE: ("phone", "Telephone"),
		MemberIdentifier.Kind.ACCOUNT: ("account", "Account number"),
		MemberIdentifier.Kind.OTHER: ("other", "Alternative identifier"),
	}
	for identifier in member.identifiers.all():
		kind, label = kind_labels[identifier.kind]
		entry = {"kind": kind, "label": label, "value": identifier.value}
		if entry not in identifiers:
			identifiers.append(entry)
	return identifiers


def _optional_date(value):
	if not value:
		return None
	return date.fromisoformat(value)


@login_required
def index(request):
	investigations = Investigation.objects.select_related("created_by", "import_batch")
	page_obj = Paginator(investigations, 25).get_page(request.GET.get("page"))
	return render(request, "investigations/index.html", {"investigations": page_obj})


@role_required("administrator", "investigator", "accounts")
@require_POST
def create_from_import(request, batch_id):
	batch = get_object_or_404(MemberImportBatch, pk=batch_id, status=MemberImportBatch.Status.IMPORTED)
	title = request.POST.get("title", "").strip() or f"Transaction trace: {batch.original_name}"
	if len(title) > 200:
		messages.error(request, "Investigation titles must be 200 characters or fewer.")
		return redirect("members:import_detail", batch_id=batch.pk)
	try:
		period_start = _optional_date(request.POST.get("period_start", ""))
		period_end = _optional_date(request.POST.get("period_end", ""))
	except ValueError:
		messages.error(request, "Enter valid investigation dates.")
		return redirect("members:import_detail", batch_id=batch.pk)
	if period_start and period_end and period_start > period_end:
		messages.error(request, "Investigation end date must be on or after the start date.")
		return redirect("members:import_detail", batch_id=batch.pk)

	members = list(batch.members.prefetch_related("identifiers").order_by("pk"))
	if not members:
		messages.error(request, "This import batch has no member records to investigate.")
		return redirect("members:import_detail", batch_id=batch.pk)
	with transaction.atomic():
		investigation = Investigation.objects.create(
			title=title,
			status=Investigation.Status.QUEUED,
			import_batch=batch,
			created_by=request.user,
			period_start=period_start,
			period_end=period_end,
			total_members=len(members),
		)
		InvestigationSubject.objects.bulk_create(
			[
				InvestigationSubject(
					investigation=investigation,
					member=member,
					full_name=member.full_name,
					identifiers=_subject_identifiers(member),
				)
				for member in members
			],
			batch_size=500,
		)
	try:
		process_investigation.delay(investigation.pk)
	except OperationalError:
		logger.exception("Could not queue investigation %s", investigation.pk)
		investigation.error_message = "Redis is unavailable; start the worker services and retry this investigation."
		investigation.save(update_fields=["error_message", "updated_at"])
		messages.warning(request, "Investigation saved but not queued because Redis is unavailable.")
	else:
		messages.success(request, f"Investigation queued for {len(members)} members.")
	record_event(request, "investigation.create", investigation, {"member_count": len(members)})
	return redirect("investigations:detail", investigation_id=investigation.pk)


@login_required
def detail(request, investigation_id):
	investigation = get_object_or_404(Investigation, pk=investigation_id)
	subjects = investigation.subjects.select_related("member").order_by("full_name", "pk")
	page_obj = Paginator(subjects, 50).get_page(request.GET.get("page"))
	return render(
		request,
		"investigations/detail.html",
		{
			"investigation": investigation,
			"subjects": page_obj,
			"conflict_count": investigation.subjects.filter(conflict_count__gt=0).count(),
		},
	)


@login_required
def subject_detail(request, investigation_id, subject_id):
	investigation = get_object_or_404(Investigation, pk=investigation_id)
	subject = get_object_or_404(InvestigationSubject, pk=subject_id, investigation=investigation)
	matches = subject.matches.select_related("transaction", "transaction__statement")
	page_obj = Paginator(matches, 50).get_page(request.GET.get("page"))
	return render(
		request,
		"investigations/subject.html",
		{"investigation": investigation, "subject": subject, "matches": page_obj},
	)


@role_required("administrator", "investigator", "accounts")
@require_POST
def retry(request, investigation_id):
	investigation = get_object_or_404(Investigation, pk=investigation_id)
	if investigation.status not in {Investigation.Status.QUEUED, Investigation.Status.FAILED}:
		messages.error(request, "Only queued or failed investigations can be retried.")
		return redirect("investigations:detail", investigation_id=investigation.pk)
	investigation.status = Investigation.Status.QUEUED
	investigation.error_message = ""
	investigation.save(update_fields=["status", "error_message", "updated_at"])
	queued = False
	try:
		process_investigation.delay(investigation.pk)
	except OperationalError:
		logger.exception("Could not retry investigation %s", investigation.pk)
		messages.error(request, "Redis is unavailable. The investigation remains saved and can be retried later.")
	else:
		queued = True
		messages.success(request, "Investigation queued.")
	record_event(request, "investigation.retry", investigation, {"queued": queued})
	return redirect("investigations:detail", investigation_id=investigation.pk)


@role_required("administrator", "investigator")
@require_POST
def review_match(request, investigation_id, subject_id, match_id):
	match = get_object_or_404(
		InvestigationMatch.objects.select_related("subject"),
		pk=match_id,
		subject_id=subject_id,
		subject__investigation_id=investigation_id,
	)
	status = request.POST.get("status")
	if status not in {InvestigationMatch.ReviewStatus.CONFIRMED, InvestigationMatch.ReviewStatus.REJECTED}:
		messages.error(request, "Choose confirm or reject for this candidate match.")
		return redirect("investigations:subject", investigation_id=investigation_id, subject_id=subject_id)
	match.review_status = status
	match.reviewed_by = request.user
	match.reviewed_at = timezone.now()
	match.save(update_fields=["review_status", "reviewed_by", "reviewed_at"])
	record_event(
		request,
		"investigation.match_review",
		match,
		{"status": status, "subject_id": subject_id},
	)
	messages.success(request, "Candidate match review saved.")
	return redirect("investigations:subject", investigation_id=investigation_id, subject_id=subject_id)

# Create your views here.
