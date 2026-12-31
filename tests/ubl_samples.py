"""Invoice data for every UBL variant the app writes.

tests/test_ubl_builder.py checks the structure; tools/peppol_validate.py --samples
runs the results through the official Peppol validators. All parties are fictional.
"""

BASE = {
    "invoice_id": "2026-0042",
    "invoice_type_code": "380",
    "issue_date": "2026-12-15",
    "due_date": "2027-01-14",
    "currency": "EUR",
    "supplier_name": "Testbedrijf Voorbeeld BV",
    "supplier_vat": "NL 1234.56.789.B01",
    "supplier_kvk": "12345678",
    "supplier_iban": "NL91 ABNA 0417 1643 00",
    "supplier_bic": "ABNANL2A",
    "supplier_address": "Dorpsstraat 1",
    "supplier_postcode": "1234 AB",
    "supplier_city": "Utrecht",
    "supplier_country": "NL",
    "buyer_name": "Klant Fictief BV",
    "buyer_vat": "NL987654321B01",
    "buyer_kvk": "87654321",
    "buyer_ref": "PO-7781",
    "buyer_address": "Kerkweg 5",
    "buyer_postcode": "3511 AA",
    "buyer_city": "Utrecht",
    "buyer_country": "Nederland",
    "payment_terms": "30 dagen netto",
    "payment_means": "30",
    "tax_lines": [{"rate": "21.00", "base": "300.00", "amount": "63.00"}, {"rate": "9", "base": "100.00", "amount": "9.00"}],
    "subtotal": "400.00",
    "total_excl_vat": "400.00",
    "total_vat": "72.00",
    "total_incl_vat": "472.00",
    "payable_amount": "472.00",
    "line_items": [
        {"id": "A1", "description": "Kantoorstoel", "quantity": "2", "unit": "stuk", "unit_price": "150.00", "net_amount": "300.00", "vat_rate": "21"},
        {"description": "Vakboek administratie", "quantity": "4", "unit": "EA", "unit_price": "25.00", "net_amount": "100.00", "vat_rate": "9"},
    ],
}


def _single(net, vat, rate, **line):
    """Totals and one line for a simple invoice."""
    total = f"{float(net) + float(vat):.2f}"
    return {
        "tax_lines": [{"rate": rate, "base": net, "amount": vat}],
        "subtotal": net, "total_excl_vat": net, "total_vat": vat, "total_incl_vat": total, "payable_amount": total,
        "line_items": [{"description": "Dienst", "quantity": "1", "unit_price": net, "net_amount": net, "vat_rate": rate, **line}],
    }


SAMPLES = {
    "standard": BASE,
    "credit_note": {**BASE, "invoice_type_code": "381", "preceding_invoice_ref": "2026-0001"},
    "credit_note_printed_negative": {
        **BASE, "invoice_type_code": "381", "preceding_invoice_ref": "2026-0001",
        **_single("-100.00", "-21.00", "21", quantity="-1", unit_price="100.00"),
    },
    "return_line": {
        **BASE, **_single("80.00", "16.80", "21"),
        "line_items": [
            {"description": "Levering", "quantity": "1", "unit_price": "100.00", "net_amount": "100.00", "vat_rate": "21"},
            {"description": "Retour", "quantity": "1", "unit_price": "-20.00", "net_amount": "-20.00", "vat_rate": "21"},
        ],
    },
    "line_discount": {**BASE, **_single("277.50", "58.28", "21", quantity="3", unit_price="100.00", discount_pct="7.5")},
    "document_discount": {
        **BASE, "discount_amount": "40.00", "total_excl_vat": "360.00", "total_vat": "64.80",
        "total_incl_vat": "424.80", "payable_amount": "424.80",
        "tax_lines": [{"rate": "21", "base": "270.00", "amount": "56.70"}, {"rate": "9", "base": "90.00", "amount": "8.10"}],
    },
    "fractional_price": {**BASE, **_single("10.00", "2.10", "21", quantity="3", unit_price="")},
    "small_unit_price": {**BASE, **_single("12.35", "2.59", "21", quantity="1000", unit_price="0.01235", unit="kWh")},
    "rounding_cent": {**BASE, "total_excl_vat": "399.99", "total_incl_vat": "471.99", "payable_amount": "471.99"},
    "prepaid": {**BASE, "payable_amount": "372.00"},
    "payment_discount": {**BASE, "payment_discount": "8.00", "payable_amount": "464.00"},
    "zero_rate": {**BASE, **_single("100.00", "0.00", "0"), "zero_vat_reason": "Z"},
    "exempt": {**BASE, **_single("100.00", "0.00", "0"), "zero_vat_reason": "E"},
    "reverse_charge_domestic": {**BASE, **_single("100.00", "0.00", "0"), "zero_vat_reason": "AE"},
    "reverse_charge_belgium": {
        **BASE, **_single("100.00", "0.00", "0"), "buyer_country": "BE", "buyer_kvk": "0202.239.951",
        "buyer_vat": "BE 0202.239.951", "buyer_postcode": "1000", "buyer_city": "Brussel",
    },
    "intra_community_goods": {
        **BASE, **_single("100.00", "0.00", "0"), "zero_vat_reason": "K", "delivery_date": "2026-12-14",
        "buyer_country": "DE", "buyer_kvk": "", "buyer_vat": "DE123456788", "buyer_postcode": "10115", "buyer_city": "Berlin",
    },
    "export": {
        **BASE, **_single("100.00", "0.00", "0"), "buyer_country": "CH", "buyer_kvk": "", "buyer_vat": "",
        "buyer_endpoint": "0183:CHE123456788", "buyer_postcode": "8001", "buyer_city": "Zürich",
    },
    "unlisted_zero_rate_line": {
        **BASE, **_single("110.00", "21.00", "21"), "zero_vat_reason": "Z",
        "tax_lines": [{"rate": "21", "base": "100.00", "amount": "21.00"}],
        "line_items": [
            {"description": "Dienst", "quantity": "1", "unit_price": "100.00", "net_amount": "100.00", "vat_rate": "21"},
            {"description": "Porto", "quantity": "1", "unit_price": "10.00", "net_amount": "10.00", "vat_rate": "0"},
        ],
    },
    "direct_debit": {**BASE, "payment_means": "59", "mandate_ref": "M-2026-1"},
    "old_payment_code": {**BASE, "payment_means": "42"},
    "belgian_supplier": {
        **BASE, "supplier_country": "BE", "supplier_vat": "BE0202239951", "supplier_kvk": "0202239951",
        "supplier_iban": "BE68539007547034", "supplier_bic": "",
    },
}
