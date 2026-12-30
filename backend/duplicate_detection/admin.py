from django.contrib import admin

from .models import DuplicateCandidate


@admin.register(DuplicateCandidate)
class DuplicateCandidateAdmin(admin.ModelAdmin):
	list_display = ("transaction_a", "transaction_b", "confidence", "status", "resolved_by", "created_at")
	list_filter = ("status",)
	search_fields = ("transaction_a__reference", "transaction_b__reference")
