from django.db import models


class OCRConfiguration(models.Model):
	language = models.CharField(max_length=20, default="eng")
	dpi = models.PositiveSmallIntegerField(default=300)
	minimum_text_length = models.PositiveSmallIntegerField(default=100)
	use_full_page = models.BooleanField(default=False)
	updated_at = models.DateTimeField(auto_now=True)

	class Meta:
		verbose_name = "OCR configuration"
		verbose_name_plural = "OCR configuration"

	def save(self, *args, **kwargs):
		self.pk = 1
		return super().save(*args, **kwargs)

	@classmethod
	def get_solo(cls):
		return cls.objects.get_or_create(pk=1)[0]

	def __str__(self):
		return f"OCR {self.language} @ {self.dpi} DPI"
