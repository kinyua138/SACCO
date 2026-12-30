from django.contrib import admin

from .models import SearchHistory


@admin.register(SearchHistory)
class SearchHistoryAdmin(admin.ModelAdmin):
	list_display = ("user", "query", "created_at")
	list_filter = ("created_at",)
	search_fields = ("user__username", "query")
	readonly_fields = ("user", "query", "created_at")
