"""Mistakes seen with small local models on real invoices, rebuilt with fictional data."""

import unittest

from extractor import _remove_leader_dots, _text_only_in_ocr, _tidy_layout
from peppol_checks import validate_for_export
from reconcile import iban_ok, printed_amounts, reconcile
from ubl_builder import calculate
from ubl_samples import SAMPLES


def line(net, price=None, quantity="1", **extra):
    return {"description": "Artikel", "quantity": quantity, "unit_price": price, "net_amount": net, "vat_rate": "21", **extra}


class ReconcileTest(unittest.TestCase):
    def test_line_totals_including_vat(self):
        data = reconcile({
            "total_excl_vat": "30.00", "total_vat": "6.30", "total_incl_vat": "36.30",
            "line_items": [line("12.10", "10.00"), line("24.20", "20.00")],
        }, "")

        self.assertEqual([item["net_amount"] for item in data["line_items"]], ["10.00", "20.00"])

    def test_subtotal_before_invoice_discount(self):
        data = reconcile({
            "total_excl_vat": "300.00", "total_vat": "59.85", "total_incl_vat": "344.85", "discount_amount": "16.00",
            "payment_discount": "4.28", "payable_amount": "339.67",
            "tax_lines": [{"rate": "21", "base": "300.00", "amount": "59.85"}], "line_items": [line("300.00")],
        }, "Korting 15,00- Totaal factuurbedrag 285,00 Belastbaar bedrag 285,00")

        self.assertEqual((data["total_excl_vat"], data["discount_amount"]), ("285.00", "15.00"))
        self.assertEqual(data["tax_lines"][0]["base"], "285.00")
        self.assertEqual(data["payment_discount"], "5.18")
        totals = calculate(data)
        self.assertEqual((totals.payable, totals.prepaid), (totals.incl, 0))

    def test_missing_and_misread_line_amounts(self):
        totals = {"total_excl_vat": "130.00", "total_vat": "27.30", "total_incl_vat": "157.30"}
        missing = reconcile({**totals, "line_items": [line("100.00"), line(None)]}, "40,00 25,00% 30,00")
        misread = reconcile({**totals, "line_items": [line("30.00"), line("25.00", "25.00", "4")]}, "4 ST 25,00 100,00 30,00")

        self.assertEqual(missing["line_items"][1]["net_amount"], "30.00")
        self.assertEqual(misread["line_items"][1]["net_amount"], "100.00")

    def test_unit_price_read_as_line_total(self):
        data = reconcile({
            "total_excl_vat": "155.00", "total_vat": "32.55", "total_incl_vat": "187.55",
            "line_items": [line("80.00", "30.00", "3"), line("15.00", "15.00")],
        }, "1,75 uur 80,00 140,00  15,00 15,00  155,00")

        first = data["line_items"][0]
        self.assertEqual((first["quantity"], first["unit_price"], first["net_amount"]), ("1.75", "80.00", "140.00"))

    def test_invented_vat_is_replaced_by_the_printed_pair(self):
        data = reconcile({
            "total_excl_vat": "250.00", "total_vat": "20.10", "total_incl_vat": "270.10", "payable_amount": "270.10",
            "tax_lines": [{"rate": "9", "base": "223.33", "amount": "20.10"}], "line_items": [line("250.00")],
        }, "Netto 250,00 Kortingen 120,00- BTW 22,50 Totaal 272,50")

        self.assertEqual((data["total_vat"], data["total_incl_vat"], data["payable_amount"]), ("22.50", "272.50", "272.50"))
        self.assertEqual(data["tax_lines"][0], {"rate": "9", "base": "250.00", "amount": "22.50"})

    def test_single_vat_row_follows_the_printed_totals(self):
        totals = {"total_excl_vat": "250.00", "total_vat": "22.50", "total_incl_vat": "272.50", "line_items": [line("250.00")]}
        text = "250,00 22,50 272,50"
        wrong_row = {"rate": "9", "base": "223.33", "amount": "20.10"}
        other_rate = {"rate": "21", "base": "223.33", "amount": "20.10"}

        self.assertEqual(reconcile({**totals, "tax_lines": [dict(wrong_row)]}, text)["tax_lines"][0]["amount"], "22.50")
        self.assertEqual(reconcile({**totals, "tax_lines": [dict(other_rate)]}, text)["tax_lines"][0], other_rate)

    def test_summary_per_product_group_is_not_a_line(self):
        summary = [line("90.00", None, None), line("60.00", None, None)]
        totals = {"total_excl_vat": "150.00", "total_vat": "31.50", "total_incl_vat": "181.50"}
        data = reconcile({**totals, "line_items": [line("100.00", "100.00"), line("50.00", "50.00"), *summary]}, "")
        only_summary = reconcile({**totals, "line_items": [dict(item) for item in summary]}, "")

        self.assertEqual([item["net_amount"] for item in data["line_items"]], ["100.00", "50.00"])
        self.assertEqual(len(only_summary["line_items"]), 2)

    def test_total_including_vat_read_as_excluding(self):
        data = reconcile({
            "total_excl_vat": "181.50", "total_vat": "31.50", "total_incl_vat": "213.00", "payable_amount": "213.00",
            "line_items": [line("150.00")],
        }, "excl. 150,00 BTW 31,50 incl. 181,50")

        self.assertEqual((data["total_excl_vat"], data["total_incl_vat"], data["payable_amount"]), ("150.00", "181.50", "181.50"))

    def test_vat_row_ignores_rows_of_free_items(self):
        data = reconcile({
            "total_excl_vat": "250.00", "total_vat": "22.50", "total_incl_vat": "272.50", "line_items": [line("250.00")],
            "tax_lines": [{"rate": "9", "base": "223.33", "amount": "20.10"}, {"rate": "21", "base": "0.01", "amount": "0.00"}],
        }, "250,00 22,50 272,50")

        self.assertEqual([(row["base"], row["amount"]) for row in data["tax_lines"]], [("250.00", "22.50"), ("0.00", "0.00")])

    def test_two_vat_rates_mixed_up_with_the_totals(self):
        data = reconcile({
            "total_excl_vat": "360.00", "total_vat": "69.00", "total_incl_vat": "360.00", "line_items": [line("300.00")],
            "tax_lines": [{"rate": "9", "base": "300.00", "amount": "27.00"}, {"rate": "21", "base": "200.00", "amount": "42.00"}],
        }, "100,00 9,00 9,00  200,00 21,00 42,00  300,00 51,00 351,00".replace("351,00", "360,00").replace("51,00", "60,00"))
        # 9.00 + 42.00 is not 60.00, so only the totals can be proven here.
        self.assertEqual((data["total_excl_vat"], data["total_vat"]), ("300.00", "60.00"))
        self.assertEqual(data["tax_lines"][0]["base"], "300.00")

        data = reconcile({
            "total_excl_vat": "351.00", "total_vat": "69.00", "total_incl_vat": "351.00", "line_items": [line("300.00")],
            "tax_lines": [{"rate": "9", "base": "300.00", "amount": "27.00"}, {"rate": "21", "base": "200.00", "amount": "42.00"}],
        }, "100,00 9,00 9,00  200,00 21,00 42,00  300,00 51,00 351,00")
        self.assertEqual((data["total_excl_vat"], data["total_vat"]), ("300.00", "51.00"))
        self.assertEqual([(row["base"], row["amount"]) for row in data["tax_lines"]], [("100.00", "9.00"), ("200.00", "42.00")])

    def test_only_kvk_number_is_the_suppliers(self):
        data = reconcile({"buyer_kvk": "12345678"}, "Handelsreg. Utrecht: 12345678")

        self.assertEqual((data["supplier_kvk"], data["buyer_kvk"]), ("12345678", None))

    def test_a_missing_line_is_not_hidden(self):
        data = reconcile({
            "total_excl_vat": "150.00", "total_vat": "31.50", "total_incl_vat": "181.50", "line_items": [line("100.00")],
        }, "Dienst 100,00 Artikel 50,00 Totaal 150,00 BTW 31,50 181,50")

        self.assertEqual(data["line_items"][0]["net_amount"], "100.00")

    def test_nothing_changes_without_proof(self):
        original = {
            "total_excl_vat": "150.00", "total_vat": "21.00", "total_incl_vat": "181.00", "discount_amount": "0.00",
            "line_items": [line("100.00"), line(None)],
        }
        data = reconcile({**original, "line_items": [dict(item) for item in original["line_items"]]}, "Totaal 181,00")

        self.assertEqual({key: data[key] for key in original}, original)

    def test_document_type_and_payment(self):
        invoice = reconcile({"invoice_type_code": "381", "preceding_invoice_ref": "1"}, "Termijnfactuur")
        credit = reconcile({"invoice_type_code": "381", "preceding_invoice_ref": "1", "mandate_ref": "M1"}, "Creditnota")

        self.assertEqual((invoice["invoice_type_code"], invoice["preceding_invoice_ref"]), ("380", None))
        self.assertEqual((credit["invoice_type_code"], credit["preceding_invoice_ref"]), ("381", "1"))
        self.assertEqual(credit["payment_means"], "59")

    def test_dutch_postcode_and_kvk(self):
        data = reconcile(
            {"supplier_postcode": "4321", "supplier_city": "XY", "buyer_postcode": "1234", "buyer_city": "AB Utrecht"},
            "Weg 60 4321 XY\nVOORSTAD\nWeg 1, 1234 AB Utrecht\nKvK Utrecht 12345678",
        )

        self.assertEqual((data["supplier_postcode"], data["supplier_city"]), ("4321 XY", None))
        self.assertEqual((data["buyer_postcode"], data["buyer_city"]), ("1234 AB", "Utrecht"))
        self.assertEqual(data["supplier_kvk"], "12345678")

    def test_iban_and_invented_bic(self):
        self.assertTrue(iban_ok("NL91 ABNA 0417 1643 00"))
        self.assertFalse(iban_ok("NL91 ABNA 0417 1643 01"))
        self.assertIsNone(reconcile({"supplier_bic": "BANK02"}, "")["supplier_bic"])
        issues = validate_for_export({**SAMPLES["standard"], "supplier_iban": "NL91ABNA0417164301"})
        self.assertIn("bad-iban", {issue["code"] for issue in issues})

    def test_printed_amounts(self):
        found = printed_amounts("1.234,70 EUR 45,60- €321.09 5,00 % 1 234,50")
        self.assertLessEqual({"1234.70", "45.60", "321.09", "5.00", "1234.50"}, {str(amount) for amount in found})

    def test_free_lines_do_not_add_zero_vat(self):
        free = {"description": "Verzendkosten", "id": "V", "quantity": "1", "net_amount": "0.00", "vat_rate": "0"}
        single = SAMPLES["line_discount"]
        totals = calculate({**single, "line_items": [*single["line_items"], free]})

        self.assertEqual(list(totals.tax), ["21"])


class TextLayoutTest(unittest.TestCase):
    def test_leader_dots(self):
        self.assertEqual(
            _remove_leader_dots(".In..v.o..ic..e. .d.a..t.e............M..a.r. .3.1.., .2..0.2..6...... Total €321.09").split(),
            "Invoice date Mar 31, 2026 Total €321.09".split(),
        )
        self.assertEqual(_remove_leader_dots("Totaal 1.234,56"), "Totaal 1.234,56")

    def test_columns_stay_apart(self):
        self.assertEqual(_tidy_layout("      Straat 1            Weg 2  \n\n         KvK 1"), "Straat 1    Weg 2\n KvK 1")

    def test_ocr_adds_only_new_text(self):
        self.assertEqual(
            _text_only_in_ocr("Factuur 42    Datum 1-1-2026\nTotaal € 10,00", "Factuur 42\nDatum\nTotaal\n€10,00\nLogo Voorbeeld BV"),
            ["Logo Voorbeeld BV"],
        )


if __name__ == "__main__":
    unittest.main()
