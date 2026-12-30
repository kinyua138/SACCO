from django.contrib import admin

from .models import Member, MemberIdentifier, MemberImportBatch


class MemberIdentifierInline(admin.TabularInline):
	model = MemberIdentifier
	extra = 0


@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):
	list_display = ("full_name", "national_id", "membership_number", "phone", "account_number", "verification_status")
	search_fields = ("full_name", "national_id", "membership_number", "phone", "account_number", "identifiers__value")
	inlines = (MemberIdentifierInline,)


@admin.register(MemberIdentifier)
class MemberIdentifierAdmin(admin.ModelAdmin):
	list_display = ("value", "kind", "member")
	list_filter = ("kind",)
	search_fields = ("value", "member__full_name")


@admin.register(MemberImportBatch)
class MemberImportBatchAdmin(admin.ModelAdmin):
	list_display = ("original_name", "status", "imported_count", "skipped_count", "created_by", "created_at")
	list_filter = ("status", "created_at")
	search_fields = ("original_name", "created_by__username")
	readonly_fields = ("file", "mapping", "total_rows", "imported_count", "skipped_count", "errors", "created_by", "created_at", "completed_at")
