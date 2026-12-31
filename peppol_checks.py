"""Checks for data that cannot become a valid Peppol document.

These run before export, next to the general checks in invoice_checks.py. They are
separate because older reviewed examples stay useful for training without them.
The complete official validation is in tools/peppol_validate.py.
"""

from __future__ import annotations

from datetime import date
import re

from invoice_checks import validate_invoice_data
from reconcile import iban_ok
from ubl_builder import (
    VAT_ENDPOINT_SCHEMES,
    ZERO,
    ZERO_VAT_REASONS,
    _normalise_date,
    calculate,
    country_code,
    endpoint,
    is_credit_note,
    payment_means_code,
    registration_number,
    text_value,
    vat_number,
    zero_vat_category,
)


ENDPOINT_FORMATS = {
    "0106": (r"\d{8}", "8 digits"),
    "0190": (r"\d{20}", "20 digits"),
    "0208": (r"[01]\d{9}", "10 digits starting with 0 or 1"),
    "9944": (r"NL\d{9}B\d{2}", "NL123456789B01"),
}


def _belgian_number_ok(digits: str) -> bool:
    return bool(re.fullmatch(r"[01]\d{9}", digits)) and 97 - int(digits[:8]) % 97 == int(digits[8:])


def validate_peppol(data: dict) -> list[dict]:
    issues: list[dict] = []

    def error(code: str, message: str):
        issues.append({"severity": "error", "code": code, "message": message})

    def warn(code: str, message: str):
        issues.append({"severity": "warn", "code": code, "message": message})

    credit_note = is_credit_note(data)
    countries = {prefix: country_code(data, prefix) for prefix in ("supplier", "buyer")}
    totals = calculate(data)

    # Document
    kind = text_value(data, "invoice_type_code", default="380")
    if kind == "384" and countries not in ({"supplier": c, "buyer": c} for c in ("DE", "SK")):
        error("invoice-type", "Peppol allows type 384 only within Germany or Slovakia. Use 380, or 381 for a credit note.")
    elif kind not in {"380", "381", "384"}:
        error("invoice-type", f"Unknown invoice type: {kind}. Use 380 (invoice) or 381 (credit note).")
    if credit_note and not text_value(data, "preceding_invoice_ref") and countries["supplier"] == "NL":
        error("missing-original-invoice", "A Dutch credit note must name the original invoice number.")
    if not credit_note and totals.incl < 0:
        warn("negative-invoice", "The total is negative. If this is a credit note, choose type 381.")
    if not re.fullmatch(r"[A-Z]{3}", text_value(data, "currency", default="EUR").upper()):
        error("bad-currency", "Currency must be a three-letter code such as EUR.")
    for key in ("issue_date", "due_date", "delivery_date"):
        value = _normalise_date(text_value(data, key))
        try:
            if value:
                date.fromisoformat(value)
        except ValueError:
            error("bad-date", f"{key} is not an existing date: {value}")

    # Parties
    for prefix, name in (("supplier", "Supplier"), ("buyer", "Buyer")):
        country = countries[prefix]
        if not re.fullmatch(r"[A-Z]{2}", country):
            error("bad-country", f"{name} country must be a two-letter code such as NL: {country}")
        entered = text_value(data, f"{prefix}_endpoint")
        address, scheme = endpoint(data, prefix)
        pattern, example = ENDPOINT_FORMATS.get(scheme, (r"\S+", ""))
        if entered and not re.match(r"^(?:iso6523-actorid-upis::)?\d{4}\s*:\s*\S+$", entered):
            error("bad-peppol-id", f"{name} Peppol ID must look like 0106:12345678.")
        elif not address:
            error("missing-peppol-id", f"{name} has no Peppol ID, and none can be derived from a KvK or VAT number.")
        elif not re.fullmatch(pattern, address):
            error("bad-peppol-id", f"{name} Peppol ID {scheme}:{address} is not valid; expected {example}.")

        vat = vat_number(data, prefix)
        if vat.startswith("NL") and not re.fullmatch(r"NL\d{9}B\d{2}", vat):
            error("bad-vat-number", f"{name} VAT number must look like NL123456789B01: {vat}")
        elif vat and vat[:2] not in VAT_ENDPOINT_SCHEMES and not re.match(r"EL|XI", vat):
            warn("bad-vat-number", f"{name} VAT number has an unusual country prefix: {vat}")
        number, scheme = registration_number(data, prefix)
        if text_value(data, f"{prefix}_kvk") and not number:
            warn("bad-kvk-number", f"{name} registration number has the wrong length and will be left out.")
        elif scheme == "0208" and not _belgian_number_ok(number):
            error("bad-kvk-number", f"{name} Belgian enterprise number is not valid: {number}")
        if countries["supplier"] == "NL" and country == "NL":
            missing = [key for key in ("address", "postcode", "city") if not text_value(data, f"{prefix}_{key}")]
            if missing:
                error("incomplete-address", f"{name} address needs: {', '.join(missing)}.")

    # VAT
    if not vat_number(data, "supplier"):
        error("missing-supplier-vat", "Supplier VAT number is required for the VAT breakdown.")
    if "0" in totals.tax:
        category = zero_vat_category(data)
        if text_value(data, "zero_vat_reason").upper() not in ZERO_VAT_REASONS:
            warn("zero-vat-reason", f"0% VAT will be exported as category {category}. Choose the reason for 0% VAT to be sure.")
        if category in {"AE", "K"} and not vat_number(data, "buyer"):
            error("missing-buyer-vat", "Reverse charge and intra-community supply need the buyer's VAT number.")
        if category == "K" and not text_value(data, "delivery_date"):
            error("missing-delivery-date", "Intra-community supply needs a delivery date.")

    line_rates = {line.rate for line in totals.lines}
    for rate in sorted(line_rates - set(totals.tax)):
        error("vat-rate-mismatch", f"Lines use {rate}% VAT, but the VAT breakdown has no {rate}% row.")
    for rate in sorted(set(totals.tax) - line_rates):
        error("vat-rate-mismatch", f"The VAT breakdown has a {rate}% row, but no line uses {rate}% VAT.")
    if len(totals.tax) > 1:
        for index, item in enumerate(data.get("line_items") or [], 1):
            if not text_value(item, "vat_rate"):
                warn("missing-line-vat", f"Line {index} has no VAT rate, and the invoice has more than one.")
    off = {rate: sum((amount for amount, of in totals.adjustments if of == rate), ZERO) for rate in totals.tax}
    for rate, (base, _vat) in totals.tax.items():
        expected = sum((line.net for line in totals.lines if line.rate == rate), ZERO) - off[rate]
        if rate in line_rates and abs(expected - base) > (1 if rate != "0" else 0):
            error("vat-base-mismatch", f"Lines at {rate}% VAT add up to {expected:.2f}, but the VAT base is {base:.2f}.")

    # Totals
    if totals.line_sum - sum((amount for amount, _rate in totals.adjustments), ZERO) != totals.excl:
        error(
            "line-sum-mismatch",
            f"Lines add up to {totals.line_sum:.2f}, but the total excl. VAT is {totals.excl:.2f}. "
            "Add missing lines (such as shipping), or enter the invoice discount.",
        )
    if sum((vat for _base, vat in totals.tax.values()), ZERO) != totals.vat:
        error("vat-total-mismatch", "The VAT amounts do not add up to the total VAT.")
    if totals.excl + totals.vat != totals.incl:
        error("inclusive-total-mismatch", f"Total excl. VAT plus VAT is {totals.excl + totals.vat:.2f}, not {totals.incl:.2f}.")
    if totals.incl - totals.prepaid + totals.rounding != totals.payable:
        error("payable-mismatch", "The payable amount is higher than the total incl. VAT.")
    elif totals.prepaid:
        warn("prepaid", f"{totals.prepaid:.2f} will be exported as already paid.")

    # Payment
    if not credit_note and totals.payable > 0:
        code = payment_means_code(data)
        if code in {"30", "58"} and not text_value(data, "supplier_iban"):
            error("missing-iban", "Payment by bank transfer needs the supplier IBAN.")
        elif text_value(data, "supplier_iban") and not iban_ok(text_value(data, "supplier_iban")):
            error("bad-iban", "The supplier IBAN contains a mistake: its check digits do not match.")
        if code in {"49", "59"} and not text_value(data, "mandate_ref"):
            error("missing-mandate", "Direct debit needs a mandate reference.")
        if set(countries.values()) == {"NL"} and code not in {"30", "48", "49", "57", "58", "59"}:
            error("payment-means", f"Payment means {code} is not allowed between Dutch parties.")
    return issues


def validate_for_export(data: dict) -> list[dict]:
    """General and Peppol checks together, without reporting the same problem twice."""
    issues = validate_invoice_data(data)
    seen = {(issue["code"], issue["severity"]) for issue in issues}
    return issues + [issue for issue in validate_peppol(data) if (issue["code"], issue["severity"]) not in seen]
