"""Repair common AI mistakes using what the invoice itself says.

Every correction needs proof: the new value is printed in the invoice text, or it
makes amounts agree with a printed total. Anything else stays as the AI returned
it, for the checks and the user to judge.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
import re

from amounts import parse_decimal


CENT = Decimal("0.01")
TOLERANCE = Decimal("0.02")
TOTAL_FIELDS = (
    "subtotal", "discount_amount", "total_excl_vat", "total_vat", "total_incl_vat", "payable_amount", "payment_discount",
)


def _blank(value) -> bool:
    return value is None or str(value).strip() in ("", "null")


def _round(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _close(left: Decimal, right: Decimal, tolerance: Decimal = TOLERANCE) -> bool:
    return abs(left - right) <= tolerance


def printed_amounts(text: str) -> set[Decimal]:
    """All amounts with two decimals in the invoice text, without sign."""
    return {
        abs(parse_decimal(match))
        for match in re.findall(r"(?<![\d.,])\d{1,3}(?:[. ]?\d{3})*[.,]\d{2}(?!\d)|(?<![\d.,])\d+[.,]\d{2}(?!\d)", text)
    }


def iban_ok(iban: str) -> bool:
    iban = re.sub(r"\s", "", iban).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", iban):
        return False
    return int("".join(str(int(char, 36)) for char in iban[4:] + iban[:4])) % 97 == 1


def _fix_document(data: dict, text: str) -> None:
    if str(data.get("invoice_type_code") or "") == "381" and not re.search(r"credit|avoir|gutschrift", text, re.I):
        data["invoice_type_code"] = "380"
    if str(data.get("invoice_type_code") or "") != "381":
        data["preceding_invoice_ref"] = None
    if not _blank(data.get("mandate_ref")) and _blank(data.get("payment_means")):
        data["payment_means"] = "59"
    bic = re.sub(r"\s", "", str(data.get("supplier_bic") or "")).upper()
    if bic and not (re.fullmatch(r"[A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?", bic) and bic in re.sub(r"\s", "", text).upper()):
        data["supplier_bic"] = None


def _fix_parties(data: dict, text: str) -> None:
    for prefix in ("supplier", "buyer"):
        # A Dutch postcode is "1234 AB"; the letters sometimes end up in the city.
        postcode = str(data.get(f"{prefix}_postcode") or "").strip()
        city = str(data.get(f"{prefix}_city") or "").strip()
        letters = re.match(r"([A-Z]{2})(?:\s+|$)(.*)", city)
        if re.fullmatch(r"\d{4}", postcode) and letters and re.search(rf"{postcode}\s?{letters.group(1)}\b", text):
            data[f"{prefix}_postcode"] = f"{postcode} {letters.group(1)}"
            city = letters.group(2)
            if not city:
                found = re.search(rf"{postcode} ?{letters.group(1)}[ ,]+([A-Za-z][A-Za-z' -]*[A-Za-z])", text)
                city = found.group(1) if found else ""
            data[f"{prefix}_city"] = city or None

    if _blank(data.get("supplier_kvk")):
        # Dutch suppliers must print their own number, so the only one on the invoice is theirs.
        numbers = set(re.findall(r"(?:kvk|k\.v\.k\.|kamer van koophandel|handelsreg)[^\d\n]{0,30}(\d{8})(?!\d)", text, re.I))
        if len(numbers) == 1:
            data["supplier_kvk"] = numbers.pop()
            if str(data.get("buyer_kvk") or "").strip() == data["supplier_kvk"]:
                data["buyer_kvk"] = None


def _fix_totals(data: dict, printed: set[Decimal]) -> None:
    for key in TOTAL_FIELDS:
        value = parse_decimal(data.get(key))
        if not _blank(data.get(key)) and value != _round(value):
            data[key] = str(_round(value))

    excl, vat, incl = (abs(parse_decimal(data.get(key))) for key in ("total_excl_vat", "total_vat", "total_incl_vat"))
    if incl and vat and not _close(excl + vat, incl) and incl - vat in printed:
        # Typically the subtotal before an invoice discount.
        sign = "-" if parse_decimal(data.get("total_excl_vat")) < 0 else ""
        data["total_excl_vat"] = f"{sign}{incl - vat}"
        tax_lines = data.get("tax_lines") or []
        if len(tax_lines) == 1 and _close(abs(parse_decimal(tax_lines[0].get("base"))), excl):
            tax_lines[0]["base"] = data["total_excl_vat"]

    _fix_vat_from_print(data, printed)
    _fix_excl_from_print(data, printed)
    _fix_vat_rows(data, printed)
    _fix_single_vat_row(data, printed)

    # A payment discount is often printed excluding its own VAT.
    discount = abs(parse_decimal(data.get("payment_discount")))
    difference = incl - abs(parse_decimal(data.get("payable_amount")))
    if discount and discount < difference <= discount * Decimal("1.26"):
        data["payment_discount"] = str(difference)


def _fix_total_read_as_excl(data: dict, printed: set[Decimal]) -> None:
    """The total including VAT was read as the total excluding VAT, and VAT was added again."""
    excl, vat, incl = (abs(parse_decimal(data.get(key))) for key in ("total_excl_vat", "total_vat", "total_incl_vat"))
    lines = abs(sum((parse_decimal(item.get("net_amount")) for item in data.get("line_items") or []), Decimal("0")))
    if vat and lines + vat == excl and {lines, vat, excl} <= printed and incl not in printed:
        data["total_excl_vat"], data["total_incl_vat"] = str(lines), str(excl)
        if _close(abs(parse_decimal(data.get("payable_amount"))), incl):
            data["payable_amount"] = str(excl)


def _drop_summary_lines(data: dict) -> None:
    """Remove a summary, such as totals per product group, that was listed after the real lines.

    Proof: these lines have no quantity or price, and together they are the invoice total again.
    """
    items = [item for item in data.get("line_items") or [] if isinstance(item, dict)]
    summary = [item for item in items if not parse_decimal(item.get("quantity")) and not parse_decimal(item.get("unit_price"))]
    excl = abs(parse_decimal(data.get("total_excl_vat")))
    total = sum((parse_decimal(item.get("net_amount")) for item in summary), Decimal("0"))
    if excl and len(summary) < len(items) and _close(abs(total), excl):
        data["line_items"] = [item for item in items if item not in summary]


def _vat_is_on_another_row(data: dict, row: dict) -> bool:
    """True when another row carries the VAT, so this one is only for free items."""
    return any(other is not row and parse_decimal(other.get("amount")) for other in data.get("tax_lines") or [])


def _fix_excl_from_print(data: dict, printed: set[Decimal]) -> None:
    """Totals contradict each other: use the only printed pair that adds up to the printed total."""
    excl, vat, incl = (abs(parse_decimal(data.get(key))) for key in ("total_excl_vat", "total_vat", "total_incl_vat"))
    if not vat or incl not in printed or _close(excl + vat, incl):
        return
    pairs = [amount for amount in printed if incl * Decimal("0.05") < amount <= incl * Decimal("0.2") and incl - amount in printed]
    if len(pairs) == 1:
        data["total_excl_vat"], data["total_vat"] = str(incl - pairs[0]), str(pairs[0])


def _fix_vat_rows(data: dict, printed: set[Decimal]) -> None:
    """Rows that do not add up to the total VAT: a printed base and amount that belong together win."""
    rows = [row for row in data.get("tax_lines") or [] if parse_decimal(row.get("amount"))]
    vat, excl = abs(parse_decimal(data.get("total_vat"))), abs(parse_decimal(data.get("total_excl_vat")))
    if len(rows) < 2 or not vat or _close(sum(abs(parse_decimal(row.get("amount"))) for row in rows), vat):
        return
    fixed = []
    for row in rows:
        rate = abs(parse_decimal(row.get("rate"))) / 100
        found = [
            (base, amount) for base in printed for amount in printed
            if rate and base < excl and amount > 1 and _close(base * rate, amount, CENT)
        ]
        fixed.append(found)
    # Choose the combination that gives both printed totals.
    matches = [
        (first, second) for first in fixed[0] for second in fixed[1]
        if _close(first[0] + second[0], excl) and _close(first[1] + second[1], vat)
    ] if len(rows) == 2 else []
    if len(matches) == 1:
        for row, (base, amount) in zip(rows, matches[0]):
            row["base"], row["amount"] = str(base), str(amount)


def _fix_single_vat_row(data: dict, printed: set[Decimal]) -> None:
    """With one VAT rate, the row must equal the totals. Use those if they are printed and agree."""
    tax_lines = []
    for row in data.get("tax_lines") or []:
        if not parse_decimal(row.get("amount")) and abs(parse_decimal(row.get("base"))) < 1 and _vat_is_on_another_row(data, row):
            row["base"] = "0.00"  # A row for free items, such as 100 syringes of 0.01.
        else:
            tax_lines.append(row)
    excl, vat, incl = (abs(parse_decimal(data.get(key))) for key in ("total_excl_vat", "total_vat", "total_incl_vat"))
    if len(tax_lines) != 1 or not vat or not {excl, vat, incl} <= printed or excl + vat != incl:
        return
    row = tax_lines[0]
    rate = abs(parse_decimal(row.get("rate")))
    if _close(excl * rate / 100, vat) and not (
        _close(abs(parse_decimal(row.get("base"))), excl) and _close(abs(parse_decimal(row.get("amount"))), vat)
    ):
        row["base"], row["amount"] = str(data["total_excl_vat"]), str(data["total_vat"])


def _fix_vat_from_print(data: dict, printed: set[Decimal]) -> None:
    """Replace a VAT amount or total that is not on the invoice by the pair that is."""
    excl, vat, incl = (abs(parse_decimal(data.get(key))) for key in ("total_excl_vat", "total_vat", "total_incl_vat"))
    if not excl or excl not in printed or not vat or (vat in printed and incl in printed):
        return
    pairs = [amount for amount in printed if 0 < amount <= excl * Decimal("0.25") and excl + amount in printed]
    # Prefer an amount that is exactly a Dutch or Belgian VAT rate of the total.
    exact = [amount for amount in pairs if any(_close(excl * rate / 100, amount) for rate in (6, 9, 12, 21))]
    found = exact if len(exact) == 1 else pairs
    if len(found) != 1:
        return
    old_incl = incl
    data["total_vat"], data["total_incl_vat"] = str(found[0]), str(excl + found[0])
    if _close(abs(parse_decimal(data.get("payable_amount"))), old_incl):
        data["payable_amount"] = data["total_incl_vat"]
    tax_lines = data.get("tax_lines") or []
    if len(tax_lines) == 1:
        tax_lines[0]["base"], tax_lines[0]["amount"] = str(excl), str(found[0])


def _fix_lines(data: dict, printed: set[Decimal]) -> None:
    items = [item for item in data.get("line_items") or [] if isinstance(item, dict)]
    # Lines without any content, such as "shipping 0.00" or a heading, only cause errors.
    items = [
        item for item in items
        if parse_decimal(item.get("net_amount")) or parse_decimal(item.get("unit_price"))
        or not _blank(item.get("id")) or (_blank(item.get("net_amount")) and not _blank(item.get("quantity")))
    ]
    data["line_items"] = items
    excl = abs(parse_decimal(data.get("total_excl_vat")))
    if not items or not excl:
        return

    def net(item) -> Decimal:
        return parse_decimal(item.get("net_amount"))

    def calculated(item) -> Decimal:
        price = parse_decimal(item.get("unit_price"))
        factor = 1 - abs(parse_decimal(item.get("discount_pct"))) / 100
        return _round(price * (parse_decimal(item.get("quantity")) or 1) * factor)

    total = sum(map(net, items), Decimal("0"))
    discount = abs(parse_decimal(data.get("discount_amount")))
    if _close(abs(total), excl) or _close(abs(total) - discount, excl):
        return

    # Line totals including VAT, while the unit prices add up to the total excluding VAT.
    incl = abs(parse_decimal(data.get("total_incl_vat")))
    if _close(abs(total), incl) and _close(abs(sum(map(calculated, items), Decimal("0"))), excl):
        for item in items:
            item["net_amount"] = str(calculated(item))
        return

    gap = excl - abs(total)
    # One line has no amount, and exactly the missing amount is printed.
    empty = [item for item in items if _blank(item.get("net_amount"))]
    if len(empty) == 1 and gap in printed:
        empty[0]["net_amount"] = str(gap)
        return
    # One line where quantity x price is printed and closes the gap: its amount was misread.
    for item in items:
        if calculated(item) in printed and calculated(item) - net(item) == gap:
            item["net_amount"] = str(calculated(item))
            return
    # The unit price was read as the line total: a round quantity of it is printed and closes the gap.
    # The invoice total itself is no proof, because it fits whenever another line is missing.
    def fits(item) -> bool:
        old, new = net(item), net(item) + gap
        return gap > 0 and old > 0 and new != excl and new in printed and new / old == _round(new / old)

    candidates = [item for item in items if fits(item)]
    if len(candidates) == 1:
        item = candidates[0]
        old = net(item)
        item["net_amount"] = str(old + gap)
        item["unit_price"], item["quantity"] = str(old), f"{((old + gap) / old).normalize():f}"
        return
    # The lines are complete; the difference is a printed discount on the whole invoice.
    if gap < 0 and -gap in printed and -gap < abs(total) / 2:
        data["discount_amount"] = str(-gap)


def reconcile(data: dict, text: str) -> dict:
    """Correct the extracted data in place, where the invoice proves the correction."""
    printed = printed_amounts(text)
    _fix_total_read_as_excl(data, printed)
    _drop_summary_lines(data)
    _fix_document(data, text)
    _fix_parties(data, text)
    _fix_totals(data, printed)
    _fix_lines(data, printed)
    return data
