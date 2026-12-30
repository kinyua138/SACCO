from .models import AuditEvent


def record_event(request, action, target=None, details=None):
	user = getattr(request, "user", None)
	if not user or not user.is_authenticated:
		user = None
	actor_label = ""
	if user:
		actor_label = user.get_full_name().strip() or user.get_username()
	return AuditEvent.objects.create(
		user=user,
		actor_label=actor_label,
		action=action,
		target_type=target._meta.label_lower if target is not None else "",
		target_id=str(target.pk) if target is not None and target.pk is not None else "",
		remote_address=request.META.get("REMOTE_ADDR") or None,
		user_agent=request.META.get("HTTP_USER_AGENT", "")[:255],
		details=details or {},
	)