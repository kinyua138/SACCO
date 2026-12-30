from django.contrib import admin
from django.contrib import messages
from django.shortcuts import redirect
from django.utils.html import format_html
from kombu.exceptions import OperationalError

from document_processing.tasks import process_statement, start_statement_processing_async
from .models import Statement, StatementPage


admin.site.site_header = "SACCO Intelligence Administration"
admin.site.site_title = "SACCO Intelligence Admin"
admin.site.index_title = "Statement and investigation control"


class StatementPageInline(admin.TabularInline):
	model = StatementPage
	extra = 0
	fields = ("page_number", "status", "method", "confidence", "error")
	readonly_fields = fields


@admin.register(Statement)
class StatementAdmin(admin.ModelAdmin):
	list_display = (
		"original_name",
		"status",
		"source",
		"page_progress",
		"transaction_count",
		"uploaded_at",
		"uploaded_by",
	)
	list_filter = ("status", "uploaded_at", "source")
	search_fields = ("original_name", "source", "sha256", "uploaded_by__username")
	save_on_top = True
	actions_on_top = True
	actions_on_bottom = True
	readonly_fields = (
		"status",
		"sha256",
		"uploaded_at",
		"page_count",
		"processed_pages",
		"page_progress",
		"transaction_count",
		"processing_error",
	)
	change_form_template = "admin/statements/statement/change_form.html"
	ordering = ("-uploaded_at", "original_name")
	date_hierarchy = "uploaded_at"
	actions = ("retry_processing",)
	inlines = (StatementPageInline,)

	fieldsets = (
		("Statement", {"fields": ("file", "original_name", "source", "status")}),
		("Processing", {"fields": ("page_count", "processed_pages", "page_progress", "transaction_count", "processing_error")}),
		("Archive", {"fields": ("sha256", "uploaded_by", "uploaded_at")}),
	)

	@admin.display(description="Progress", ordering="processed_pages")
	def page_progress(self, obj):
		color = "#217A50" if obj.status == Statement.Status.PROCESSED else "#A75A16"
		return format_html('<strong style="color:{}">{}/{} pages</strong>', color, obj.processed_pages, obj.page_count)

	@admin.display(description="Transactions")
	def transaction_count(self, obj):
		return obj.transactions.count()

	def _retry_one(self, request, statement):
		if statement.status not in {
			Statement.Status.PENDING,
			Statement.Status.FAILED,
		}:
			messages.warning(request, "This statement is already processed and is not eligible for retry.")
			return
		statement.status = Statement.Status.PROCESSING
		statement.processing_error = ""
		statement.save(update_fields=["status", "processing_error"])
		try:
			start_statement_processing_async(statement.pk)
			messages.success(request, "Statement processing started immediately.")
		except (RuntimeError, OSError):
			process_statement(statement.pk)
			statement.refresh_from_db()
			messages.success(request, f"Statement processed locally: {statement.get_status_display()}.")

	def response_change(self, request, obj):
		if "retry_processing" in request.POST:
			self._retry_one(request, obj)
			return redirect(request.path)
		return super().response_change(request, obj)

	@admin.action(description="Retry processing selected statements")
	def retry_processing(self, request, queryset):
		queued = 0
		processed = 0
		for statement in queryset:
			if statement.status not in {
				Statement.Status.PENDING,
				Statement.Status.FAILED,
			}:
				continue
			statement.status = Statement.Status.PROCESSING
			statement.processing_error = ""
			statement.save(update_fields=["status", "processing_error"])
			try:
				start_statement_processing_async(statement.pk)
				queued += 1
			except (RuntimeError, OSError):
				process_statement(statement.pk)
				processed += 1
		self.message_user(request, f"{queued} queued; {processed} processed locally.")
