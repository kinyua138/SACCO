from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta

from audit.models import AuditEvent
from statements.models import Statement
from system_settings.models import SystemSetting


class Command(BaseCommand):
    help = "Purges statements and audit events after configured retention periods"

    def handle(self, *args, **options):
        setting = SystemSetting.get_solo()
        audit_cutoff = timezone.now() - timedelta(days=setting.audit_retention_days)
        statement_cutoff = timezone.now() - timedelta(days=setting.statement_retention_days)
        audit_deleted, _ = AuditEvent.objects.filter(created_at__lt=audit_cutoff).delete()
        statement_deleted, _ = Statement.objects.filter(uploaded_at__lt=statement_cutoff).delete()
        self.stdout.write(self.style.SUCCESS(f"Purged {audit_deleted} audit events and {statement_deleted} statements."))
