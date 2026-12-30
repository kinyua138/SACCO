from django.contrib import admin

from .models import BackupRecord


@admin.register(BackupRecord)
class BackupRecordAdmin(admin.ModelAdmin):
	list_display = ("filename", "status", "byte_size", "sha256", "created_by", "started_at")
	list_filter = ("status", "kind")
	search_fields = ("filename", "sha256")
