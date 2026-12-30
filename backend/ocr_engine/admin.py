from django.contrib import admin

from .models import OCRConfiguration


@admin.register(OCRConfiguration)
class OCRConfigurationAdmin(admin.ModelAdmin):
	list_display = ("language", "dpi", "minimum_text_length", "use_full_page", "updated_at")
