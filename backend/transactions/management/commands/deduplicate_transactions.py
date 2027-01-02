import re

from django.core.management.base import BaseCommand

from transactions.models import Transaction


def normalize(value):
	return re.sub(r"[^a-z0-9]", "", (value or "").casefold())


class Command(BaseCommand):
	help = "Remove exact cross-statement transaction duplicates while retaining the earliest row."

	def add_arguments(self, parser):
		parser.add_argument("--dry-run", action="store_true", help="Report duplicates without deleting them")

	def handle(self, *args, **options):
		dry_run = options["dry_run"]
		seen = {}
		duplicate_ids = set()

		transactions = Transaction.objects.order_by("created_at", "pk")
		for transaction in transactions:
			keys = []
			reference = normalize(transaction.reference)
			if reference:
				keys.append(("reference", reference, transaction.transaction_date, transaction.debit, transaction.credit))
			if transaction.balance is not None and transaction.transaction_date:
				for field in ("national_id", "phone"):
					identity = normalize(getattr(transaction, field))
					if identity:
						keys.append((field, identity, transaction.transaction_date, transaction.debit, transaction.credit, transaction.balance))

			if any(
				seen.get(key) is not None and seen[key] != transaction.statement_id
				for key in keys
			):
				duplicate_ids.add(transaction.pk)
			else:
				for key in keys:
					seen.setdefault(key, transaction.statement_id)

		if not dry_run and duplicate_ids:
			deleted, _ = Transaction.objects.filter(pk__in=duplicate_ids).delete()
		else:
			deleted = len(duplicate_ids)

		self.stdout.write(
			self.style.WARNING(f"Found {len(duplicate_ids)} strongly matched cross-statement duplicates.")
			if dry_run
			else self.style.SUCCESS(f"Removed {deleted} strongly matched cross-statement duplicates.")
		)
