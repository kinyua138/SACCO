from django.contrib import admin

from .models import TransactionParsingRule


@admin.register(TransactionParsingRule)
class TransactionParsingRuleAdmin(admin.ModelAdmin):
	list_display = ("name", "source_pattern", "priority", "enabled", "created_at")
	list_filter = ("enabled",)
	search_fields = ("name", "source_pattern")
	ordering = ("-priority", "name")
