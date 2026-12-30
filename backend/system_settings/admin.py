from django.contrib import admin

from .models import SystemSetting


@admin.register(SystemSetting)
class SystemSettingAdmin(admin.ModelAdmin):
	list_display = ("statement_retention_days", "audit_retention_days", "duplicate_confidence_threshold", "fuzzy_name_threshold", "mfa_required", "login_lockout_attempts")
