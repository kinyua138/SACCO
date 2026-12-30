import re
from decimal import Decimal

from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from audit.services import record_event
from system_settings.models import SystemSetting
from transactions.models import Transaction

from .models import DuplicateCandidate


def _normalize(value):
	return re.sub(r"[^a-z0-9]", "", (value or "").casefold())


@role_required("administrator", "investigator", "accounts")
def duplicate_index(request):
	threshold = SystemSetting.get_solo().duplicate_confidence_threshold
	if request.GET.get("scan") == "1":
		checked = set()
		transactions = Transaction.objects.exclude(reference="").order_by("-created_at")[:500]
		for left in transactions:
			for right in transactions:
				if left.pk >= right.pk:
					continue
				pair = tuple(sorted((left.pk, right.pk)))
				if pair in checked:
					continue
				checked.add(pair)
				confidence = 0
				reasons = []
				if left.reference and _normalize(left.reference) == _normalize(right.reference):
					confidence += 50
					reasons.append("Matching transaction reference")
				if left.transaction_date and left.transaction_date == right.transaction_date:
					confidence += 15
					reasons.append("Matching transaction date")
				if left.credit is not None and right.credit is not None and left.credit == right.credit:
					confidence += 20
					reasons.append("Matching credit")
				if left.debit is not None and right.debit is not None and left.debit == right.debit:
					confidence += 20
					reasons.append("Matching debit")
				if left.national_id and _normalize(left.national_id) == _normalize(right.national_id):
					confidence += 10
					reasons.append("Matching national ID")
				if confidence >= threshold:
					DuplicateCandidate.objects.update_or_create(
						transaction_a_id=pair[0], transaction_b_id=pair[1],
						defaults={"confidence": min(Decimal(confidence), Decimal("100")), "reasons": reasons},
					)
		record_event(request, "duplicates.scan", details={"scanned": len(checked), "threshold": threshold})
		messages.success(request, "Duplicate scan completed.")
		return redirect("duplicate_detection:index")
	candidates = DuplicateCandidate.objects.filter(status=DuplicateCandidate.Status.OPEN).select_related("transaction_a", "transaction_b")
	return render(request, "duplicate_detection/index.html", {"candidates": candidates[:100], "threshold": threshold})


@role_required("administrator", "investigator", "accounts")
@require_POST
def duplicate_resolve(request, candidate_id):
	candidate = get_object_or_404(DuplicateCandidate, pk=candidate_id)
	status = request.POST.get("status")
	if status not in DuplicateCandidate.Status.values:
		messages.error(request, "Choose a valid duplicate status.")
		return redirect("duplicate_detection:index")
	candidate.status = status
	candidate.resolved_by = request.user
	candidate.resolved_at = timezone.now()
	candidate.save(update_fields=["status", "resolved_by", "resolved_at"])
	record_event(request, "duplicates.resolve", details={"candidate_id": candidate.pk, "status": status})
	messages.success(request, "Duplicate status updated.")
	return redirect("duplicate_detection:index")
