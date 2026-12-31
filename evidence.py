"""Compare extracted data with the invoice text, to catch values the AI made up."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import re

from amounts import parse_decimal
from my_company import compact, is_own_vat
from reconcile import CENT, printed_amounts


MONTHS = {
    name: number
    for number, names in enumerate(
        ("jan", "feb", "mar maa mrt mär", "apr", "may mei mai", "jun", "jul", "aug", "sep", "oct okt", "nov", "dec dez"), 1
    )
    for name in names.split()
}

NUMBERS = {
    "invoice_id": "Invoice number",
    "supplier_vat": "Supplier VAT number",
    "supplier_iban": "Supplier IBAN",
    "supplier_kvk": "Supplier KvK number",
    "buyer_vat": "Buyer VAT number",
    "buyer_kvk": "Buyer KvK number",
}
AMOUNTS = {
    "total_excl_vat": "Total excl. VAT",
    "total_vat": "Total VAT",
    "total_incl_vat": "Total incl. VAT",
}


def printed_dates(text: str) -> set[str]:
    """Dates in the text as YYYY-MM-DD, in the usual European and English notations."""
    found = set()

    def add(year, month, day):
        try:
            found.add(date(int(year) + (2000 if int(year) < 100 else 0), int(month), int(day)).isoformat())
        except ValueError:
            pass

    for year, month, day in re.findall(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", text):
        add(year, month, day)
    for day, month, year in re.findall(r"\b(\d{1,2})[./ -](\d{1,2})[./ -](\d{4}|\d{2})\b", text):
        add(year, month, day)
    for day, month, year in re.findall(r"\b(\d{1,2})[. -]{0,2}([A-Za-zä]{3})[a-z]*[. -]{1,2}(\d{4})\b", text):
        add(year, MONTHS.get(month.lower(), 0), day)
    for month, day, year in re.findall(r"\b([A-Za-z]{3})[a-z]*\.? (\d{1,2}),? (\d{4})\b", text):
        add(year, MONTHS.get(month.lower(), 0), day)
    return found


def not_on_invoice(data: dict, text: str, company: dict | None = None) -> list[str]:
    """Key values that are not printed on the invoice. The user's own numbers need no proof."""
    company = company or {}
    if not text.strip():
        return []
    problems = []
    printed_text = compact(text)
    for key, label in NUMBERS.items():
        value = compact(data.get(key))
        if key == "buyer_vat" and is_own_vat(value, company) or key == "buyer_kvk" and value == compact(company.get("kvk")):
            continue
        # An added country prefix is fine.
        if value and value not in printed_text and not (key.endswith("_vat") and value[2:] in printed_text):
            problems.append(f"{label} {data[key]} is not printed on the invoice.")
    printed = printed_amounts(text)
    for key, label in AMOUNTS.items():
        value = abs(parse_decimal(data.get(key)))
        if value and value.quantize(CENT) not in printed:
            problems.append(f"{label} {data[key]} is not printed on the invoice.")
    dates = printed_dates(text)
    for key, label in (("issue_date", "Invoice date"), ("due_date", "Due date")):
        value = str(data.get(key) or "")
        if dates and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) and value not in dates:
            problems.append(f"{label} {value} is not printed on the invoice.")
    return problems


def supplier_vat_from_footer(text: str) -> str:
    """The VAT number printed on one line with a KvK number or IBAN belongs to the supplier."""
    found = set()
    for line in text.splitlines():
        if re.search(r"kvk|k\.v\.k|iban|handelsreg", line, re.I):
            found |= set(re.findall(r"\b[A-Z]{2}\d{9}B\d{2}\b", line))
    return found.pop() if len(found) == 1 else ""


def extraction_problems(data: dict, text: str, company: dict | None = None) -> list[str]:
    """What the AI should look at again."""
    problems = not_on_invoice(data, text, company)

    vat = supplier_vat_from_footer(text)
    if vat and compact(data.get("supplier_vat")) != vat:
        problems.append(
            f"The company with VAT number {vat} is the supplier: its VAT number is printed with its bank or KvK "
            "details. The addressee is the buyer. Check the names, addresses and numbers of both."
        )
    for key in ("supplier_name", "buyer_name", "issue_date", "total_incl_vat"):
        if not data.get(key):
            problems.append(f"{key} is missing.")

    for prefix in ("supplier", "buyer"):
        name = str(data.get(f"{prefix}_name") or "").strip()
        if name and (name == str(data.get(f"{prefix}_address") or "").strip() or re.search(r"(nummer|number|adres|address):?$", name, re.I)):
            problems.append(f"{prefix}_name '{name}' is a label or an address, not a name.")

    excl, vat_total, incl = (abs(parse_decimal(data.get(key))) for key in AMOUNTS)
    if incl and abs(excl + vat_total - incl) > Decimal("0.02"):
        problems.append(f"total_excl_vat {excl} + total_vat {vat_total} is not total_incl_vat {incl}.")
    items = [item for item in data.get("line_items") or [] if isinstance(item, dict)]
    total = abs(sum((parse_decimal(item.get("net_amount")) for item in items), Decimal("0")))
    discount = abs(parse_decimal(data.get("discount_amount")))
    if excl and min(abs(total - excl), abs(total - discount - excl)) > Decimal("0.02"):
        problems.append(
            f"The net_amount of the line_items adds up to {total}, but total_excl_vat is {excl}: difference {excl - total}. "
            "Look for missing lines, headings or subtotals listed as lines, and wrong quantities or line totals."
        )
    return problems


def check_against_text(data: dict, text: str, company: dict | None = None) -> list[dict]:
    """Warnings for the Checks tab."""
    return [{"severity": "warn", "code": "not-on-invoice", "message": message} for message in not_on_invoice(data, text, company)]
