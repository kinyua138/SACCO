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
	list_filter = (
		"review_status",
		"extraction_method",
		"transaction_date",
		"statement",
	)
	date_hierarchy = "transaction_date"
	list_per_page = 25
	list_select_related = ("statement", "member")
	save_on_top = True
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
