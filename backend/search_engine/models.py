from django.conf import settings
from django.db import models


class SearchHistory(models.Model):
	user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="search_history")
	query = models.CharField(max_length=160)
	created_at = models.DateTimeField(auto_now_add=True, db_index=True)

	class Meta:
		ordering = ["-created_at", "-pk"]

	def __str__(self):
		return f"Search by {self.user_id} at {self.created_at:%Y-%m-%d %H:%M}"
