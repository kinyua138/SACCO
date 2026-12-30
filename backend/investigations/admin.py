from django.contrib import admin

from .models import Investigation, InvestigationMatch, InvestigationSubject


@admin.register(Investigation)
class InvestigationAdmin(admin.ModelAdmin):
    list_display = ("title", "status", "total_members", "processed_members", "found_members", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("title", "import_batch__original_name")


@admin.register(InvestigationSubject)
class InvestigationSubjectAdmin(admin.ModelAdmin):
    list_display = ("full_name", "investigation", "status", "transaction_count", "conflict_count")
    list_filter = ("status",)
    search_fields = ("full_name", "investigation__title")


@admin.register(InvestigationMatch)
class InvestigationMatchAdmin(admin.ModelAdmin):
    list_display = ("subject", "transaction", "name_conflict", "identifier_conflict", "review_status")
    list_filter = ("review_status", "name_conflict", "identifier_conflict")
