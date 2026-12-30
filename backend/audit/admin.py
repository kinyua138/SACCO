from django.contrib import admin

from .models import AuditEvent


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
	list_display = ("created_at", "actor_label", "action", "target_type", "target_id", "remote_address")
	list_filter = ("action", "created_at")
	search_fields = ("actor_label", "action", "target_type", "target_id")
	readonly_fields = (
		"user", "actor_label", "action", "target_type", "target_id", "remote_address",
		"user_agent", "details", "created_at",
	)

	def has_add_permission(self, request):
		return False

	def has_change_permission(self, request, obj=None):
		return False

	def has_delete_permission(self, request, obj=None):
		return False
