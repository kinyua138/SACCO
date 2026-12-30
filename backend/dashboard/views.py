from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from decimal import Decimal

from django.db import connection
from django.db.models import Count, Sum
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone

from audit.models import AuditEvent
from investigations.models import Investigation
from members.models import Member
from statements.models import Statement, StatementPage
from transactions.models import Transaction

@login_required
def health(request):
    try:
        connection.ensure_connection()
        database_status = "ok"
    except Exception as exc:
        database_status = f"error:{type(exc).__name__}"
    latest_backup = __import__("backups.models", fromlist=["BackupRecord"]).BackupRecord.objects.order_by("-started_at").first()
    today = timezone.localdate()
    period_start = today.replace(day=1)
    month_totals = Transaction.objects.filter(
        transaction_date__gte=period_start,
        transaction_date__lte=today,
    ).aggregate(credits=Sum("credit"), debits=Sum("debit"), count=Count("pk"))
    unresolved_transaction_statuses = [
        Transaction.ReviewStatus.PENDING,
        Transaction.ReviewStatus.REJECTED,
    ]
    recent_transactions = []
    for item in Transaction.objects.select_related("statement", "member").order_by("-created_at", "-pk")[:8]:
        recent_transactions.append({
            "date": item.transaction_date.strftime("%d %b") if item.transaction_date else "No date",
            "description": item.description or item.reference or "Unlabelled transaction",
            "member_name": item.member_name or "Unassigned member",
            "statement_name": item.statement.original_name,
            "credit": str(item.credit) if item.credit is not None else None,
            "debit": str(item.debit) if item.debit is not None else None,
        })
    review_statements = []
    for item in Statement.objects.filter(status=Statement.Status.NEEDS_REVIEW).select_related("uploaded_by")[:5]:
        review_statements.append({
            "name": item.original_name,
            "processed_pages": item.processed_pages,
            "page_count": item.page_count,
            "status_label": item.get_status_display(),
            "detail_url": f"/statements/{item.pk}/?review=1",
        })
    return JsonResponse({
        "database": database_status,
        "member_count": Member.objects.count(),
        "transaction_count": Transaction.objects.count(),
        "recent_transactions": recent_transactions,
        "review_statements": review_statements,
        "month_credit_total": str(month_totals["credits"] or Decimal("0.00")),
        "month_debit_total": str(month_totals["debits"] or Decimal("0.00")),
        "month_transaction_count": month_totals["count"] or 0,
        "pending_statements": Statement.objects.filter(status=Statement.Status.PENDING).count(),
        "processing_statements": Statement.objects.filter(status=Statement.Status.PROCESSING).count(),
        "failed_statements": Statement.objects.filter(status=Statement.Status.FAILED).count(),
        "review_jobs": StatementPage.objects.filter(status__in=[StatementPage.Status.NEEDS_OCR, StatementPage.Status.NEEDS_REVIEW, StatementPage.Status.FAILED]).count(),
        "review_transactions": Transaction.objects.filter(review_status__in=unresolved_transaction_statuses).count(),
        "needs_review_statements": Statement.objects.filter(status=Statement.Status.NEEDS_REVIEW).count(),
        "backup_status": getattr(latest_backup, "status", "none") if latest_backup else "none",
    })


@login_required
def index(request):
    today = timezone.localdate()
    period_start = today.replace(day=1)
    status_filter = request.GET.get("statement_status", "")
    statements = Statement.objects.select_related("uploaded_by")
    valid_statuses = {choice for choice, _ in Statement.Status.choices}
    if status_filter in valid_statuses:
        statements = statements.filter(status=status_filter)
    statement_page = Paginator(statements, 10).get_page(request.GET.get("statement_page"))

    page_review_statuses = [
        StatementPage.Status.NEEDS_OCR,
        StatementPage.Status.NEEDS_REVIEW,
        StatementPage.Status.FAILED,
    ]
    unresolved_transaction_statuses = [
        Transaction.ReviewStatus.PENDING,
        Transaction.ReviewStatus.REJECTED,
    ]
    month_totals = Transaction.objects.filter(
        transaction_date__gte=period_start,
        transaction_date__lte=today,
    ).aggregate(
        credits=Sum("credit"),
        debits=Sum("debit"),
        count=Count("pk"),
    )
    context = {
        "statement_count": Statement.objects.count(),
        "page_count": Statement.objects.aggregate(total=Sum("page_count"))["total"] or 0,
        "transaction_count": Transaction.objects.count(),
        "member_count": Member.objects.count(),
        "pending_jobs": Statement.objects.filter(status=Statement.Status.PENDING).count(),
        "processing_jobs": Statement.objects.filter(status=Statement.Status.PROCESSING).count(),
        "failed_jobs": Statement.objects.filter(status=Statement.Status.FAILED).count(),
        "review_jobs": StatementPage.objects.filter(status__in=page_review_statuses).count(),
        "transaction_review_count": Transaction.objects.filter(review_status__in=unresolved_transaction_statuses).count(),
        "needs_review_statements": Statement.objects.filter(status=Statement.Status.NEEDS_REVIEW).count(),
        "month_credit_total": month_totals["credits"] or Decimal("0.00"),
        "month_debit_total": month_totals["debits"] or Decimal("0.00"),
        "month_transaction_count": month_totals["count"],
        "month_label": today.strftime("%B %Y"),
        "today": today,
        "recent_statements": statement_page,
        "statement_statuses": Statement.Status.choices,
        "statement_status_filter": status_filter,
        "review_statements": Statement.objects.filter(status=Statement.Status.NEEDS_REVIEW).select_related("uploaded_by")[:5],
        "recent_transactions": Transaction.objects.select_related("statement", "member").order_by("-created_at", "-pk")[:8],
        "recent_investigations": Investigation.objects.select_related("created_by")[:5],
        "investigation_count": Investigation.objects.count(),
        "recent_events": AuditEvent.objects.select_related("user")[:8],
    }
    return render(request, "dashboard/index.html", context)
