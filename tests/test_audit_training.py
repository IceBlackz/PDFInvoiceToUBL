import unittest

from audit_training import _clean_entries, _correction_payload


def valid_invoice():
    return {
        "invoice_id": "INV-1",
        "issue_date": "2026-02-12",
        "currency": "EUR",
        "buyer_ref": "KA-01",
        "supplier_name": "Supplier BV",
        "supplier_address": "Mainstreet 1",
        "supplier_postcode": "1234 AB",
        "supplier_city": "Utrecht",
        "supplier_country": "NL",
        "buyer_name": "Buyer BV",
        "buyer_address": "Buyerstreet 2",
        "buyer_postcode": "2345 CD",
        "buyer_city": "Amsterdam",
        "buyer_country": "NL",
        "subtotal": "100.00",
        "total_excl_vat": "100.00",
        "total_vat": "21.00",
        "total_incl_vat": "121.00",
        "payable_amount": "121.00",
        "tax_lines": [{"rate": "21", "base": "100.00", "amount": "21.00"}],
        "line_items": [{
            "description": "Service",
            "quantity": "1",
            "unit_price": "100.00",
            "net_amount": "100.00",
            "vat_rate": "21",
        }],
    }


class AuditTrainingTest(unittest.TestCase):
    def test_clean_entries_removes_duplicates_and_error_examples(self):
        good = {
            "supplier": "Supplier BV",
            "text_snippet": "invoice text",
            "correct_output": valid_invoice(),
        }
        bad_invoice = valid_invoice()
        bad_invoice["buyer_ref"] = None
        bad_invoice["order_ref"] = None
        bad = {
            "supplier": "Supplier BV",
            "text_snippet": "bad invoice text",
            "correct_output": bad_invoice,
        }

        cleaned, stats = _clean_entries([good, dict(good), bad])

        self.assertEqual(len(cleaned), 1)
        self.assertEqual(stats["duplicates_removed"], 1)
        self.assertEqual(stats["error_examples_removed"], 1)
        self.assertIn("fingerprint", cleaned[0])

    def test_payload_accepts_old_correction_keys(self):
        payload = valid_invoice()

        self.assertIs(_correction_payload({"corrected": payload}), payload)


if __name__ == "__main__":
    unittest.main()
