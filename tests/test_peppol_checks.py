import unittest

from amounts import normalise_amount
from peppol_checks import validate_for_export
from ubl_samples import SAMPLES


class AmountTest(unittest.TestCase):
    def test_printed_amounts(self):
        cases = {
            "1.234,56": "1234.56", "1,234.56": "1234.56", "1.234.567,89": "1234567.89", "€ 100,-": "100",
            "€ -12,50": "-12.50", "12,50-": "-12.50", "EUR 12.00": "12.00", "0,01235": "0.01235", "400.0": "400.0",
            "": "", None: "", "n.v.t.": "",
        }
        for raw, expected in cases.items():
            with self.subTest(raw):
                self.assertEqual(normalise_amount(raw), expected)


class PeppolChecksTest(unittest.TestCase):
    def errors(self, sample="standard", **changes):
        issues = validate_for_export({**SAMPLES[sample], **changes})
        return {issue["code"] for issue in issues if issue["severity"] == "error"}

    def test_problems_are_reported_before_export(self):
        cases = (
            ("credit_note", {"preceding_invoice_ref": ""}, "missing-original-invoice"),
            ("standard", {"invoice_type_code": "384"}, "invoice-type"),
            ("standard", {"supplier_iban": ""}, "missing-iban"),
            ("direct_debit", {"mandate_ref": None}, "missing-mandate"),
            ("standard", {"buyer_kvk": "", "buyer_vat": ""}, "missing-peppol-id"),
            ("standard", {"buyer_endpoint": "12345678"}, "bad-peppol-id"),
            ("standard", {"supplier_vat": "NL123"}, "bad-vat-number"),
            ("standard", {"buyer_city": ""}, "incomplete-address"),
            ("intra_community_goods", {"delivery_date": ""}, "missing-delivery-date"),
            ("reverse_charge_domestic", {"buyer_vat": ""}, "missing-buyer-vat"),
            ("standard", {"issue_date": "2026-02-30"}, "bad-date"),
        )
        for sample, changes, expected in cases:
            with self.subTest(expected):
                self.assertIn(expected, self.errors(sample, **changes))

    def test_unexplained_zero_vat_is_a_warning(self):
        issues = validate_for_export({**SAMPLES["zero_rate"], "zero_vat_reason": ""})

        self.assertIn(("warn", "zero-vat-reason"), {(issue["severity"], issue["code"]) for issue in issues})


if __name__ == "__main__":
    unittest.main()
