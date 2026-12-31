"""The user's own company, which is the buyer on purchase invoices.

Suppliers often leave out the buyer's VAT or KvK number, which Peppol needs. The
saved details are only used when the invoice text shows that it is addressed to
this company.
"""

from __future__ import annotations

import re

from app_config import load_config, save_config


FIELDS = ("name", "vat", "kvk", "endpoint", "address", "postcode", "city", "country")
ADDRESS = ("address", "postcode", "city", "country")
_LEGAL_FORM = re.compile(r"[\s,]+(b\.?\s?v\.?|n\.?\s?v\.?|v\.?\s?o\.?\s?f\.?|bvba|srl|gmbh|ltd\.?|limited)$", re.I)


def load_my_company() -> dict:
    """The saved details, or an empty dict when nothing has been entered."""
    saved = load_config().get("my_company")
    if not isinstance(saved, dict):
        return {}
    company = {key: str(saved.get(key) or "").strip() for key in FIELDS}
    return company if company["name"] else {}


def save_my_company(company: dict) -> None:
    save_config({"my_company": {key: str(company.get(key) or "").strip() for key in FIELDS}})


def compact(value) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def _name(value) -> str:
    return compact(_LEGAL_FORM.sub("", str(value or "").strip()))


def is_own_vat(value, company: dict) -> bool:
    """Compare VAT numbers, with or without the country prefix."""
    own, other = compact(company.get("vat")), compact(value)
    return bool(own and other) and (own == other or own[2:] == other)


def is_own_name(value, company: dict) -> bool:
    own = _name(company.get("name"))
    return bool(own) and _name(value) == own


def is_addressed_to(text: str, company: dict) -> bool:
    """True when the invoice shows the company's VAT number, KvK number or full name.

    An address alone is no proof: private orders are delivered there too.
    """
    if not company:
        return False
    printed = compact(text)
    vat, kvk, name = compact(company.get("vat")), re.sub(r"\D", "", company.get("kvk") or ""), _name(company.get("name"))
    return bool(
        (len(vat) >= 8 and vat[2:] in printed)
        or (len(kvk) >= 8 and re.search(rf"(?<!\d){kvk}(?!\d)", text))
        or (len(name) >= 5 and name in printed)
    )


def _clear_or_swap(data: dict, company: dict) -> None:
    """The AI took the user's company for the supplier. Swap, or clear what is certainly wrong."""
    buyer_is_other = data.get("buyer_name") and not is_own_name(data["buyer_name"], company)
    other_vat = data.get("buyer_vat") and not is_own_vat(data["buyer_vat"], company)
    if buyer_is_other and other_vat:
        for key in FIELDS:
            supplier, buyer = f"supplier_{key}", f"buyer_{key}"
            data[supplier], data[buyer] = data.get(buyer), data.get(supplier)
        return
    if is_own_name(data.get("supplier_name"), company):
        for key in ("name", *ADDRESS):
            data[f"supplier_{key}"] = None
    if is_own_vat(data.get("supplier_vat"), company):
        data["supplier_vat"] = None
    if compact(data.get("supplier_kvk")) and compact(data.get("supplier_kvk")) == compact(company.get("kvk")):
        data["supplier_kvk"] = None


def apply_my_company(data: dict, text: str, company: dict, supplier_vat: str = "") -> dict:
    """Fill in the buyer on an invoice addressed to the user's company.

    ``supplier_vat`` is the VAT number printed with the bank details. If that is the
    user's own, this is a sales invoice and nothing changes.
    """
    if not is_addressed_to(text, company) or is_own_vat(supplier_vat, company):
        return data
    if is_own_vat(data.get("supplier_vat"), company) or is_own_name(data.get("supplier_name"), company):
        _clear_or_swap(data, company)
    if supplier_vat and not data.get("supplier_vat"):
        data["supplier_vat"] = supplier_vat

    for key in ("name", "vat", "kvk", "endpoint"):
        if company.get(key):
            data[f"buyer_{key}"] = company[key]
    # The billing address on the invoice can differ, so only replace an incomplete one.
    if company.get("address") and not all(data.get(f"buyer_{key}") for key in ("address", "postcode", "city")):
        for key in ADDRESS:
            data[f"buyer_{key}"] = company.get(key) or None
    if not data.get("buyer_country") and company.get("country"):
        data["buyer_country"] = company["country"]
    return data


def prompt_hint(text: str, company: dict) -> str:
    """Tell the AI who the buyer is, if the invoice shows it."""
    if not is_addressed_to(text, company):
        return ""
    known = [company["name"]]
    if company.get("vat"):
        known.append(f"VAT number {company['vat']}")
    if company.get("kvk"):
        known.append(f"KvK number {company['kvk']}")
    return (
        f"The buyer on this invoice is {', '.join(known)}. "
        "The supplier is the other company; these details are never the supplier's.\n"
    )


def company_problems(company: dict) -> list[str]:
    """What is wrong or missing in the entered details, in the words of the Peppol checks."""
    from peppol_checks import validate_peppol

    if not str(company.get("name") or "").strip():
        return ["Enter the company name."]
    data = {f"buyer_{key}": company.get(key) for key in FIELDS}
    data["supplier_country"] = "NL"
    codes = {"bad-country", "bad-peppol-id", "missing-peppol-id", "bad-vat-number", "bad-kvk-number", "incomplete-address"}
    return [
        issue["message"].removeprefix("Buyer ").strip().capitalize() if issue["message"].startswith("Buyer address")
        else issue["message"].removeprefix("Buyer ")
        for issue in validate_peppol(data)
        if issue["code"] in codes and issue["message"].startswith("Buyer")
    ]
