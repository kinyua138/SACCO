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

		transactions = Transaction.objects.exclude(reference="").order_by("created_at", "pk")
		for transaction in transactions:
			reference = normalize(transaction.reference)
			if not reference:
				continue
			key = (
				reference,
				transaction.transaction_date,
				transaction.debit,
				transaction.credit,
			)
			existing_statement_id = seen.get(key)
			if existing_statement_id is not None and existing_statement_id != transaction.statement_id:
				duplicate_ids.add(transaction.pk)
			else:
				seen[key] = transaction.statement_id

		if not dry_run and duplicate_ids:
			deleted, _ = Transaction.objects.filter(pk__in=duplicate_ids).delete()
		else:
			deleted = len(duplicate_ids)

		self.stdout.write(
			self.style.WARNING(f"Found {len(duplicate_ids)} exact cross-statement duplicates.")
			if dry_run
			else self.style.SUCCESS(f"Removed {deleted} exact cross-statement duplicates.")
		)
