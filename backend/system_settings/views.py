from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from accounts.decorators import role_required
from audit.services import record_event

from .models import SystemSetting


@role_required("administrator")
@require_http_methods(["GET", "POST"])
def settings_index(request):
	setting = SystemSetting.get_solo()
	if request.method == "POST":
		try:
			setting.statement_retention_days = max(30, int(request.POST.get("statement_retention_days", 3650)))
			setting.audit_retention_days = max(30, int(request.POST.get("audit_retention_days", 3650)))
			setting.duplicate_confidence_threshold = min(100, max(1, int(request.POST.get("duplicate_confidence_threshold", 80))))
			setting.fuzzy_name_threshold = min(100, max(1, int(request.POST.get("fuzzy_name_threshold", 82))))
			setting.mfa_required = request.POST.get("mfa_required") == "1"
			setting.login_lockout_attempts = min(20, max(3, int(request.POST.get("login_lockout_attempts", 5))))
			setting.save()
			record_event(request, "settings.update")
			messages.success(request, "System settings updated.")
			return redirect("system_settings:index")
		except (TypeError, ValueError):
			messages.error(request, "Enter valid numeric settings.")
	return render(request, "system_settings/index.html", {"setting": setting})
