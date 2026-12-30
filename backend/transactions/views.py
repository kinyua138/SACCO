from decimal import Decimal
import re

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import DecimalField, F, Q, TextField, Value
from django.db.models.functions import Abs, Coalesce, Greatest, Lower, Replace
from django.shortcuts import render

from search_engine.forms import UniversalSearchForm
from .models import Transaction

def _compact_expression(field_name):
	expression = Lower(field_name)
	for character in (" ", "#", "-", "/", "(", ")", ".", "+"):
		expression = Replace(expression, Value(character), Value(""), output_field=TextField())
	return expression


SORT_OPTIONS = {
	"date_desc": ("-transaction_date", "-pk"),
	"date_asc": ("transaction_date", "pk"),
	"amount_desc": ("-workspace_amount", "-pk"),
	"amount_asc": ("workspace_amount", "pk"),
	"reference": ("reference", "pk"),
}


@login_required
def index(request):
	form = UniversalSearchForm(request.GET or None)
	transactions = Transaction.objects.select_related("statement", "member")
	query = ""
	if form.is_valid():
		data = form.cleaned_data
		query = data["q"].strip()
		if query:
			exact_hash_id = re.fullmatch(r"#([0-9]+)", query.strip())
			if exact_hash_id:
				full_identifier = "1038167#" + exact_hash_id.group(1)
				transactions = transactions.filter(
					Q(national_id__iexact=full_identifier)
				)
			else:
				compact_query = re.sub(r"[^a-z0-9]", "", query.casefold())
				transactions = transactions.annotate(
					compact_member_name=_compact_expression("member_name"),
					compact_payer_name=_compact_expression("payer_name"),
					compact_description=_compact_expression("description"),
				)
				transactions = transactions.filter(
					Q(member_name__icontains=query)
					| Q(payer_name__icontains=query)
					| Q(compact_member_name__icontains=compact_query)
					| Q(compact_payer_name__icontains=compact_query)
					| Q(compact_description__icontains=compact_query)
				| Q(national_id__icontains=query)
				| Q(membership_number__icontains=query)
				| Q(phone__icontains=query)
				| Q(account_number__icontains=query)
				| Q(reference__icontains=query)
				| Q(channel_reference__icontains=query)
				| Q(description__icontains=query)
					| Q(statement__original_name__icontains=query)
				)
		if data["start_date"]:
			transactions = transactions.filter(transaction_date__gte=data["start_date"])
		if data["end_date"]:
			transactions = transactions.filter(transaction_date__lte=data["end_date"])
		if data["min_amount"] is not None or data["max_amount"] is not None:
			amount_field = DecimalField(max_digits=18, decimal_places=2)
			transactions = transactions.annotate(
				workspace_amount=Greatest(
					Coalesce(Abs(F("debit")), Value(Decimal("0.00")), output_field=amount_field),
					Coalesce(Abs(F("credit")), Value(Decimal("0.00")), output_field=amount_field),
				)
			)
			if data["min_amount"] is not None:
				transactions = transactions.filter(workspace_amount__gte=data["min_amount"])
			if data["max_amount"] is not None:
				transactions = transactions.filter(workspace_amount__lte=data["max_amount"])

	sort = request.GET.get("sort", "date_desc")
	if sort not in SORT_OPTIONS:
		sort = "date_desc"
	if sort.startswith("amount") and "workspace_amount" not in transactions.query.annotations:
		amount_field = DecimalField(max_digits=18, decimal_places=2)
		transactions = transactions.annotate(
			workspace_amount=Greatest(
				Coalesce(Abs(F("debit")), Value(Decimal("0.00")), output_field=amount_field),
				Coalesce(Abs(F("credit")), Value(Decimal("0.00")), output_field=amount_field),
			)
		)
	transactions = transactions.order_by(*SORT_OPTIONS[sort])
	total_count = transactions.count()
	page_obj = Paginator(transactions, 50).get_page(request.GET.get("page"))
	for item in page_obj.object_list:
		item.matched_by = []
		if query:
			for label, value in (
				("Member name", item.member_name),
				("Payer name", item.payer_name),
				("National ID", item.national_id),
				("Membership number", item.membership_number),
				("Telephone", item.phone),
				("Account number", item.account_number),
				("Transaction reference", item.reference),
				("Channel reference", item.channel_reference),
				("Description", item.description),
			):
				if value and query.casefold() in value.casefold():
					item.matched_by.append(label)
	return render(
		request,
		"transactions/index.html",
		{
			"form": form,
			"query": query,
			"transactions": page_obj,
			"total_count": total_count,
			"sort": sort,
		},
	)
