import unittest

from output_naming import DEFAULT_OUTPUT_BLOCKS, build_output_filename, safe_filename_part


class OutputNamingTests(unittest.TestCase):
    def test_default_blocks_drop_missing_values(self):
        name = build_output_filename(
            {
                "invoice_id": "INV-001",
                "supplier_name": "Acme BV",
                "issue_date": "2026-06-21",
                "buyer_ref": "",
                "order_ref": None,
            },
            DEFAULT_OUTPUT_BLOCKS,
            "source.pdf",
        )

        self.assertEqual(name, "INV-001_Acme_BV_2026-06-21.xml")

    def test_filename_parts_are_sanitised(self):
        self.assertEqual(safe_filename_part(' A/B: "Test"  '), "A-B_Test")

    def test_falls_back_to_source_stem(self):
        self.assertEqual(build_output_filename({}, DEFAULT_OUTPUT_BLOCKS, "scan 01.pdf"), "scan_01.xml")


if __name__ == "__main__":
    unittest.main()
