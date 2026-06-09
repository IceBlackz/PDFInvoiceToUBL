"""Internal invoice data checks before UBL export.

These checks catch common extraction/correction mistakes. They do not replace
official Peppol Schematron validation.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Iterable


MONEY_QUANT = Decimal("0.01")
TOLERANCE = Decimal("0.02")


def _decimal(raw) -> Decimal:
    if raw is None:
        return Decimal("0")
    text = str(raw).strip()
    if not text or text == "null":
        return Decimal("0")
    negative = text.endswith("-") or text.startswith("-")
    text = text.strip("-")
    text = re.sub(r"[^\d,\.]", "", text)
    if not text:
        return Decimal("0")
    if re.search(r",\d{1,4}$", text):
        text = text.replace(".", "").replace(",", ".")
    elif text.count(".") > 1:
        parts = text.split(".")
        text = "".join(parts[:-1]) + "." + parts[-1]
    try:
        value = Decimal(text)
    except InvalidOperation:
        return Decimal("0")
    return -value if negative else value


def _money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def _is_empty(value) -> bool:
    return value is None or str(value).strip() in ("", "null")


def _issue(severity: str, code: str, message: str) -> dict:
    return {"severity": severity, "code": code, "message": message}


def _date_ok(value) -> bool:
    return bool(re.match(r"^\d{4}-\d{2}-\d{2}$", str(value or "")))


def _line_items(data: dict) -> Iterable[dict]:
    return data.get("line_items") or []


def validate_invoice_data(data: dict) -> list[dict]:
    issues: list[dict] = []

    for field in ("invoice_id", "issue_date", "currency", "supplier_name", "buyer_name"):
        if _is_empty(data.get(field)):
            issues.append(_issue("error", "missing-field", f"Missing required field: {field}"))

    if _is_empty(data.get("buyer_ref")) and _is_empty(data.get("order_ref")):
        issues.append(_issue(
            "error",
            "missing-reference",
            "Peppol requires either buyer_ref or order_ref.",
        ))

    for prefix in ("supplier", "buyer"):
        if _is_empty(data.get(f"{prefix}_country")):
            issues.append(_issue("warn", "missing-country", f"Missing {prefix}_country; UBL builder will default to NL."))
        if _is_empty(data.get(f"{prefix}_address")):
            issues.append(_issue("warn", "missing-address", f"Missing {prefix}_address."))
        if _is_empty(data.get(f"{prefix}_postcode")):
            issues.append(_issue("warn", "missing-postcode", f"Missing {prefix}_postcode."))
        if _is_empty(data.get(f"{prefix}_city")):
            issues.append(_issue("warn", "missing-city", f"Missing {prefix}_city."))

    for field in ("issue_date", "due_date", "order_date", "delivery_date"):
        if not _is_empty(data.get(field)) and not _date_ok(data.get(field)):
            issues.append(_issue("error", "bad-date", f"{field} must be YYYY-MM-DD: {data.get(field)}"))

    items = list(_line_items(data))
    if not items:
        issues.append(_issue("error", "missing-lines", "No invoice line items were extracted."))
    else:
        for index, item in enumerate(items, 1):
            if _is_empty(item.get("description")):
                issues.append(_issue("error", "missing-line-description", f"Line {index} has no description."))
            if _decimal(item.get("quantity")) <= 0:
                issues.append(_issue("error", "bad-line-quantity", f"Line {index} quantity must be greater than zero."))
            if _decimal(item.get("net_amount")) < 0:
                issues.append(_issue("error", "bad-line-net", f"Line {index} net_amount must not be negative."))

            qty = _decimal(item.get("quantity"))
            unit_price = _decimal(item.get("unit_price"))
            net = _decimal(item.get("net_amount"))
            discount_pct = _decimal(item.get("discount_pct"))
            if qty > 0 and unit_price > 0 and discount_pct >= 0:
                expected = unit_price * qty * (Decimal("1") - (discount_pct / Decimal("100")))
                if discount_pct and abs(_money(expected) - _money(net)) > TOLERANCE:
                    issues.append(_issue(
                        "warn",
                        "line-total-mismatch",
                        f"Line {index} net_amount {net} does not match unit_price*quantity-discount {expected:.2f}.",
                    ))

    line_sum = sum((_decimal(item.get("net_amount")) for item in items), Decimal("0"))
    subtotal = _decimal(data.get("subtotal"))
    discount = _decimal(data.get("discount_amount"))
    total_excl = _decimal(data.get("total_excl_vat"))
    total_vat = _decimal(data.get("total_vat"))
    total_incl = _decimal(data.get("total_incl_vat"))
    payment_discount = _decimal(data.get("payment_discount"))
    payable = _decimal(data.get("payable_amount") or data.get("total_incl_vat"))

    if subtotal and abs(_money(line_sum) - _money(subtotal)) > TOLERANCE:
        already_discounted = abs(_money(line_sum) - _money(total_excl)) <= TOLERANCE
        if not already_discounted:
            issues.append(_issue(
                "warn",
                "subtotal-mismatch",
                f"Sum of line net amounts {line_sum:.2f} does not match subtotal {subtotal:.2f}.",
            ))

    if subtotal and discount and total_excl:
        expected_excl = subtotal - discount
        already_discounted = abs(_money(line_sum) - _money(total_excl)) <= TOLERANCE
        if not already_discounted and abs(_money(expected_excl) - _money(total_excl)) > TOLERANCE:
            issues.append(_issue(
                "error",
                "discount-total-mismatch",
                f"subtotal - discount = {expected_excl:.2f}, but total_excl_vat is {total_excl:.2f}.",
            ))

    tax_lines = data.get("tax_lines") or []
    if not tax_lines:
        issues.append(_issue("warn", "missing-tax-lines", "No tax_lines were extracted."))
    else:
        tax_sum = Decimal("0")
        for index, tax_line in enumerate(tax_lines, 1):
            rate = _decimal(tax_line.get("rate"))
            base = _decimal(tax_line.get("base"))
            amount = _decimal(tax_line.get("amount"))
            tax_sum += amount
            expected = base * rate / Decimal("100")
            if rate and abs(_money(expected) - _money(amount)) > TOLERANCE:
                issues.append(_issue(
                    "error",
                    "tax-line-mismatch",
                    f"Tax line {index}: base*rate is {expected:.2f}, but VAT amount is {amount:.2f}.",
                ))
        if total_vat and abs(_money(tax_sum) - _money(total_vat)) > TOLERANCE:
            issues.append(_issue(
                "error",
                "tax-total-mismatch",
                f"Sum of tax lines {tax_sum:.2f} does not match total_vat {total_vat:.2f}.",
            ))

    if total_excl or total_vat:
        expected_incl = total_excl + total_vat
        if abs(_money(expected_incl) - _money(total_incl)) > TOLERANCE:
            issues.append(_issue(
                "error",
                "inclusive-total-mismatch",
                f"total_excl_vat + total_vat = {expected_incl:.2f}, but total_incl_vat is {total_incl:.2f}.",
            ))

    if total_incl:
        expected_payable = total_incl - payment_discount
        if abs(_money(expected_payable) - _money(payable)) > TOLERANCE:
            issues.append(_issue(
                "warn",
                "payable-mismatch",
                f"total_incl_vat - payment_discount = {expected_payable:.2f}, but payable_amount is {payable:.2f}.",
            ))

    return issues
