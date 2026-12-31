import unittest

from invoice_checks import validate_invoice_data


class InvoiceChecksTest(unittest.TestCase):
    def valid_invoice(self):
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

    def test_valid_invoice_has_no_errors(self):
        issues = validate_invoice_data(self.valid_invoice())

        self.assertEqual([i for i in issues if i["severity"] == "error"], [])

    def test_missing_reference_is_reported(self):
        data = self.valid_invoice()
        data["buyer_ref"] = None
        data["order_ref"] = None

        issues = validate_invoice_data(data)

        self.assertIn("missing-reference", {i["code"] for i in issues})

    def test_tax_mismatch_is_error(self):
        data = self.valid_invoice()
        data["tax_lines"] = [{"rate": "21", "base": "100.00", "amount": "20.00"}]

        issues = validate_invoice_data(data)

        self.assertIn("tax-line-mismatch", {i["code"] for i in issues})
        self.assertIn("tax-total-mismatch", {i["code"] for i in issues})

    def test_flags_wrong_quantity_without_discount(self):
        issues = validate_invoice_data({
            "line_items": [{"description": "Book", "quantity": "1", "unit_price": "25.00", "net_amount": "100.00"}],
        })

        self.assertIn("line-total-mismatch", {issue["code"] for issue in issues})


if __name__ == "__main__":
    unittest.main()
