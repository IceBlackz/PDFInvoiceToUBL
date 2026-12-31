import unittest
from unittest.mock import patch

from evidence import check_against_text, extraction_problems
from extractor import build_prompt
from my_company import apply_my_company, company_problems, is_addressed_to
from peppol_checks import validate_for_export
from ubl_samples import SAMPLES

OWN = {
    "name": "Klant Fictief B.V.", "vat": "NL987654321B01", "kvk": "87654321", "endpoint": "",
    "address": "Kerkweg 5", "postcode": "3511 AA", "city": "Utrecht", "country": "NL",
}
OWN_VAT, OTHER_VAT = OWN["vat"], "NL123456789B01"
TEXT = f"Leverancier BV    BTW {OTHER_VAT}    KvK 12345678\nKlant Fictief\nKerkweg 5, 3511 AA Utrecht"


class MyCompanyTest(unittest.TestCase):
    def test_recognises_own_invoices(self):
        for text in ("Klant Fictief", "KLANT FICTIEF BV", "Uw BTW-nummer: NL 9876.54.321.B01", "KvK 87654321"):
            with self.subTest(text):
                self.assertTrue(is_addressed_to(text, OWN))
        # A private order delivered to the same address, and a longer number.
        for text in ("J. Jansen\nKerkweg 5\n3511 AA Utrecht", "Ordernummer 9876543210"):
            with self.subTest(text):
                self.assertFalse(is_addressed_to(text, OWN))
        self.assertFalse(is_addressed_to(TEXT, {}))

    def test_fills_missing_details_and_replaces_a_contact_person(self):
        data = apply_my_company({"supplier_name": "Leverancier BV", "buyer_name": "J. Jansen"}, TEXT, OWN)

        self.assertEqual((data["buyer_name"], data["buyer_vat"], data["buyer_kvk"]), (OWN["name"], OWN_VAT, "87654321"))
        self.assertEqual((data["buyer_address"], data["buyer_city"]), ("Kerkweg 5", "Utrecht"))
        self.assertEqual(data["supplier_name"], "Leverancier BV")

    def test_keeps_a_different_billing_address(self):
        address = {"buyer_address": "Postbus 1", "buyer_postcode": "1234 AB", "buyer_city": "Woerden"}

        self.assertLessEqual(address.items(), apply_my_company(dict(address), TEXT, OWN).items())

    def test_leaves_invoices_to_others_alone(self):
        data = {"buyer_name": "J. Jansen", "buyer_vat": None}

        self.assertEqual(apply_my_company(dict(data), "J. Jansen, Kerkweg 5", OWN), data)

    def test_swapped_parties(self):
        swapped = {
            "supplier_name": "Klant Fictief", "supplier_vat": OWN_VAT, "supplier_city": "Utrecht", "supplier_iban": "X",
            "buyer_name": "Leverancier BV", "buyer_vat": OTHER_VAT, "buyer_kvk": "12345678", "buyer_city": "Cuijk",
        }
        data = apply_my_company(swapped, TEXT, OWN, OTHER_VAT)

        self.assertEqual((data["supplier_name"], data["supplier_vat"], data["supplier_kvk"]), ("Leverancier BV", OTHER_VAT, "12345678"))
        self.assertEqual((data["supplier_city"], data["supplier_iban"]), ("Cuijk", "X"))
        self.assertEqual((data["buyer_name"], data["buyer_vat"]), (OWN["name"], OWN_VAT))

    def test_own_company_as_supplier_without_the_other_party(self):
        data = apply_my_company({"supplier_name": "Klant Fictief", "supplier_vat": OWN_VAT}, TEXT, OWN, OTHER_VAT)

        self.assertIsNone(data["supplier_name"])
        self.assertEqual(data["supplier_vat"], OTHER_VAT)
        self.assertIn("supplier_name is missing.", extraction_problems(data, TEXT, OWN))

    def test_own_sales_invoice_is_left_alone(self):
        data = {"supplier_name": "Klant Fictief B.V.", "supplier_vat": OWN_VAT, "buyer_name": "Afnemer BV"}

        self.assertEqual(apply_my_company(dict(data), f"IBAN X BTW {OWN_VAT}", OWN, OWN_VAT), data)

    def test_own_numbers_need_no_proof(self):
        data = {"buyer_vat": OWN_VAT, "buyer_kvk": "87654321"}

        self.assertEqual(len(check_against_text(data, TEXT)), 2)
        self.assertEqual(check_against_text(data, TEXT, OWN), [])

    def test_solves_the_missing_peppol_id(self):
        data = {**SAMPLES["standard"], "buyer_vat": "", "buyer_kvk": ""}
        self.assertIn("missing-peppol-id", {issue["code"] for issue in validate_for_export(data)})

        apply_my_company(data, TEXT, OWN)
        self.assertEqual([issue for issue in validate_for_export(data) if issue["severity"] == "error"], [])

    @patch("extractor.get_relevant_examples", return_value=[])
    def test_prompt_names_the_buyer_only_on_own_invoices(self, _examples):
        self.assertIn("The buyer on this invoice is Klant Fictief", build_prompt(TEXT, company=OWN))
        self.assertNotIn("Klant Fictief", build_prompt("J. Jansen, Kerkweg 5", company=OWN))

    def test_entered_details_are_checked(self):
        self.assertEqual(company_problems(OWN), [])
        self.assertEqual(len(company_problems({})), 1)
        self.assertIn("VAT number", " ".join(company_problems({**OWN, "vat": "NL12"})))


if __name__ == "__main__":
    unittest.main()
