from django import template

from audit.models import AuditEvent
from members.models import Member
from statements.models import Statement, StatementPage
from transactions.models import Transaction
from accounts.models import User


register = template.Library()


@register.simple_tag
def sacco_admin_stats():
    return {
        "statement_count": Statement.objects.count(),
        "processed_count": Statement.objects.filter(status=Statement.Status.PROCESSED).count(),
        "needs_review_count": StatementPage.objects.filter(status=StatementPage.Status.NEEDS_REVIEW).count(),
        "failed_count": Statement.objects.filter(status=Statement.Status.FAILED).count(),
        "transaction_count": Transaction.objects.count(),
        "member_count": Member.objects.count(),
        "user_count": User.objects.count(),
        "recent_statements": Statement.objects.select_related("uploaded_by")[:6],
        "recent_events": AuditEvent.objects.select_related("user")[:5],
    }
