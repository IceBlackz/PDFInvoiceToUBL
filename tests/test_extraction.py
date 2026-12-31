import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import extractor
from evidence import check_against_text, extraction_problems, printed_dates

TEXT = """Voorbeeld BV    KvK 12345678    BTW NL123456789B01
Factuur F-1    Factuurdatum 15-12-2026
Klant BV    Uw BTW NL987654321B01
Dienst 100,00  Artikel 50,00
Totaal excl. 150,00  BTW 31,50  Totaal 181,50"""
GOOD = {
    "invoice_id": "F-1", "issue_date": "2026-12-15", "supplier_name": "Voorbeeld BV", "supplier_vat": "NL123456789B01",
    "supplier_kvk": "12345678", "buyer_name": "Klant BV", "buyer_vat": "NL987654321B01",
    "total_excl_vat": "150.00", "total_vat": "31.50", "total_incl_vat": "181.50",
    "line_items": [{"description": "Dienst", "quantity": "1", "net_amount": "100.00"}, {"description": "Artikel", "quantity": "1", "net_amount": "50.00"}],
}


class EvidenceTest(unittest.TestCase):
    def test_good_answer_has_no_problems(self):
        self.assertEqual(extraction_problems(GOOD, TEXT), [])

    def test_made_up_values_are_reported(self):
        data = {**GOOD, "total_vat": "30.10", "due_date": "2027-01-14", "supplier_iban": "NL91ABNA0417164300"}
        messages = " ".join(issue["message"] for issue in check_against_text(data, TEXT))

        for value in ("30.10", "2027-01-14", "NL91ABNA0417164300"):
            self.assertIn(value, messages)
        self.assertEqual(check_against_text(data, ""), [])

    def test_swapped_parties_are_reported(self):
        data = {**GOOD, "supplier_vat": "NL987654321B01", "buyer_vat": "NL123456789B01"}

        self.assertIn("NL123456789B01 is the supplier", " ".join(extraction_problems(data, TEXT)))

    def test_date_notations(self):
        text = "05.10.2026 1/9/26 14-Nov-2026 5 oktober 2026 Jul 31, 2026 23 maart 2026 2026-01-02"

        self.assertEqual(printed_dates(text), {
            "2026-10-05", "2026-09-01", "2026-11-14", "2026-07-31", "2026-03-23", "2026-01-02",
        })


class SecondLookTest(unittest.TestCase):
    def extract(self, *answers):
        with (
            patch("extractor.extract_text", return_value=TEXT),
            patch("extractor.get_relevant_examples", return_value=[]),
            patch("extractor.run_llm", side_effect=[a if isinstance(a, Exception) else json.dumps(a) for a in answers]) as run,
        ):
            return extractor.extract_invoice("x.pdf", {"provider": "ollama"}), run

    def test_good_answer_needs_one_request(self):
        self.assertEqual(self.extract(GOOD)[1].call_count, 1)

    def test_problems_get_one_second_look(self):
        bad = {**GOOD, "line_items": GOOD["line_items"][:1]}
        result, run = self.extract(bad, GOOD)

        self.assertEqual((run.call_count, len(result["line_items"])), (2, 2))
        self.assertIn("adds up to 100.00", run.call_args.args[0])

    def test_first_answer_survives_a_worse_or_failed_second_look(self):
        bad = {**GOOD, "line_items": GOOD["line_items"][:1]}
        for second in ({**bad, "buyer_name": None}, RuntimeError("offline")):
            self.assertEqual(self.extract(bad, second)[0]["buyer_name"], "Klant BV")


class TrainingTest(unittest.TestCase):
    def test_first_time_right_is_saved_and_found_by_footer_name(self):
        with TemporaryDirectory() as folder, patch("extractor.CORRECTIONS_FILE", Path(folder) / "corrections.json"):
            extractor.save_correction("Ander Nederland BV", {"supplier_name": "Ander Nederland BV"}, {"supplier_name": "Ander Nederland BV"})
            extractor.save_correction(TEXT, GOOD, GOOD)
            extractor.save_correction("Derde BV", {}, {"supplier_name": "Derde BV"})

            found = extractor.get_relevant_examples("x " * 2000 + "Voorbeeld BV, Nederland", 1)

        self.assertEqual(found[0]["supplier"], "Voorbeeld BV")


if __name__ == "__main__":
    unittest.main()
