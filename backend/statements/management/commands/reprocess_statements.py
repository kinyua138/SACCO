from django.core.management.base import BaseCommand

from document_processing.tasks import process_statement
from statements.models import Statement


class Command(BaseCommand):
    help = "Reprocess archived PDFs to refresh descriptions and extracted identities."

    def add_arguments(self, parser):
        parser.add_argument("statement_ids", nargs="*", type=int)

    def handle(self, *args, **options):
        statement_ids = options["statement_ids"]
        statements = Statement.objects.all()
        if statement_ids:
            statements = statements.filter(pk__in=statement_ids)

        processed = 0
        for statement in statements.order_by("pk"):
            statement.status = Statement.Status.PROCESSING
            statement.processing_error = ""
            statement.processed_pages = 0
            statement.save(update_fields=["status", "processing_error", "processed_pages"])
            result = process_statement(statement.pk)
            statement.refresh_from_db()
            processed += 1
            self.stdout.write(
                f"{statement.pk}: {statement.original_name} -> {statement.get_status_display()}"
            )

        self.stdout.write(self.style.SUCCESS(f"Reprocessed {processed} statement(s)."))
