from django.db import models


class DuplicateCandidate(models.Model):
	class Status(models.TextChoices):
		OPEN = "open", "Open"
		CONFIRMED = "confirmed", "Confirmed duplicate"
		DISMISSED = "dismissed", "Dismissed"

	transaction_a = models.ForeignKey("transactions.Transaction", on_delete=models.CASCADE, related_name="duplicates_as_a")
	transaction_b = models.ForeignKey("transactions.Transaction", on_delete=models.CASCADE, related_name="duplicates_as_b")
	confidence = models.DecimalField(max_digits=5, decimal_places=2)
	reasons = models.JSONField(default=list, blank=True)
	status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
	resolved_by = models.ForeignKey("accounts.User", on_delete=models.SET_NULL, null=True, blank=True)
	resolved_at = models.DateTimeField(null=True, blank=True)
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ["-confidence", "-created_at"]
		constraints = [
			models.UniqueConstraint(fields=["transaction_a", "transaction_b"], name="unique_duplicate_pair"),
		]

	def __str__(self):
		return f"{self.transaction_a_id}/{self.transaction_b_id} ({self.confidence}%)"
