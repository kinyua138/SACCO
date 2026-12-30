from accounts.models import User
from audit.models import AuditEvent
from members.models import Member
from statements.models import Statement, StatementPage
from transactions.models import Transaction


def sacco_admin(request):
    if not request.user.is_authenticated or not request.user.is_staff:
        return {}

    unresolved_page_statuses = [
        StatementPage.Status.NEEDS_OCR,
        StatementPage.Status.NEEDS_REVIEW,
        StatementPage.Status.FAILED,
    ]
    unresolved_transaction_statuses = [
        Transaction.ReviewStatus.PENDING,
        Transaction.ReviewStatus.REJECTED,
    ]
    return {
        "stats": {
            "statement_count": Statement.objects.count(),
            "processed_count": Statement.objects.filter(status=Statement.Status.PROCESSED).count(),
            "needs_review_count": Statement.objects.filter(status=Statement.Status.NEEDS_REVIEW).count(),
            "review_page_count": StatementPage.objects.filter(status__in=unresolved_page_statuses).count(),
            "transaction_review_count": Transaction.objects.filter(review_status__in=unresolved_transaction_statuses).count(),
            "pending_count": Statement.objects.filter(status=Statement.Status.PENDING).count(),
            "processing_count": Statement.objects.filter(status=Statement.Status.PROCESSING).count(),
            "failed_count": Statement.objects.filter(status=Statement.Status.FAILED).count(),
            "transaction_count": Transaction.objects.count(),
            "member_count": Member.objects.count(),
            "user_count": User.objects.count(),
            "recent_statements": Statement.objects.select_related("uploaded_by")[:6],
            "recent_events": AuditEvent.objects.select_related("user")[:5],
        }
    }
