import hashlib
import re
import time
from difflib import SequenceMatcher

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import EmptyResultSet
from django.core.paginator import Paginator
from django.db.models import DecimalField, F, Q, TextField, Value
from django.db.models.functions import Abs, Coalesce, Greatest, Lower, Replace
from django.http import JsonResponse
from django.shortcuts import render

from audit.services import record_event
from members.models import Member
from .forms import UniversalSearchForm
from .models import SearchHistory
from transactions.models import Transaction


def _compact(value):
	return re.sub(r"[^a-z0-9]", "", value.casefold())


def _needs_compact_match(query):
	return bool(re.search(r"[^a-z0-9]", query.casefold()))


def _phone_search_variants(value):
	digits = re.sub(r"[^0-9]", "", value or "")
	if not digits:
		return []
	variants = {digits}
	if digits.startswith("254") and len(digits) == 12:
		variants.update({"0" + digits[3:], digits[3:]})
	elif digits.startswith("0") and len(digits) == 10:
		variants.update({"254" + digits[1:], digits[1:]})
	elif len(digits) == 9:
		variants.update({"254" + digits, "0" + digits})
	return sorted(variants)


def _count_cache_key(prefix, queryset):
	try:
		sql = str(queryset.query)
	except EmptyResultSet:
		return f"search:{prefix}:empty"
	return f"search:{prefix}:{hashlib.md5(sql.encode('utf-8')).hexdigest()}"


def _compact_expression(field_name):
	expression = Lower(field_name)
	for character in (" ", "#", "-", "/", "(", ")", ".", "+"):
		expression = Replace(expression, Value(character), Value(""), output_field=TextField())
	return expression


def _matches(value, query, compact_query):
	if not value:
		return False
	if query.casefold() in value.casefold() or bool(compact_query and compact_query in _compact(value)):
		return True
	query_tokens = re.findall(r"[a-z0-9]+", query.casefold())
	value_tokens = re.findall(r"[a-z0-9]+", value.casefold())
	if len(query_tokens) >= 2:
		return SequenceMatcher(None, "".join(query_tokens), "".join(value_tokens)).ratio() >= 0.82
	return False


def _member_match_fields(member, query, compact_query):
	fields = (
		("Full name", member.full_name),
		("National ID", member.national_id),
		("Membership number", member.membership_number),
		("Telephone", member.phone),
		("Account number", member.account_number),
	)
	matches = [label for label, value in fields if _matches(value, query, compact_query)]
	for identifier in member.identifiers.all():
		if _matches(identifier.value, query, compact_query):
			matches.append(identifier.get_kind_display())
	member.matched_by = list(dict.fromkeys(matches))


def _transaction_match_fields(item, query, compact_query):
	fields = (
		("Member name", item.member_name),
		("Payer name", item.payer_name),
		("National ID", item.national_id),
		("Membership number", item.membership_number),
		("Telephone", item.phone),
		("Account number", item.account_number),
		("Transaction reference", item.reference),
		("Channel reference", item.channel_reference),
		("Description", item.description),
	)
	item.matched_by = [label for label, value in fields if _matches(value, query, compact_query)]


@login_required
def suggestions(request):
	query = request.GET.get("q", "").strip()
	if len(query) < 1:
		return JsonResponse({"suggestions": []})
	compact_query = _compact(query)
	cache_key = f"search:suggestions:{compact_query}"
	cached_names = cache.get(cache_key)
	if cached_names is not None:
		return JsonResponse({"suggestions": cached_names})
	phone_variants = _phone_search_variants(query)
	phone_filter = Q()
	for variant in phone_variants:
		phone_filter |= Q(phone__icontains=variant)
	member_names = Member.objects.filter(
		Q(full_name__icontains=query)
		| Q(national_id__icontains=query)
		| Q(membership_number__icontains=query)
		| phone_filter
		| Q(account_number__icontains=query)
	).values_list("full_name", "national_id", "membership_number", "phone", "account_number")[:30]
	transaction_names = list(
		Transaction.objects.filter(
			Q(member_name__icontains=query)
			| Q(payer_name__icontains=query)
			| Q(national_id__icontains=query)
			| Q(membership_number__icontains=query)
			| phone_filter
			| Q(account_number__icontains=query)
			| Q(reference__icontains=query)
			| Q(channel_reference__icontains=query)
		)
		.values_list("member_name", "payer_name", "national_id", "membership_number", "phone", "account_number", "reference", "channel_reference")[:80]
	)
	values = []
	for member_name, national_id, membership_number, phone, account_number in member_names:
		values.extend((member_name, national_id, membership_number, phone, account_number))
	for member_name, payer_name, national_id, membership_number, phone, account_number, reference, channel_reference in transaction_names:
		values.extend((member_name, payer_name, national_id, membership_number, phone, account_number, reference, channel_reference))
	names = []
	seen = set()
	for value in values:
		name = re.sub(r"\s+", " ", (value or "").strip())
		if not name:
			continue
		key = name.casefold()
		phone_match = any(_compact(variant) in _compact(name) for variant in phone_variants)
		if key not in seen and (query.casefold() in key or compact_query in _compact(name) or phone_match):
			seen.add(key)
			names.append(name)
	names.sort(key=lambda name: (0 if name.casefold().startswith(query.casefold()) else 1, name.casefold()))
	names = names[:10]
	cache.set(cache_key, names, timeout=15)
	return JsonResponse({"suggestions": names})


@login_required
def search(request):
	started_at = time.perf_counter()
	form = UniversalSearchForm(request.GET or None)
	query = ""
	members_page = Paginator(Member.objects.none(), 25).get_page(1)
	transactions_page = Paginator(Transaction.objects.none(), 25).get_page(1)
	member_total = 0
	transaction_total = 0
	searched = False
	if form.is_valid():
		data = form.cleaned_data
		query = data["q"].strip()
		compact_query = _compact(query)
		searched = bool(query or data["start_date"] or data["end_date"] or data["min_amount"] is not None or data["max_amount"] is not None)
		if query:
			SearchHistory.objects.create(user=request.user, query=query)
			record_event(request, "search.query", details={"query": query})
			phone_variants = _phone_search_variants(query)
			phone_member_filter = Q()
			phone_transaction_filter = Q()
			for variant in phone_variants:
				phone_member_filter |= Q(phone__icontains=variant)
				phone_transaction_filter |= Q(phone__icontains=variant)
			member_filter = (
				Q(full_name__icontains=query)
				| Q(national_id__icontains=query)
				| Q(membership_number__icontains=query)
				| phone_member_filter
				| Q(phone__icontains=query)
				| Q(account_number__icontains=query)
				| Q(identifiers__value__icontains=query)
			)
			exact_hash_id = re.fullmatch(r"#([0-9]+)", query.strip())
			transaction_filter = (
				Q(member_name__icontains=query)
				| Q(payer_name__icontains=query)
				| Q(national_id__icontains=query)
				| Q(membership_number__icontains=query)
				| phone_transaction_filter
				| Q(phone__icontains=query)
				| Q(account_number__icontains=query)
				| Q(reference__icontains=query)
				| Q(channel_reference__icontains=query)
				| Q(description__icontains=query)
			)
			if exact_hash_id:
				full_identifier = "1038167#" + exact_hash_id.group(1)
				transaction_filter = (
					Q(national_id__iexact=full_identifier)
				)
			if compact_query and not exact_hash_id:
				if _needs_compact_match(query):
					member_filter |= (
						Q(compact_full_name__icontains=compact_query)
						| Q(compact_national_id__icontains=compact_query)
						| Q(compact_membership_number__icontains=compact_query)
						| Q(compact_phone__icontains=compact_query)
						| Q(compact_account_number__icontains=compact_query)
						| Q(compact_alternative_id__icontains=compact_query)
					)
				transaction_filter |= (
					Q(compact_member_name__icontains=compact_query)
					| Q(compact_description__icontains=compact_query)
					| Q(compact_payer_name__icontains=compact_query)
					| Q(compact_national_id__icontains=compact_query)
					| Q(compact_membership_number__icontains=compact_query)
					| Q(compact_phone__icontains=compact_query)
					| Q(compact_account_number__icontains=compact_query)
					| Q(compact_reference__icontains=compact_query)
				| Q(compact_channel_reference__icontains=compact_query)
				)
			member_annotations = {}
			transaction_annotations = {}
			if compact_query and not exact_hash_id:
				transaction_annotations = {
					"compact_member_name": _compact_expression("member_name"),
					"compact_payer_name": _compact_expression("payer_name"),
					"compact_description": _compact_expression("description"),
					"compact_national_id": _compact_expression("national_id"),
					"compact_membership_number": _compact_expression("membership_number"),
					"compact_phone": _compact_expression("phone"),
					"compact_account_number": _compact_expression("account_number"),
					"compact_reference": _compact_expression("reference"),
					"compact_channel_reference": _compact_expression("channel_reference"),
				}
			if compact_query and _needs_compact_match(query) and not exact_hash_id:
				member_annotations = {
					"compact_full_name": _compact_expression("full_name"),
					"compact_national_id": _compact_expression("national_id"),
					"compact_membership_number": _compact_expression("membership_number"),
					"compact_phone": _compact_expression("phone"),
					"compact_account_number": _compact_expression("account_number"),
					"compact_alternative_id": _compact_expression("identifiers__value"),
				}
			members = Member.objects.annotate(**member_annotations).filter(member_filter).prefetch_related("identifiers").distinct()
			transactions = Transaction.objects.annotate(**transaction_annotations).filter(transaction_filter)
		else:
			members = Member.objects.none()
			transactions = Transaction.objects.all()

		if searched:
			if data["start_date"]:
				transactions = transactions.filter(transaction_date__gte=data["start_date"])
			if data["end_date"]:
				transactions = transactions.filter(transaction_date__lte=data["end_date"])
			if data["min_amount"] is not None or data["max_amount"] is not None:
				amount_field = DecimalField(max_digits=18, decimal_places=2)
				transactions = transactions.annotate(
					search_amount=Greatest(
						Coalesce(Abs(F("debit")), Value(0), output_field=amount_field),
						Coalesce(Abs(F("credit")), Value(0), output_field=amount_field),
					)
				)
				if data["min_amount"] is not None:
					transactions = transactions.filter(search_amount__gte=data["min_amount"])
				if data["max_amount"] is not None:
					transactions = transactions.filter(search_amount__lte=data["max_amount"])
			members = members.order_by("full_name", "pk")
			transactions = transactions.select_related("statement", "member").distinct()
			member_count_key = _count_cache_key("members", members)
			transaction_count_key = _count_cache_key("transactions", transactions)
			member_total = cache.get(member_count_key)
			transaction_total = cache.get(transaction_count_key)
			if member_total is None:
				member_total = members.count()
				cache.set(member_count_key, member_total, timeout=30)
			if transaction_total is None:
				transaction_total = transactions.count()
				cache.set(transaction_count_key, transaction_total, timeout=30)
			members_paginator = Paginator(members, 25)
			transactions_paginator = Paginator(transactions, 25)
			members_paginator._count = member_total
			transactions_paginator._count = transaction_total
			members_page = members_paginator.get_page(request.GET.get("members_page"))
			transactions_page = transactions_paginator.get_page(request.GET.get("transactions_page"))
			for member in members_page.object_list:
				_member_match_fields(member, query, compact_query)
			for item in transactions_page.object_list:
				_transaction_match_fields(item, query, compact_query)
	return render(
		request,
		"search_engine/results.html",
		{
			"form": form,
			"query": query,
			"members": members_page,
			"transactions": transactions_page,
			"member_total": member_total,
			"transaction_total": transaction_total,
			"searched": searched,
			"search_elapsed_ms": round((time.perf_counter() - started_at) * 1000, 1),
		},
	)
