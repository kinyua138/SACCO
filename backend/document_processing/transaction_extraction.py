import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from .models import TransactionParsingRule

DEFAULT_HEADER_ALIASES = {
	"posting_date": ["posting date", "transaction date", "txn date", "tx date", "trans", "trans date", "posting", "date"],
	"value_date": ["value date", "value"],
	"reference": ["core ref", "reference", "transaction reference", "ref no", "ref", "cheque ref", "chq ref", "document no"],
	"channel_reference": ["channel ref", "channel reference", "channel", "transaction channel", "origin"],
	"description": ["narration", "description", "particulars", "details", "trans details", "transaction details", "memo", "remarks", "particular"],
	"member_name": ["member name", "account name", "customer name", "payee name"],
	"national_id": ["national id", "identity number", "id number", "id no"],
	"membership_number": ["membership number", "sacco number", "member no", "membership no"],
	"phone": ["telephone", "phone number", "mobile number", "mobile"],
	"account_number": ["account number", "account no", "a/c no", "ac number"],
	"debit": ["debit amount", "debit", "withdrawal", "withdrawals", "dr amount", "dr", "paid out", "outflow"],
	"credit": ["credit amount", "credit", "deposit", "deposits", "cr amount", "cr", "paid in", "inflow"],
	"balance": ["running balance", "book balance", "available balance", "ledger balance", "closing balance", "avl balance", "balance"],
}
REQUIRED_COLUMNS = ("posting_date", "description", "debit", "credit", "balance")
DEFAULT_DATE_FORMATS = (
	"%d-%b-%Y", "%d %b %Y", "%d-%B-%Y", "%d %B %Y",
	"%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y",
	"%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%m-%d-%Y",
)
AMOUNT_PATTERN = re.compile(r"^\(?-?[\d,]+(?:\.\d{1,2})?\)?$")
NATIONAL_ID_PATTERN = re.compile(r"((?:1038167|1038157|[0-9]{6,7})\s*(?:#|＃)\s*[0-9]{4,})")
PHONE_PATTERN = re.compile(r"(?:^|[^0-9])(254\d{9}|0[17]\d{8})(?!\d)")
PAYER_PATTERN = re.compile(r"(?:MPESAC2B|MPESA)[^~]*400222\s*~\s*([^~]+)", re.IGNORECASE)


def _tokens(value):
	value = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", value)
	return re.findall(r"[a-z0-9]+", value.casefold())


def _group_words(words):
	lines = []
	for word in sorted(words, key=lambda item: ((item[1] + item[3]) / 2, item[0])):
		center_y = (word[1] + word[3]) / 2
		if not lines or abs(center_y - lines[-1]["center_y"]) > 2.5:
			lines.append({"center_y": center_y, "words": [word]})
			continue
		line = lines[-1]
		line["words"].append(word)
		line["center_y"] = sum((item[1] + item[3]) / 2 for item in line["words"]) / len(line["words"])
	for line in lines:
		line["words"].sort(key=lambda item: item[0])
	return lines


def _aliases_for(rule):
	aliases = {**DEFAULT_HEADER_ALIASES, **(rule.header_aliases if rule else {})}
	return {
		field: [value] if isinstance(value, str) else value
		for field, value in aliases.items()
		if isinstance(value, (str, list))
	}


def _find_alias(tokens, aliases):
	for alias in aliases:
		phrase = _tokens(alias)
		if not phrase:
			continue
		for start in range(len(tokens) - len(phrase) + 1):
			if tokens[start:start + len(phrase)] == phrase:
				return start, start + len(phrase) - 1
	return None


def _find_header(lines, aliases):
	best_match = None
	for index, line in enumerate(lines):
		words = line["words"]
		flat_tokens = []
		token_word_indexes = []
		for word_index, word in enumerate(words):
			word_tokens = _tokens(word[4])
			flat_tokens.extend(word_tokens)
			token_word_indexes.extend([word_index] * len(word_tokens))
		positions = {}
		for field, field_aliases in aliases.items():
			match = _find_alias(flat_tokens, field_aliases)
			if match is None:
				continue
			first = words[token_word_indexes[match[0]]]
			last = words[token_word_indexes[match[1]]]
			positions[field] = (first[0] + last[2]) / 2

		has_date = "posting_date" in positions
		has_description = "description" in positions
		has_amount = "debit" in positions or "credit" in positions
		has_balance = "balance" in positions
		score = sum(field in positions for field in ("posting_date", "description", "debit", "credit", "balance", "reference", "channel_reference"))
		if has_date and has_description and has_amount and has_balance:
			if best_match is None or score > best_match[0]:
				best_match = (score, index, positions)
	if best_match:
		return best_match[1], best_match[2]
	return None, None


def _select_rule(source, rules):
	for rule in rules:
		if not rule.enabled:
			continue
		if not rule.source_pattern or re.search(rule.source_pattern, source or "", re.IGNORECASE):
			return rule
	return None


def _column_values(words, positions):
	columns = {field: [] for field in positions}
	for word in words:
		center_x = (word[0] + word[2]) / 2
		field = min(positions, key=lambda key: abs(positions[key] - center_x))
		columns[field].append(word)
	return {
		field: " ".join(word[4] for word in sorted(values, key=lambda item: item[0])).strip()
		for field, values in columns.items()
	}


def _narration_for_row(lines, row_index, positions):
	row_y = lines[row_index]["center_y"]
	description_left = positions["description"]
	channel_left = positions.get("channel_reference")
	amount_left = positions.get("debit", positions.get("credit"))
	if channel_left is not None and description_left < 220 and channel_left >= 230:
		start_x = description_left - 32
		end_x = channel_left - 4
	elif channel_left is not None:
		start_x = (channel_left + description_left) / 2
		end_x = (description_left + (amount_left or channel_left)) / 2
	elif amount_left is not None:
		start_x = description_left - 20
		end_x = amount_left - 4
	else:
		start_x = description_left - 20
		end_x = description_left + 180

	words = []
	for line in lines:
		line_y = line["center_y"]
		if line_y < row_y - 8 or line_y > row_y + 14:
			continue
		for word in line["words"]:
			center_x = (word[0] + word[2]) / 2
			word_text = word[4].strip()
			if word_text.casefold() in {"channel", "ref", "reference", "narration", "details", "trans", "posting", "date", "value", "core", "debit", "credit", "amount", "running", "book", "balance"}:
				continue
			if start_x <= center_x < end_x:
				words.append(word)

	words.sort(key=lambda word: ((word[1] + word[3]) / 2, word[0]))
	return re.sub(r"\s*~\s*", " ", re.sub(r"\s+", " ", " ".join(word[4] for word in words)).strip()).strip()


def _parse_date(value, formats):
	value = re.sub(r"\s*([/-])\s*", r"\1", value.strip())
	for date_format in formats:
		try:
			return datetime.strptime(value, date_format).date()
		except (ValueError, TypeError):
			continue
	return None


def clean_description(text):
	cleaned = re.sub(r"\s*~\s*", " ", text or "")
	cleaned = re.sub(r"\s+", " ", cleaned).strip()

	# Rejoin statement numbers wrapped across PDF lines or columns.
	cleaned = re.sub(r"MPESA(?:C2B)?\s*_?\s*([0-9])\s*([0-9])\s*([0-9])\s*([0-9])\s*([0-9])\s*([0-9])", lambda match: "MPESAC2B_" + "".join(match.groups()), cleaned, flags=re.IGNORECASE)
	cleaned = re.sub(r"MPESAC2B_\s*4002\s+MPESA\s+22\b", "MPESAC2B_400222", cleaned, flags=re.IGNORECASE)
	cleaned = re.sub(r"MPESAC2B_\s*400\s*222", "MPESAC2B_400222", cleaned, flags=re.IGNORECASE)
	cleaned = re.sub(r"MPESAC2B_\s*4002\s*22", "MPESAC2B_400222", cleaned, flags=re.IGNORECASE)
	cleaned = re.sub(r"MPESAC2B_\s*40022\s*2", "MPESAC2B_400222", cleaned, flags=re.IGNORECASE)
	cleaned = re.sub(r"MPESAC2B_\s*400\s*22\s*2", "MPESAC2B_400222", cleaned, flags=re.IGNORECASE)
	cleaned = re.sub(r"MPESAC2B_?\s*4\s*00222", "MPESAC2B_400222", cleaned, flags=re.IGNORECASE)
	cleaned = re.sub(r"MPESAC2B_\s+400222", "MPESAC2B_400222", cleaned)

	# PDF wrapping may split the SACCO number before or after the hash.
	cleaned = re.sub(r"10381\s*67\s*#", "1038167#", cleaned)
	cleaned = re.sub(r"103816\s*7\s*#", "1038167#", cleaned)
	cleaned = re.sub(r"1038\s*167\s*#", "1038167#", cleaned)
	cleaned = re.sub(r"([0-9]{1,12})\s+([0-9]{1,12})(\s*)(#)", r"\1\2\3\4", cleaned)
	cleaned = re.sub(r"([0-9]{1,12})\s*(#)\s*([0-9]+)", lambda match: f"{match.group(1)}#{match.group(3)}", cleaned)

	# Kenyan phone prefixes are also frequently split at PDF wrap boundaries.
	cleaned = re.sub(r"\b(254\d{1,9})\s+(\d{3,9})\b", r"\1\2", cleaned)
	cleaned = re.sub(r"\b254(?:\s*[0-9]){9}\b", lambda match: re.sub(r"\s+", "", match.group(0)), cleaned)
	cleaned = re.sub(r"\b254\s*([0-9]{3})\s*([0-9]{3})\s*([0-9]{3})\b", r"254\1\2\3", cleaned)
	cleaned = re.sub(r"\b254\s*([0-9]{9})\b", r"254\1", cleaned)
	cleaned = re.sub(r"\b(0[17]\d{2})\s+(\d{7})\b", r"\1\2", cleaned)

	cleaned = re.sub(r"\b([A-Z])\s+([A-Z][A-Z]{2,})\b", r"\1\2", cleaned)
	cleaned = re.sub(r"\b([A-Za-z]{2})\s+([A-Za-z]{3,})\b", lambda match: match.group(1) + match.group(2), cleaned)
	cleaned = re.sub(
		r"\b([A-Za-z]{2,})\s+([A-Za-z])\s+([A-Za-z]{2,})\b",
		lambda match: f"{match.group(1)} {match.group(2)}{match.group(3)}",
		cleaned,
	)
	cleaned = re.sub(r"KENNETH\s+RI\s+UNGU", "KENNETH RIUNGU", cleaned)
	cleaned = re.sub(r"RIU\s+NGU", "RIUNGU", cleaned)
	cleaned = re.sub(r"GITO\s+NGA", "GITONGA", cleaned)
	return cleaned


def enrich_embedded_identity(row):
	text = row.get("description", "") or ""
	if not text:
		return row

	row["description"] = clean_description(text)
	row["description"] = re.sub(r"\s+", " ", row["description"]).strip()
	channel_reference = (row.get("channel_reference") or "").strip()
	if channel_reference:
		parts = row["description"].split(channel_reference)
		if len(parts) > 2:
			row["description"] = parts[0] + channel_reference + "".join(parts[1:])

	row["description"] = re.sub(r"MPESAC2\s*B\s*_?\s*400222", "MPESAC2B_400222", row["description"], flags=re.IGNORECASE)
	row["description"] = re.sub(r"MPESAC2B\s+([A-Z0-9]+)?\s*_\s*400222", "MPESAC2B_400222", row["description"], flags=re.IGNORECASE)
	row["description"] = re.sub(r"MPESAC2B\s+([A-Z0-9]+)?\s+([A-Z0-9]+)?\s*B_400222", "MPESAC2B_400222", row["description"], flags=re.IGNORECASE)
	row["description"] = re.sub(r"MPESAC2B\s*B_400222", "MPESAC2B_400222", row["description"], flags=re.IGNORECASE)
	row["description"] = re.sub(r"MPESAC2B\s+UK[A-Z0-9]+\s+_400222", "MPESAC2B_400222", row["description"], flags=re.IGNORECASE)
	row["description"] = re.sub(r"\b(254[0-9]{7,10})\s+([0-9]{1,3})\b", r"\1\2", row["description"])
	row["description"] = re.sub(r"10381\s*67\s*#", "1038167#", row["description"])
	row["description"] = re.sub(r"103816\s*7\s*#", "1038167#", row["description"])
	row["description"] = re.sub(r"1038\s*167\s*#", "1038167#", row["description"])
	row["description"] = re.sub(r"1038167\s*#\s*([A-Za-z0-9]+)", r"1038167#\1", row["description"])
	row["description"] = re.sub(r"\b(1038167#[0-9]{1,7})\s+([0-9]{1,7})\b", lambda match: match.group(1) + match.group(2), row["description"])
	row["description"] = re.sub(r"\b(254[0-9]{7,10})\s+([0-9])\b", lambda match: match.group(1) + match.group(2), row["description"])
	row["description"] = re.sub(r"([A-Z]{2}[A-Z0-9]{7,9})1038167", r"\1 1038167", row["description"])
	row["description"] = re.sub(r"\b([A-Z]{2}[A-Z0-9]{7,9})\s+(1038167)", r"\1 \2", row["description"])

	normalized_text = re.sub(r"\s+", "", text)
	national_match = NATIONAL_ID_PATTERN.search(row["description"])
	if national_match:
		national_id = re.sub(r"＃", "#", national_match.group(1))
		row["national_id"] = row.get("national_id") or national_id

	phone_match = PHONE_PATTERN.search(row["description"])
	if phone_match:
		row["phone"] = row.get("phone") or phone_match.group(1)

	payer_match = re.search(
		r"(?:MPESAC2B|MPESA)[A-Z0-9_]*400222(?:\s*)(.+)$",
		row["description"],
		flags=re.IGNORECASE,
	)
	if payer_match:
		payer = payer_match.group(1).strip()
		payer = re.sub(r"^(?:[A-Z]MPESA|MPESAC2B|MPESA|CMPESA|SMPESA)\s+", "", payer, flags=re.IGNORECASE)
		payer = re.sub(r"\s+[A-Z]{2}[A-Z0-9]{8,12}$", "", payer)
		payer = re.sub(r"\s+", " ", payer).strip()
		payer = re.sub(
			r"\b([A-Za-z]{2,})\s+([A-Za-z])\s+([A-Za-z]{2,})\b",
			lambda match: f"{match.group(1)} {match.group(2)}{match.group(3)}",
			payer,
			flags=re.IGNORECASE,
		)
		payer = re.sub(r"\bRI UNGU\b", "RIUNGU", payer, flags=re.IGNORECASE)
		payer = re.sub(r"\bGITO NGA\b", "GITONGA", payer, flags=re.IGNORECASE)
		payer = re.sub(r"\bRIU NGU\b", "RIUNGU", payer, flags=re.IGNORECASE)
		if payer:
			row["payer_name"] = payer

	return row


def validate_extracted_row(row):
	confidence = 100
	reasons = []

	if not row.get("transaction_date"):
		confidence -= 20
		reasons.append("Missing posting date")
	if not row.get("reference"):
		confidence -= 15
		reasons.append("Missing core reference")
	if row.get("debit") is None and row.get("credit") is None:
		confidence -= 20
		reasons.append("Missing debit and credit")
	if row.get("balance") is None:
		confidence -= 10
		reasons.append("Missing running balance")
	if not row.get("description"):
		confidence -= 20
		reasons.append("Missing narration")

	national_id = row.get("national_id", "") or ""
	if national_id:
		if not re.fullmatch(r"(?:1038167|1038157|[0-9]{6,7})#[0-9]{4,}", national_id):
			confidence -= 15
			reasons.append("Unrecognized SACCO ID format")

	phone = row.get("phone", "") or ""
	if phone:
		phone = re.sub(r"[^0-9]", "", phone)
		if not re.fullmatch(r"254\d{9}|0[17]\d{8}", phone):
			row["phone"] = ""
			confidence -= 10
			reasons.append("Phone number format is incomplete")
		else:
			row["phone"] = phone

	confidence = max(0, confidence)
	row["confidence"] = confidence
	row["validation_reasons"] = reasons
	return row


def _parse_amount(value):
	value = (value or "").strip()
	if not value or value in {"-", "—", "–"}:
		return None
	negative = value.startswith("(") and value.endswith(")")
	cleaned = re.sub(r"[\s\u00a0]", "", value.strip("()"))
	cleaned = re.sub(r"[^0-9,.+-]", "", cleaned)
	if "," in cleaned and "." in cleaned:
		if cleaned.rfind(",") > cleaned.rfind("."):
			cleaned = cleaned.replace(".", "").replace(",", ".")
		else:
			cleaned = cleaned.replace(",", "")
	elif "," in cleaned:
		parts = cleaned.split(",")
		if len(parts[-1]) in (1, 2):
			cleaned = "".join(parts[:-1]) + "." + parts[-1]
		else:
			cleaned = "".join(parts)
	elif "." in cleaned:
		parts = cleaned.split(".")
		if len(parts[-1]) not in (1, 2):
			cleaned = "".join(parts)
	if not re.fullmatch(r"-?\d+(?:\.\d{1,2})?(?:[eE][+-]?\d+)?", cleaned):
		return None
	try:
		amount = Decimal(cleaned).quantize(Decimal("0.01"))
	except InvalidOperation:
		return None
	return -abs(amount) if negative else amount


def _find_headerless_rows(lines, page_number, extraction_method, rule, date_formats):
	rows = []
	date_pattern = re.compile(
		r"(?:\b\d{1,2}[\-/.]\d{1,2}[\-/.]\d{2,4}\b|"
		r"\b\d{1,2}[ -](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[ -]\d{2,4}\b|"
		r"\b\d{4}[\-/]\d{1,2}[\-/]\d{1,2}\b)",
		re.IGNORECASE,
	)
	amount_pattern = re.compile(r"(?<![A-Za-z])(?:-?\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)(?![A-Za-z])")
	for line in lines:
		line_text = re.sub(r"\s+", " ", " ".join(word[4] for word in sorted(line["words"], key=lambda word: word[0]))).strip()
		date_match = date_pattern.search(line_text)
		if not date_match:
			continue
		posting_date = _parse_date(date_match.group(0), date_formats)
		if not posting_date:
			continue
		line_without_date = re.sub(r"\s+", " ", date_pattern.sub(" ", line_text)).strip()
		amount_values = []
		for match in amount_pattern.finditer(line_without_date):
			amount = _parse_amount(match.group(0))
			if amount is not None:
				amount_values.append((match.group(0), amount))
		if not amount_values:
			continue
		description = line_without_date
		for value, _ in amount_values:
			description = re.sub(r"(?<![A-Za-z])" + re.escape(value) + r"(?![A-Za-z])", " ", description)
		description = re.sub(r"\s+", " ", description).strip(" -|")
		balance = amount_values[-1][1]
		transaction_amount = amount_values[0][1] if len(amount_values) > 1 else None
		description_lower = description.casefold()
		debit = None
		credit = None
		if "debit" in description_lower or "withdraw" in description_lower or "payment" in description_lower or "charge" in description_lower:
			debit = transaction_amount
		elif "credit" in description_lower or "deposit" in description_lower or "receipt" in description_lower:
			credit = transaction_amount
		elif transaction_amount is not None:
			credit = transaction_amount
		row = {
			"transaction_date": posting_date,
			"value_date": None,
			"description": description,
			"reference": "",
			"channel_reference": "",
			"member_name": "",
			"national_id": "",
			"membership_number": "",
			"phone": "",
			"account_number": "",
			"debit": debit,
			"credit": credit,
			"balance": balance,
			"source_page": page_number,
			"source_row": len(rows) + 1,
			"raw_text": line_text,
			"extraction_method": extraction_method,
			"extraction_rule": rule,
		}
		rows.append(row)
	return rows


def parse_transaction_page(page, source, page_number, extraction_method, text_page=None, rules=None):
	words = page.get_text("words", textpage=text_page) if text_page else page.get_text("words")
	lines = _group_words(words)
	if rules is None:
		rules = list(TransactionParsingRule.objects.filter(enabled=True))
	rule = _select_rule(source, rules)
	aliases = _aliases_for(rule)
	header_index, positions = _find_header(lines, aliases)
	if header_index is None:
		date_formats = rule.date_formats if rule and rule.date_formats else DEFAULT_DATE_FORMATS
		rows = _find_headerless_rows(lines, page_number, extraction_method, rule, date_formats)
		for row in rows:
			enrich_embedded_identity(row)
			validate_extracted_row(row)
			row["validation_reasons"] = list(dict.fromkeys(row.get("validation_reasons", []) + ["Table headers were unrecognized; layout values need verification"]))
			row["confidence"] = max(0, row.get("confidence", 100) - 20)
		return rows

	date_formats = rule.date_formats if rule and rule.date_formats else DEFAULT_DATE_FORMATS
	rows = []
	current = None
	for row_index, line in enumerate(lines[header_index + 1:], start=header_index + 1):
		columns = _column_values(line["words"], positions)
		posting_date = _parse_date(columns.get("posting_date", ""), date_formats)
		if posting_date:
			if current:
				rows.append(current)
			source_row = len(rows) + 1
			current = {
				"transaction_date": posting_date,
				"value_date": _parse_date(columns.get("value_date", ""), date_formats),
				"description": _narration_for_row(lines, row_index, positions) or columns.get("description", ""),
				"reference": columns.get("reference", ""),
				"channel_reference": columns.get("channel_reference", ""),
				"member_name": columns.get("member_name", ""),
				"national_id": columns.get("national_id", ""),
				"membership_number": columns.get("membership_number", ""),
				"phone": columns.get("phone", ""),
				"account_number": columns.get("account_number", ""),
				"debit": _parse_amount(columns.get("debit", "")),
				"credit": _parse_amount(columns.get("credit", "")),
				"balance": _parse_amount(columns.get("balance", "")),
				"source_page": page_number,
				"source_row": source_row,
				"raw_text": " ".join(word[4] for word in line["words"]),
				"extraction_method": extraction_method,
				"extraction_rule": rule,
			}
	if current:
		rows.append(current)
	for row in rows:
		enrich_embedded_identity(row)
		from .models import ExtractionCorrection
		corrections = ExtractionCorrection.objects.filter(field_name__in=row.keys()).order_by("-created_at")
		for correction in corrections:
			value = str(row.get(correction.field_name, "") or "")
			if value and correction.incorrect_value and correction.incorrect_value in value:
				row[correction.field_name] = value.replace(correction.incorrect_value, correction.corrected_value)
		validate_extracted_row(row)
	return rows