import unittest

from ubl_builder import build_ubl


NS = {
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}


def text(root, xpath):
    value = root.find(xpath, NS)
    return value.text if value is not None else None


class UblBuilderTest(unittest.TestCase):
    def base_invoice(self):
        return {
            "invoice_id": "INV-1",
            "invoice_type_code": "380",
            "issue_date": "2026-02-12",
            "due_date": "2026-03-12",
            "currency": "EUR",
            "buyer_ref": "KA-01",
            "supplier_name": "Supplier BV",
            "supplier_vat": "NL123456789B01",
            "supplier_kvk": "12345678",
            "supplier_address": "Mainstreet 1",
            "supplier_postcode": "1234 AB",
            "supplier_city": "Utrecht",
            "supplier_country": "NL",
            "buyer_name": "Buyer BV",
            "buyer_vat": "NL987654321B01",
            "buyer_address": "Buyerstreet 2",
            "buyer_postcode": "2345 CD",
            "buyer_city": "Amsterdam",
            "buyer_country": "NL",
            "payment_means": "30",
            "subtotal": "18.00",
            "total_excl_vat": "18.00",
            "total_vat": "3.78",
            "total_incl_vat": "21.78",
            "payable_amount": "21.78",
            "tax_lines": [{"rate": "21", "base": "18.00", "amount": "3.78"}],
            "line_items": [{
                "id": "A-1",
                "description": "Test product",
                "quantity": "2",
                "unit": "kg",
                "unit_price": "10.00",
                "discount_pct": "10",
                "net_amount": "18.00",
                "vat_rate": "21",
            }],
        }

    def test_emits_party_addresses_and_countries(self):
        root = build_ubl(self.base_invoice())

        self.assertEqual(
            text(root, ".//cac:AccountingSupplierParty//cac:PostalAddress/cbc:StreetName"),
            "Mainstreet 1",
        )
        self.assertEqual(
            text(root, ".//cac:AccountingCustomerParty//cac:PostalAddress/cac:Country/cbc:IdentificationCode"),
            "NL",
        )
        self.assertEqual(text(root, ".//cbc:DueDate"), "2026-03-12")
        self.assertEqual(text(root, ".//cbc:InvoiceTypeCode"), "380")

    def test_line_discount_uses_net_price_and_line_allowance(self):
        root = build_ubl(self.base_invoice())

        self.assertEqual(
            text(root, ".//cac:InvoiceLine/cac:Price/cbc:PriceAmount"),
            "9.00",
        )
        self.assertEqual(
            text(root, ".//cac:InvoiceLine/cac:AllowanceCharge/cbc:Amount"),
            "2.00",
        )
        quantity = root.find(".//cac:InvoiceLine/cbc:InvoicedQuantity", NS)
        self.assertIsNotNone(quantity)
        self.assertEqual(quantity.attrib["unitCode"], "KGM")
        self.assertEqual(quantity.text, "2")

    def test_document_allowance_only_when_discount_is_above_lines(self):
        data = self.base_invoice()
        data["subtotal"] = "100.00"
        data["discount_amount"] = "10.00"
        data["total_excl_vat"] = "90.00"
        data["total_vat"] = "18.90"
        data["total_incl_vat"] = "108.90"
        data["payable_amount"] = "108.90"
        data["tax_lines"] = [{"rate": "21", "base": "90.00", "amount": "18.90"}]
        data["line_items"] = [{
            "description": "Service",
            "quantity": "1",
            "unit": "EA",
            "unit_price": "100.00",
            "net_amount": "100.00",
            "vat_rate": "21",
        }]

        root = build_ubl(data)

        self.assertEqual(
            text(root, "./cac:AllowanceCharge/cbc:Amount"),
            "10.00",
        )
        self.assertEqual(
            text(root, ".//cac:LegalMonetaryTotal/cbc:LineExtensionAmount"),
            "100.00",
        )
        self.assertEqual(
            text(root, ".//cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount"),
            "90.00",
        )

    def test_order_ref_satisfies_reference_without_fake_buyer_reference(self):
        data = self.base_invoice()
        data["buyer_ref"] = None
        data["order_ref"] = "PO-123"
        root = build_ubl(data)

        self.assertIsNone(text(root, ".//cbc:BuyerReference"))
        self.assertEqual(text(root, ".//cac:OrderReference/cbc:ID"), "PO-123")


if __name__ == "__main__":
    unittest.main()
