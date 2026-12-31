"""Parse amounts as printed on invoices: 1.234,56  1,234.56  EUR 12.00  12,50-"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re


def normalise_amount(raw) -> str:
    """Return a plain decimal string such as -1234.56, or an empty string."""

    text = re.sub(r"[^\d,.\-\u2212]", "", str(raw if raw is not None else "")).replace("\u2212", "-")
    # "€ 100,-" is a Dutch way to write a whole amount, not a negative one.
    text = re.sub(r"[,.]-+$", "", text)
    negative = text.startswith("-") or text.endswith("-")
    text = text.replace("-", "")
    if not re.search(r"\d", text):
        return ""
    if "," in text and "." in text:
        decimal = max(text.rfind(","), text.rfind("."))
        text = re.sub(r"[,.]", "", text[:decimal]) + "." + text[decimal + 1:]
    elif text.count(",") == 1:
        text = text.replace(",", ".")
    elif text.count(".") > 1:
        whole, _, fraction = text.rpartition(".")
        text = whole.replace(".", "") + (fraction if len(fraction) == 3 else "." + fraction)
    text = text.replace(",", "").rstrip(".")
    return "-" + text if negative else text


def parse_decimal(raw, default: Decimal = Decimal("0")) -> Decimal:
    text = normalise_amount(raw)
    try:
        return Decimal(text) if text else default
    except InvalidOperation:
        return default
