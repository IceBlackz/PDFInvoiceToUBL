"""Build UBL 2.1 / Peppol-style XML from extracted invoice data."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from xml.etree import ElementTree as ET


INVOICE_NS = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
CAC_NS = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
CBC_NS = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"

ET.register_namespace("", INVOICE_NS)
ET.register_namespace("cac", CAC_NS)
ET.register_namespace("cbc", CBC_NS)

CAC = f"{{{CAC_NS}}}"
CBC = f"{{{CBC_NS}}}"

MONEY_ZERO = Decimal("0.00")
MONEY_QUANT = Decimal("0.01")

UNIT_CODE_MAP = {
    "": "C62",
    "ea": "C62",
    "each": "C62",
    "pce": "C62",
    "pc": "C62",
    "pcs": "C62",
    "piece": "C62",
    "st": "C62",
    "stuk": "C62",
    "kg": "KGM",
    "g": "GRM",
    "l": "LTR",
    "ltr": "LTR",
    "ml": "MLT",
    "uur": "HUR",
    "hour": "HUR",
}


def _cbc(tag: str, text, **attribs):
    el = ET.Element(CBC + tag, attribs)
    el.text = "" if text is None else str(text)
    return el


def _cac(tag: str):
    return ET.Element(CAC + tag)


def _val(d: dict, *keys: str, default: str = "") -> str:
    """Get the first non-empty string value from a dict."""
    for key in keys:
        value = d.get(key)
        if value is not None and str(value).strip() and str(value).strip() != "null":
            return str(value).strip()
    return default


def _decimal(raw, default: Decimal = MONEY_ZERO) -> Decimal:
    """Parse amounts written as 1.234,56, 1234.56, EUR 12.00, etc."""
    if raw is None:
        return default
    text = str(raw).strip()
    if not text or text == "null":
        return default

    negative = text.endswith("-") or text.startswith("-")
    text = text.strip("-")
    text = re.sub(r"[^\d,\.]", "", text)
    if not text:
        return default

    if re.search(r",\d{1,4}$", text):
        text = text.replace(".", "").replace(",", ".")
    elif text.count(".") > 1:
        parts = text.split(".")
        text = "".join(parts[:-1]) + "." + parts[-1]

    try:
        value = Decimal(text)
    except InvalidOperation:
        return default
    return -value if negative else value


def _money(raw, default: Decimal = MONEY_ZERO) -> str:
    return str(_decimal(raw, default).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP))


def _number(raw, default: Decimal = Decimal("0")) -> str:
    value = _decimal(raw, default)
    text = format(value.normalize(), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _pct(raw, default: str = "0") -> str:
    text = _val({"value": raw}, "value", default=default)
    text = re.sub(r"[^0-9,\.\-]", "", text).replace(",", ".")
    return text or default


def _normalise_date(raw: str) -> str:
    text = str(raw or "").strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", text):
        return text
    match = re.match(r"^(\d{1,2})[./\-](\d{1,2})[./\-](\d{4})$", text)
    if match:
        day, month, year = match.groups()
        return f"{year}-{month.zfill(2)}-{day.zfill(2)}"
    match = re.match(r"^(\d{1,2})[./\-](\d{1,2})[./\-](\d{2})$", text)
    if match:
        day, month, year = match.groups()
        return f"20{year}-{month.zfill(2)}-{day.zfill(2)}"
    return text


def _country(data: dict, prefix: str, default: str = "NL") -> str:
    return _val(data, f"{prefix}_country", default=default).upper()[:2]


def _unit_code(unit: str) -> str:
    return UNIT_CODE_MAP.get(str(unit or "").strip().lower(), "C62")


def _tax_category_id(rate: str, data: dict) -> str:
    try:
        rate_value = Decimal(_pct(rate, "0"))
    except InvalidOperation:
        rate_value = Decimal("0")
    if rate_value != 0:
        return "S"

    supplier_country = _country(data, "supplier")
    buyer_country = _country(data, "buyer")
    if _val(data, "buyer_vat") and supplier_country != buyer_country:
        return "AE"
    return "Z"


def _append_tax_category(parent, rate: str, data: dict):
    category_id = _tax_category_id(rate, data)
    parent.append(_cbc("ID", category_id))
    parent.append(_cbc("Percent", _pct(rate, "0")))
    if category_id == "AE":
        parent.append(_cbc("TaxExemptionReason", "Reverse charge"))
    elif category_id == "Z":
        parent.append(_cbc("TaxExemptionReason", "Zero rated"))
    scheme = _cac("TaxScheme")
    scheme.append(_cbc("ID", "VAT"))
    parent.append(scheme)


def _append_postal_address(party, data: dict, prefix: str):
    fields = (
        f"{prefix}_address",
        f"{prefix}_postcode",
        f"{prefix}_city",
        f"{prefix}_country",
    )
    if not any(_val(data, field) for field in fields):
        return

    address = _cac("PostalAddress")
    if _val(data, f"{prefix}_address"):
        address.append(_cbc("StreetName", _val(data, f"{prefix}_address")))
    if _val(data, f"{prefix}_postcode"):
        address.append(_cbc("PostalZone", _val(data, f"{prefix}_postcode")))
    if _val(data, f"{prefix}_city"):
        address.append(_cbc("CityName", _val(data, f"{prefix}_city")))
    country = _cac("Country")
    country.append(_cbc("IdentificationCode", _country(data, prefix)))
    address.append(country)
    party.append(address)


def _append_party(root, data: dict, prefix: str):
    party = _cac("Party")

    endpoint = _val(data, f"{prefix}_endpoint_id")
    endpoint_scheme = _val(data, f"{prefix}_endpoint_scheme", default="0106")
    if endpoint:
        party.append(_cbc("EndpointID", endpoint, schemeID=endpoint_scheme))

    name = _val(data, f"{prefix}_name", default="Unknown")
    party_name = _cac("PartyName")
    party_name.append(_cbc("Name", name))
    party.append(party_name)

    _append_postal_address(party, data, prefix)

    vat = _val(data, f"{prefix}_vat")
    if vat:
        tax_scheme = _cac("PartyTaxScheme")
        tax_scheme.append(_cbc("CompanyID", vat))
        scheme = _cac("TaxScheme")
        scheme.append(_cbc("ID", "VAT"))
        tax_scheme.append(scheme)
        party.append(tax_scheme)

    legal = _cac("PartyLegalEntity")
    legal.append(_cbc("RegistrationName", name))
    kvk = _val(data, f"{prefix}_kvk")
    if kvk:
        legal.append(_cbc("CompanyID", kvk))
    party.append(legal)

    root.append(party)


def _line_amounts(items: list[dict]) -> list[Decimal]:
    return [_decimal(item.get("net_amount")) for item in items]


def _first_tax_rate(tax_lines: list[dict], default: str = "21") -> str:
    for line in tax_lines:
        rate = _pct(line.get("rate"), "")
        if rate:
            return rate
    return default


def _normalise_tax_lines(data: dict) -> list[dict]:
    tax_lines = data.get("tax_lines") or []
    if tax_lines:
        return tax_lines

    total_excl = _val(data, "total_excl_vat", default="0.00")
    total_vat = _val(data, "total_vat", "vat_amount", default="0.00")
    rate = _val(data, "vat_rate", default="")
    if not rate:
        rate = "0" if _decimal(total_vat) == 0 else "21"
    return [{"rate": rate, "base": total_excl, "amount": total_vat}]


def _append_document_allowance(root, amount: Decimal, tax_rate: str, data: dict, cur: str):
    allowance = _cac("AllowanceCharge")
    allowance.append(_cbc("ChargeIndicator", "false"))
    allowance.append(_cbc("AllowanceChargeReasonCode", "95"))
    allowance.append(_cbc("AllowanceChargeReason", "Discount"))
    allowance.append(_cbc("Amount", _money(amount), currencyID=cur))
    category = _cac("TaxCategory")
    _append_tax_category(category, tax_rate, data)
    allowance.append(category)
    root.append(allowance)


def _append_line_allowance(line, discount_amount: Decimal, gross_amount: Decimal,
                           discount_pct: str, cur: str):
    if discount_amount <= 0:
        return
    allowance = _cac("AllowanceCharge")
    allowance.append(_cbc("ChargeIndicator", "false"))
    allowance.append(_cbc("AllowanceChargeReason", "Line discount"))
    if discount_pct:
        allowance.append(_cbc("MultiplierFactorNumeric", _pct(discount_pct, "0")))
    allowance.append(_cbc("Amount", _money(discount_amount), currencyID=cur))
    if gross_amount > 0:
        allowance.append(_cbc("BaseAmount", _money(gross_amount), currencyID=cur))
    line.append(allowance)


def build_ubl(data: dict) -> ET.Element:
    cur = _val(data, "currency", default="EUR").upper()
    items = data.get("line_items") or []
    if not items:
        items = [{
            "id": "1",
            "description": "See original invoice",
            "quantity": "1",
            "unit": "EA",
            "unit_price": _val(data, "total_excl_vat", default="0.00"),
            "net_amount": _val(data, "total_excl_vat", default="0.00"),
        }]

    tax_lines = _normalise_tax_lines(data)
    tax_rate = _first_tax_rate(tax_lines)

    line_sum = sum(_line_amounts(items), MONEY_ZERO)
    subtotal = _decimal(_val(data, "subtotal", default="0.00"))
    total_excl = _decimal(_val(data, "total_excl_vat", default=_money(line_sum)))
    total_incl = _decimal(_val(data, "total_incl_vat", default="0.00"))
    payable = _decimal(_val(data, "payable_amount", "total_incl_vat", default=_money(total_incl)))
    discount = _decimal(_val(data, "discount_amount", default="0.00"))

    # Only encode document allowance when the discount really sits above the lines.
    # Many learned examples already have discounts applied inside line net amounts.
    has_document_allowance = (
        discount > 0
        and subtotal > 0
        and abs((subtotal - discount) - total_excl) <= Decimal("0.02")
        and abs(line_sum - subtotal) <= Decimal("0.02")
    )
    legal_line_extension = subtotal if has_document_allowance else (line_sum or total_excl)

    root = ET.Element(f"{{{INVOICE_NS}}}Invoice")

    root.append(_cbc("UBLVersionID", "2.1"))
    root.append(_cbc(
        "CustomizationID",
        "urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0",
    ))
    root.append(_cbc("ProfileID", "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0"))
    root.append(_cbc("ID", _val(data, "invoice_id", default="UNKNOWN")))
    root.append(_cbc("IssueDate", _normalise_date(_val(data, "issue_date"))))
    if _val(data, "due_date"):
        root.append(_cbc("DueDate", _normalise_date(_val(data, "due_date"))))
    root.append(_cbc("InvoiceTypeCode", _val(data, "invoice_type_code", default="380")))
    root.append(_cbc("DocumentCurrencyCode", cur))

    buyer_ref = _val(data, "buyer_ref")
    order_ref = _val(data, "order_ref")
    if buyer_ref or not order_ref:
        root.append(_cbc("BuyerReference", buyer_ref or "NA"))
    if order_ref:
        order = _cac("OrderReference")
        order.append(_cbc("ID", order_ref))
        root.append(order)
    if _val(data, "delivery_ref"):
        ref = _cac("DespatchDocumentReference")
        ref.append(_cbc("ID", _val(data, "delivery_ref")))
        root.append(ref)
    if _val(data, "contract_ref"):
        ref = _cac("ContractDocumentReference")
        ref.append(_cbc("ID", _val(data, "contract_ref")))
        root.append(ref)

    supplier = _cac("AccountingSupplierParty")
    _append_party(supplier, data, "supplier")
    root.append(supplier)

    buyer = _cac("AccountingCustomerParty")
    _append_party(buyer, data, "buyer")
    root.append(buyer)

    payment = _cac("PaymentMeans")
    payment.append(_cbc("PaymentMeansCode", _val(data, "payment_means", default="30")))
    if _val(data, "supplier_iban"):
        account = _cac("PayeeFinancialAccount")
        account.append(_cbc("ID", _val(data, "supplier_iban")))
        if _val(data, "supplier_bic"):
            branch = _cac("FinancialInstitutionBranch")
            branch.append(_cbc("ID", _val(data, "supplier_bic")))
            account.append(branch)
        payment.append(account)
    root.append(payment)

    if _val(data, "payment_terms"):
        terms = _cac("PaymentTerms")
        terms.append(_cbc("Note", _val(data, "payment_terms")))
        root.append(terms)

    if has_document_allowance:
        _append_document_allowance(root, discount, tax_rate, data, cur)

    tax_total = _cac("TaxTotal")
    total_vat = _decimal(_val(data, "total_vat", default=""))
    if total_vat == 0:
        total_vat = sum((_decimal(line.get("amount")) for line in tax_lines), MONEY_ZERO)
    tax_total.append(_cbc("TaxAmount", _money(total_vat), currencyID=cur))
    for tax_line in tax_lines:
        rate = _pct(tax_line.get("rate"), "0")
        subtotal_el = _cac("TaxSubtotal")
        subtotal_el.append(_cbc("TaxableAmount", _money(tax_line.get("base")), currencyID=cur))
        subtotal_el.append(_cbc("TaxAmount", _money(tax_line.get("amount")), currencyID=cur))
        category = _cac("TaxCategory")
        _append_tax_category(category, rate, data)
        subtotal_el.append(category)
        tax_total.append(subtotal_el)
    root.append(tax_total)

    monetary = _cac("LegalMonetaryTotal")
    monetary.append(_cbc("LineExtensionAmount", _money(legal_line_extension), currencyID=cur))
    monetary.append(_cbc("TaxExclusiveAmount", _money(total_excl), currencyID=cur))
    monetary.append(_cbc("TaxInclusiveAmount", _money(total_incl), currencyID=cur))
    if has_document_allowance:
        monetary.append(_cbc("AllowanceTotalAmount", _money(discount), currencyID=cur))
    monetary.append(_cbc("PayableAmount", _money(payable), currencyID=cur))
    root.append(monetary)

    for idx, item in enumerate(items, 1):
        quantity = _decimal(_val(item, "quantity", default="1"), Decimal("1"))
        if quantity <= 0:
            quantity = Decimal("1")
        unit_code = _unit_code(item.get("unit", ""))
        net_amount = _decimal(_val(item, "net_amount", default="0.00"))
        gross_unit_price = _decimal(_val(item, "unit_price", default="0.00"))
        gross_amount = gross_unit_price * quantity
        discount_amount = gross_amount - net_amount if gross_amount > net_amount else MONEY_ZERO
        net_unit_price = (net_amount / quantity) if quantity else gross_unit_price

        line = _cac("InvoiceLine")
        line.append(_cbc("ID", str(idx)))
        if item.get("id"):
            line.append(_cbc("Note", f"ArticleNr: {item['id']}"))
        line.append(_cbc("InvoicedQuantity", _number(quantity, Decimal("1")), unitCode=unit_code))
        line.append(_cbc("LineExtensionAmount", _money(net_amount), currencyID=cur))
        _append_line_allowance(
            line,
            discount_amount,
            gross_amount,
            _val(item, "discount_pct"),
            cur,
        )

        product = _cac("Item")
        description = _val(item, "description", default="See original invoice")
        product.append(_cbc("Description", description))
        product.append(_cbc("Name", description[:50]))
        if item.get("id"):
            seller_id = _cac("SellersItemIdentification")
            seller_id.append(_cbc("ID", str(item["id"])))
            product.append(seller_id)
        category = _cac("ClassifiedTaxCategory")
        _append_tax_category(category, _val(item, "vat_rate", default=tax_rate), data)
        product.append(category)
        line.append(product)

        price = _cac("Price")
        price.append(_cbc("PriceAmount", _money(net_unit_price), currencyID=cur))
        price.append(_cbc("BaseQuantity", "1", unitCode=unit_code))
        line.append(price)
        root.append(line)

    return root


def ubl_to_string(root: ET.Element) -> str:
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True).decode("utf-8")


def write_ubl(data: dict, output_path: str):
    root = build_ubl(data)
    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    tree.write(output_path, xml_declaration=True, encoding="UTF-8")
    print(f"  UBL written to: {output_path}")
