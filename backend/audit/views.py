from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator

from django.shortcuts import render

from accounts.decorators import role_required

from .models import AuditEvent


@role_required("administrator", "investigator")
def audit_index(request):
	events = AuditEvent.objects.select_related("user")
	action = request.GET.get("action", "").strip()
	if action:
		events = events.filter(action__icontains=action)
	page = Paginator(events, 50).get_page(request.GET.get("page"))
	return render(request, "audit/index.html", {"events": page, "action": action})
