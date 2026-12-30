from django.contrib import admin

from .models import Transaction


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
	list_display = (
		"transaction_date",
		"member_name",
		"reference",
		"channel_reference",
		"debit",
		"credit",
		"statement",
		"source_page",
	)
	list_filter = ("extraction_method", "transaction_date")
	search_fields = (
		"member_name",
		"national_id",
		"membership_number",
		"phone",
		"account_number",
		"reference",
		"channel_reference",
		"description",
	)
