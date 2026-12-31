"""Build Peppol BIS Billing 3.0 invoices and credit notes from reviewed invoice data.

The output is checked against the official rules with tools/peppol_validate.py.
Amounts printed on the invoice are written as they are. When they contradict each
other the file is not valid Peppol; peppol_checks.py reports that beforehand.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
import re
from xml.etree import ElementTree as ET

from amounts import parse_decimal


INVOICE_NS = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
CREDIT_NOTE_NS = "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"
CAC_NS = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
CBC_NS = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"

ET.register_namespace("cac", CAC_NS)
ET.register_namespace("cbc", CBC_NS)

CAC = f"{{{CAC_NS}}}"
CBC = f"{{{CBC_NS}}}"

ZERO = Decimal("0")
CENT = Decimal("0.01")
TOLERANCE = Decimal("0.02")

CREDIT_NOTE = "381"

UNIT_CODE_MAP = {
    "ea": "C62", "each": "C62", "pce": "C62", "pc": "C62", "pcs": "C62", "piece": "C62", "st": "C62", "stk": "C62",
    "stuk": "C62", "stuks": "C62",
    "kg": "KGM", "g": "GRM", "gr": "GRM", "l": "LTR", "ltr": "LTR", "liter": "LTR", "ml": "MLT",
    "m": "MTR", "meter": "MTR", "cm": "CMT", "mm": "MMT", "km": "KMT",
    "m2": "MTK", "m²": "MTK", "m3": "MTQ", "m³": "MTQ",
    "uur": "HUR", "uren": "HUR", "u": "HUR", "hour": "HUR", "hours": "HUR", "min": "MIN",
    "dag": "DAY", "dagen": "DAY", "day": "DAY", "days": "DAY", "week": "WEE", "weken": "WEE",
    "maand": "MON", "maanden": "MON", "month": "MON", "jaar": "ANN", "year": "ANN",
    "kwh": "KWH", "set": "SET", "paar": "PR",
}
UNIT_CODES = set(UNIT_CODE_MAP.values())

COUNTRY_NAMES = {
    "nederland": "NL", "netherlands": "NL", "the netherlands": "NL", "holland": "NL", "nld": "NL",
    "belgië": "BE", "belgie": "BE", "belgium": "BE", "belgique": "BE", "bel": "BE",
    "duitsland": "DE", "germany": "DE", "deutschland": "DE", "deu": "DE",
    "frankrijk": "FR", "france": "FR", "luxemburg": "LU", "luxembourg": "LU",
    "verenigd koninkrijk": "GB", "united kingdom": "GB", "uk": "GB", "el": "GR",
    "oostenrijk": "AT", "austria": "AT", "spanje": "ES", "spain": "ES", "italië": "IT", "italy": "IT",
    "polen": "PL", "poland": "PL", "ierland": "IE", "ireland": "IE", "zwitserland": "CH", "switzerland": "CH",
}
EU_COUNTRIES = set("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE".split())

# Peppol electronic address schemes for a VAT number, per country.
VAT_ENDPOINT_SCHEMES = {
    "HU": "9910", "AD": "9922", "AL": "9923", "BA": "9924", "BE": "9925", "BG": "9926", "CH": "9927", "CY": "9928",
    "CZ": "9929", "DE": "9930", "EE": "9931", "GB": "9932", "GR": "9933", "HR": "9934", "IE": "9935", "LI": "9936",
    "LT": "9937", "LU": "9938", "LV": "9939", "MC": "9940", "ME": "9941", "MK": "9942", "MT": "9943", "NL": "9944",
    "PL": "9945", "PT": "9946", "RO": "9947", "RS": "9948", "SI": "9949", "SK": "9950", "SM": "9951", "TR": "9952",
    "VA": "9953", "FR": "9957", "AT": "9914", "ES": "9920",
}

# Reasons for 0% VAT: exemption code and text, where the rules require one.
ZERO_VAT_REASONS = {
    "Z": ("", ""),
    "E": ("", "Exempt from VAT"),
    "AE": ("VATEX-EU-AE", "Reverse charge"),
    "K": ("VATEX-EU-IC", "Intra-community supply"),
    "G": ("VATEX-EU-G", "Export outside the EU"),
}


# ── Values ────────────────────────────────────────────────────────────────────

def text_value(data: dict, *keys: str, default: str = "") -> str:
    """Get the first non-empty string value from a dict."""
    for key in keys:
        value = data.get(key)
        if value is not None and str(value).strip() and str(value).strip() != "null":
            return str(value).strip()
    return default


def _round(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _plain(value: Decimal) -> str:
    """Write a decimal without exponent or trailing zeros."""
    text = format(value, "f")
    return (text.rstrip("0").rstrip(".") if "." in text else text) or "0"


def _rate(raw) -> str:
    return _plain(abs(parse_decimal(raw)))


def _normalise_date(raw: str) -> str:
    text = str(raw or "").strip()
    match = re.match(r"^(\d{1,2})[./\-](\d{1,2})[./\-](\d{4}|\d{2})$", text)
    if match:
        day, month, year = match.groups()
        return f"{year.zfill(4) if len(year) == 4 else '20' + year}-{month.zfill(2)}-{day.zfill(2)}"
    return text


def country_code(data: dict, prefix: str) -> str:
    """Two-letter country, from the country field or else the VAT number."""
    raw = text_value(data, f"{prefix}_country")
    if raw:
        return COUNTRY_NAMES.get(raw.lower(), raw.upper())
    vat = re.match(r"[A-Za-z]{2}", text_value(data, f"{prefix}_vat"))
    return COUNTRY_NAMES.get(vat.group().lower(), vat.group().upper()) if vat else "NL"


def vat_number(data: dict, prefix: str) -> str:
    vat = re.sub(r"[^A-Z0-9]", "", text_value(data, f"{prefix}_vat").upper())
    if vat and not re.match(r"[A-Z]{2}", vat):
        country = country_code(data, prefix)
        vat = ("EL" if country == "GR" else country) + vat
    return vat


def registration_number(data: dict, prefix: str) -> tuple[str, str]:
    """Chamber of commerce number and its scheme. Empty when it has the wrong format."""
    raw = text_value(data, f"{prefix}_kvk")
    digits = re.sub(r"\D", "", raw)
    country = country_code(data, prefix)
    if country == "NL":
        # Dutch rules only accept a KvK number or a government OIN here.
        return (digits, {8: "0106", 20: "0190"}[len(digits)]) if len(digits) in (8, 20) else ("", "")
    if country == "BE":
        digits = digits.zfill(10) if len(digits) == 9 else digits
        return (digits, "0208") if len(digits) == 10 else ("", "")
    return raw, ""


def endpoint(data: dict, prefix: str) -> tuple[str, str]:
    """Peppol address (value, scheme): as entered, or derived from KvK or VAT number."""
    entered = re.match(r"^(?:iso6523-actorid-upis::)?(\d{4})\s*:\s*(\S+)$", text_value(data, f"{prefix}_endpoint"))
    if entered:
        return entered.group(2), entered.group(1)
    number, scheme = registration_number(data, prefix)
    if scheme:
        return number, scheme
    vat = vat_number(data, prefix)
    scheme = VAT_ENDPOINT_SCHEMES.get({"EL": "GR"}.get(vat[:2], vat[:2]), "")
    return (vat, scheme) if scheme else ("", "")


def unit_code(unit) -> str:
    text = str(unit or "").strip()
    return text.upper() if text.upper() in UNIT_CODES else UNIT_CODE_MAP.get(text.lower().rstrip("."), "C62")


def is_credit_note(data: dict) -> bool:
    return text_value(data, "invoice_type_code") == CREDIT_NOTE


def payment_means_code(data: dict) -> str:
    # 42 (payment to bank account) means the same as 30, but Dutch rules reject it.
    code = text_value(data, "payment_means", default="30")
    return "30" if code == "42" else code


def zero_vat_category(data: dict) -> str:
    chosen = text_value(data, "zero_vat_reason").upper()
    if chosen in ZERO_VAT_REASONS:
        return chosen
    buyer = country_code(data, "buyer")
    if buyer != country_code(data, "supplier"):
        if buyer not in EU_COUNTRIES:
            return "G"
        if vat_number(data, "buyer"):
            return "AE"
    return "Z"


# ── Amounts ───────────────────────────────────────────────────────────────────

@dataclass
class Line:
    source: dict
    quantity: Decimal
    price: Decimal
    net: Decimal
    rate: str
    discount: Decimal = ZERO


@dataclass
class Totals:
    """Everything the totals section needs, in one consistent sign."""

    lines: list[Line]
    line_sum: Decimal
    excl: Decimal
    vat: Decimal
    incl: Decimal
    payable: Decimal
    prepaid: Decimal = ZERO
    rounding: Decimal = ZERO
    tax: dict[str, tuple[Decimal, Decimal]] = field(default_factory=dict)  # rate → base, VAT
    adjustments: list[tuple[Decimal, str]] = field(default_factory=list)  # amount off, rate
    adjustment_reason: str = "Discount"


def _build_line(item: dict, sign: int, default_rate: str) -> Line:
    quantity = abs(parse_decimal(item.get("quantity"))) or Decimal("1")
    price = abs(parse_decimal(item.get("unit_price")))
    net = _round(parse_decimal(item.get("net_amount"))) * sign
    rate = _rate(item.get("vat_rate")) if text_value(item, "vat_rate") else default_rate
    gross = _round(quantity * price)
    if net < 0:
        # A price may not be negative, so a returned or credited line gets a negative quantity.
        return Line(item, -quantity, abs(net) / quantity, net, rate)
    if price and abs(gross - net) <= TOLERANCE:
        return Line(item, quantity, price, net, rate)
    if price and gross > net:
        return Line(item, quantity, price, net, rate, discount=gross - net)
    return Line(item, quantity, net / quantity, net, rate)


def calculate(data: dict) -> Totals:
    """Work out lines, VAT breakdown and totals from the reviewed amounts."""
    items = data.get("line_items") or []
    tax_lines = data.get("tax_lines") or []

    # Credit notes are often printed with negative amounts; UBL wants them positive.
    main = parse_decimal(text_value(data, "total_incl_vat", "total_excl_vat"))
    sign = -1 if is_credit_note(data) and main < 0 else 1

    def amount(*keys) -> Decimal | None:
        value = text_value(data, *keys)
        return _round(parse_decimal(value)) * sign if value else None

    stated_vat = amount("total_vat", "vat_amount")
    if not tax_lines:
        tax_lines = [{"rate": text_value(data, "vat_rate", default="21" if stated_vat else "0")}]
    default_rate = next((_rate(line.get("rate")) for line in tax_lines if text_value(line, "rate")), "21")

    if not items:
        net = text_value(data, "total_excl_vat", default="0")
        items = [{"description": "See original invoice", "quantity": "1", "net_amount": net}]
    lines = [_build_line(item, sign, default_rate) for item in items]
    stated_rates = {_rate(row.get("rate")) for row in tax_lines if text_value(row, "rate")}
    for line in lines:
        if not line.net and line.rate == "0" and "0" not in stated_rates:
            line.rate = default_rate  # A free line does not make this an invoice with 0% VAT.
    line_sum = sum((line.net for line in lines), ZERO)
    excl = amount("total_excl_vat")
    excl = line_sum if excl is None else excl

    net_by_rate: dict[str, Decimal] = {}
    for line in lines:
        net_by_rate[line.rate] = net_by_rate.get(line.rate, ZERO) + line.net

    # VAT breakdown: stated rows, merged per rate. Invoices often leave out the 0% row.
    bases: dict[str, Decimal] = {}
    vats: dict[str, Decimal] = {}
    for row in tax_lines:
        rate = _rate(row.get("rate")) if text_value(row, "rate") else default_rate
        if text_value(row, "base"):
            base = _round(parse_decimal(row.get("base"))) * sign
        else:
            base = excl if len(tax_lines) == 1 else net_by_rate.get(rate, ZERO)
        if text_value(row, "amount"):
            vat = _round(parse_decimal(row.get("amount"))) * sign
        else:
            vat = _round(base * Decimal(rate) / 100)
        bases[rate] = bases.get(rate, ZERO) + base
        vats[rate] = vats.get(rate, ZERO) + vat
    if net_by_rate.get("0") and not bases.get("0"):
        bases["0"], vats["0"] = net_by_rate["0"], ZERO
    for rate, net in net_by_rate.items():
        if not net and rate not in bases:
            bases[rate], vats[rate] = ZERO, ZERO  # Free lines at a rate without a VAT row.

    vat_total = sum(vats.values(), ZERO) if stated_vat is None else stated_vat
    difference = vat_total - sum(vats.values(), ZERO)
    if difference and abs(difference) <= TOLERANCE:
        largest = max(vats, key=lambda rate: abs(vats[rate]))
        vats[largest] += difference  # VAT rounded per line instead of per rate.

    incl = amount("total_incl_vat")
    incl = excl + vat_total if incl is None else incl
    payable = amount("payable_amount")
    payable = incl if payable is None else payable
    if is_credit_note(data):
        payable = abs(payable)  # Some print only this amount as negative.
    payment_discount = abs(amount("payment_discount") or ZERO)
    if payment_discount and abs(incl - payment_discount - payable) <= TOLERANCE:
        payable = incl  # A discount for early payment goes in the payment terms.

    totals = Totals(lines, line_sum, excl, vat_total, incl, payable)
    totals.tax = {rate: (bases[rate], vats[rate]) for rate in bases}

    open_amount = incl - payable
    if abs(open_amount) < 1:
        totals.rounding = -open_amount
    elif open_amount > 0:
        totals.prepaid = open_amount

    # A discount on the whole invoice, or a cent of rounding, sits between lines and total.
    gap = line_sum - excl
    discount = abs(amount("discount_amount") or ZERO)
    if gap and (abs(gap) <= TOLERANCE or (discount and abs(gap - discount) <= TOLERANCE)):
        if abs(gap) <= TOLERANCE:
            totals.adjustment_reason = "Rounding"
        shares = {rate: net_by_rate.get(rate, ZERO) - base for rate, (base, _vat) in totals.tax.items()}
        shares = {rate: share for rate, share in shares.items() if share}
        if sum(shares.values(), ZERO) != gap or any((share > 0) != (gap > 0) for share in shares.values()):
            shares = {max(net_by_rate, key=lambda rate: net_by_rate[rate]): gap}
        totals.adjustments = [(share, rate) for rate, share in shares.items()]
    return totals


# ── XML ───────────────────────────────────────────────────────────────────────

def _cbc(parent, tag: str, text, **attributes):
    element = ET.SubElement(parent, CBC + tag, attributes)
    element.text = str(text)
    return element


def _cac(parent, tag: str):
    return ET.SubElement(parent, CAC + tag)


def _money(parent, tag: str, value: Decimal, currency: str):
    _cbc(parent, tag, f"{_round(value):f}", currencyID=currency)


def _reference(root, tag: str, value: str):
    if value:
        _cbc(_cac(root, tag), "ID", value)


def _tax_category(parent, tag: str, rate: str, data: dict, with_reason: bool = False):
    category = _cac(parent, tag)
    code = "S" if Decimal(rate) else zero_vat_category(data)
    _cbc(category, "ID", code)
    _cbc(category, "Percent", rate)
    if with_reason and code != "S":
        reason_code, reason = ZERO_VAT_REASONS[code]
        if reason_code:
            _cbc(category, "TaxExemptionReasonCode", reason_code)
        if reason:
            _cbc(category, "TaxExemptionReason", reason)
    _cbc(_cac(category, "TaxScheme"), "ID", "VAT")


def _party(root, tag: str, data: dict, prefix: str):
    party = _cac(_cac(root, tag), "Party")
    address, scheme = endpoint(data, prefix)
    if address:
        _cbc(party, "EndpointID", address, schemeID=scheme)

    name = text_value(data, f"{prefix}_name", default="Unknown")
    _cbc(_cac(party, "PartyName"), "Name", name)

    postal = _cac(party, "PostalAddress")
    for element, key in (("StreetName", "address"), ("CityName", "city"), ("PostalZone", "postcode")):
        value = text_value(data, f"{prefix}_{key}")
        if value:
            _cbc(postal, element, value)
    _cbc(_cac(postal, "Country"), "IdentificationCode", country_code(data, prefix))

    vat = vat_number(data, prefix)
    if vat:
        scheme_element = _cac(party, "PartyTaxScheme")
        _cbc(scheme_element, "CompanyID", vat)
        _cbc(_cac(scheme_element, "TaxScheme"), "ID", "VAT")

    legal = _cac(party, "PartyLegalEntity")
    _cbc(legal, "RegistrationName", name)
    number, scheme = registration_number(data, prefix)
    if number:
        _cbc(legal, "CompanyID", number, **({"schemeID": scheme} if scheme else {}))


def _delivery(root, data: dict):
    date = _normalise_date(text_value(data, "delivery_date"))
    intra_community = zero_vat_category(data) == "K"
    if not date and not intra_community:
        return
    delivery = _cac(root, "Delivery")
    if date:
        _cbc(delivery, "ActualDeliveryDate", date)
    if intra_community:
        address = _cac(_cac(delivery, "DeliveryLocation"), "Address")
        _cbc(_cac(address, "Country"), "IdentificationCode", country_code(data, "buyer"))


def _payment(root, data: dict):
    code = payment_means_code(data)
    payment = _cac(root, "PaymentMeans")
    _cbc(payment, "PaymentMeansCode", code)
    iban = re.sub(r"\s", "", text_value(data, "supplier_iban")).upper()
    if code in {"49", "59"}:
        if text_value(data, "mandate_ref"):
            _cbc(_cac(payment, "PaymentMandate"), "ID", text_value(data, "mandate_ref"))
    elif iban:
        account = _cac(payment, "PayeeFinancialAccount")
        _cbc(account, "ID", iban)
        bic = re.sub(r"\s", "", text_value(data, "supplier_bic")).upper()
        if bic:
            _cbc(_cac(account, "FinancialInstitutionBranch"), "ID", bic)


def _payment_terms(root, data: dict):
    terms = [text_value(data, "payment_terms")]
    discount = _round(abs(parse_decimal(data.get("payment_discount"))))
    if discount:
        terms.append(f"Payment discount: {discount}")
    note = "; ".join(term for term in terms if term)
    if note:
        _cbc(_cac(root, "PaymentTerms"), "Note", note)


def _line(root, index: int, line: Line, data: dict, currency: str, credit_note: bool):
    kind = "CreditNote" if credit_note else "Invoice"
    unit = unit_code(line.source.get("unit"))
    article = text_value(line.source, "id")

    element = _cac(root, f"{kind}Line")
    _cbc(element, "ID", index)
    _cbc(element, "CreditedQuantity" if credit_note else "InvoicedQuantity", _plain(line.quantity), unitCode=unit)
    _money(element, "LineExtensionAmount", line.net, currency)

    if line.discount:
        gross = _round(line.quantity * line.price)
        percentage = abs(parse_decimal(line.source.get("discount_pct")))
        allowance = _cac(element, "AllowanceCharge")
        _cbc(allowance, "ChargeIndicator", "false")
        _cbc(allowance, "AllowanceChargeReason", "Line discount")
        # Percentage and base must reproduce the amount, so leave them out if they do not.
        exact = percentage and abs(gross * percentage / 100 - line.discount) <= TOLERANCE
        if exact:
            _cbc(allowance, "MultiplierFactorNumeric", _plain(percentage))
        _money(allowance, "Amount", line.discount, currency)
        if exact:
            _money(allowance, "BaseAmount", gross, currency)

    item = _cac(element, "Item")
    description = text_value(line.source, "description", default="See original invoice")
    _cbc(item, "Description", description)
    _cbc(item, "Name", description[:50].strip())
    _reference(item, "SellersItemIdentification", article)
    _tax_category(item, "ClassifiedTaxCategory", line.rate, data)

    # Unit prices keep their decimals: a rounded price would not add up to the line amount.
    price = line.price.quantize(Decimal("1e-8"), rounding=ROUND_HALF_UP)
    _cbc(_cac(element, "Price"), "PriceAmount", _plain(price), currencyID=currency)


def build_ubl(data: dict) -> ET.Element:
    currency = text_value(data, "currency", default="EUR").upper()
    credit_note = is_credit_note(data)
    totals = calculate(data)

    namespace, name = (CREDIT_NOTE_NS, "CreditNote") if credit_note else (INVOICE_NS, "Invoice")
    root = ET.Element(f"{{{namespace}}}{name}")

    _cbc(root, "CustomizationID", "urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0")
    _cbc(root, "ProfileID", "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0")
    _cbc(root, "ID", text_value(data, "invoice_id", default="UNKNOWN"))
    _cbc(root, "IssueDate", _normalise_date(text_value(data, "issue_date")))
    if text_value(data, "due_date") and not credit_note:
        _cbc(root, "DueDate", _normalise_date(text_value(data, "due_date")))
    _cbc(root, f"{name}TypeCode", text_value(data, "invoice_type_code", default="380"))
    _cbc(root, "DocumentCurrencyCode", currency)

    buyer_ref = text_value(data, "buyer_ref")
    order_ref = text_value(data, "order_ref")
    if buyer_ref or not order_ref:
        _cbc(root, "BuyerReference", buyer_ref or "NA")
    _reference(root, "OrderReference", order_ref)
    if text_value(data, "preceding_invoice_ref"):
        _reference(_cac(root, "BillingReference"), "InvoiceDocumentReference", text_value(data, "preceding_invoice_ref"))
    _reference(root, "DespatchDocumentReference", text_value(data, "delivery_ref"))
    _reference(root, "ContractDocumentReference", text_value(data, "contract_ref"))

    _party(root, "AccountingSupplierParty", data, "supplier")
    _party(root, "AccountingCustomerParty", data, "buyer")
    _delivery(root, data)
    if not credit_note and (totals.payable > 0 or text_value(data, "supplier_iban")):
        _payment(root, data)
    _payment_terms(root, data)

    for amount, rate in totals.adjustments:
        adjustment = _cac(root, "AllowanceCharge")
        _cbc(adjustment, "ChargeIndicator", "false" if amount > 0 else "true")
        _cbc(adjustment, "AllowanceChargeReason", totals.adjustment_reason)
        _money(adjustment, "Amount", abs(amount), currency)
        _tax_category(adjustment, "TaxCategory", rate, data)

    tax_total = _cac(root, "TaxTotal")
    _money(tax_total, "TaxAmount", totals.vat, currency)
    for rate, (base, vat) in totals.tax.items():
        subtotal = _cac(tax_total, "TaxSubtotal")
        _money(subtotal, "TaxableAmount", base, currency)
        _money(subtotal, "TaxAmount", vat, currency)
        _tax_category(subtotal, "TaxCategory", rate, data, with_reason=True)

    monetary = _cac(root, "LegalMonetaryTotal")
    _money(monetary, "LineExtensionAmount", totals.line_sum, currency)
    _money(monetary, "TaxExclusiveAmount", totals.excl, currency)
    _money(monetary, "TaxInclusiveAmount", totals.incl, currency)
    allowances = sum((amount for amount, _rate_ in totals.adjustments if amount > 0), ZERO)
    charges = -sum((amount for amount, _rate_ in totals.adjustments if amount < 0), ZERO)
    for tag, value in (
        ("AllowanceTotalAmount", allowances),
        ("ChargeTotalAmount", charges),
        ("PrepaidAmount", totals.prepaid),
        ("PayableRoundingAmount", totals.rounding),
    ):
        if value:
            _money(monetary, tag, value, currency)
    _money(monetary, "PayableAmount", totals.payable, currency)

    for index, line in enumerate(totals.lines, 1):
        _line(root, index, line, data, currency, credit_note)
    return root


def ubl_to_string(root: ET.Element) -> str:
    # The main elements use the default namespace, which differs per document type.
    ET.register_namespace("", root.tag[1:].partition("}")[0])
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True).decode("utf-8")


def write_ubl(data: dict, output_path: str):
    with open(output_path, "w", encoding="utf-8", newline="\n") as output:
        output.write(ubl_to_string(build_ubl(data)))
    print(f"  UBL written to: {output_path}")
