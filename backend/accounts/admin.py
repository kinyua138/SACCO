from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
	list_display = (
		"username",
		"full_name",
		"role",
		"department",
		"is_active",
		"is_staff",
		"last_login",
	)
	list_filter = ("role", "department", "is_active", "is_staff", "is_superuser")
	search_fields = ("username", "first_name", "last_name", "email", "department", "phone")

	fieldsets = DjangoUserAdmin.fieldsets + (
		("SACCO access", {"fields": ("role", "department", "phone")}),
	)
	add_fieldsets = DjangoUserAdmin.add_fieldsets + (
		("SACCO access", {"fields": ("role", "department", "phone")}),
	)

	@admin.action(description="Approve selected accounts")
	def approve_accounts(self, request, queryset):
		approved = queryset.filter(is_active=False).update(is_active=True)
		self.message_user(request, f"Approved {approved} account(s).")

	actions = ["approve_accounts"]

	@admin.display(description="Full name")
	def full_name(self, obj):
		return obj.get_full_name() or "—"
