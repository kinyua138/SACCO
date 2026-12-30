import csv
from io import BytesIO, StringIO

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import render

from members.models import Member
from statements.models import Statement
from transactions.models import Transaction


@login_required
def reports_index(request):
	return render(request, "reports/index.html", {
		"statement_count": Statement.objects.count(),
		"transaction_count": Transaction.objects.count(),
		"member_count": Member.objects.count(),
		"review_count": Transaction.objects.filter(review_status__in=["pending", "rejected"]).count(),
		"totals": Transaction.objects.aggregate(credits=Sum("credit"), debits=Sum("debit")),
	})


@login_required
def report_export(request, format):
	if format not in {"csv", "xlsx"}:
		raise Http404("Unsupported report format")
	transactions = Transaction.objects.select_related("statement", "member").order_by("transaction_date", "pk")
	headers = ["Date", "Reference", "Member", "Payer", "National ID", "Debit", "Credit", "Balance", "Review status", "Statement"]
	rows = [[
		item.transaction_date.isoformat() if item.transaction_date else "",
		item.reference,
		item.member_name,
		item.payer_name,
		item.national_id,
		str(item.debit or ""),
		str(item.credit or ""),
		str(item.balance or ""),
		item.get_review_status_display(),
		item.statement.original_name,
	] for item in transactions]
	if format == "csv":
		buffer = StringIO()
		writer = csv.writer(buffer)
		writer.writerow(headers)
		writer.writerows(rows)
		response = HttpResponse(buffer.getvalue(), content_type="text/csv")
		response["Content-Disposition"] = 'attachment; filename="sacco-transaction-report.csv"'
		return response
	try:
		from openpyxl import Workbook
		workbook = Workbook()
		worksheet = workbook.active
		worksheet.title = "Transactions"
		worksheet.append(headers)
		for row in rows:
			worksheet.append(row)
		buffer = BytesIO()
		workbook.save(buffer)
		response = HttpResponse(buffer.getvalue(), content_type="application/vnd.openxml-sheet")
		response["Content-Disposition"] = 'attachment; filename="sacco-transaction-report.xlsx"'
		return response
	except ImportError:
		raise Http404("XLSX export is unavailable")
