"""Smoke tests for the Qt window, run offscreen without network or keychain."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QMessageBox

import gui_qt
from ai_settings_dialog import AiSettingsDialog
from llm_providers import ModelChoices, normalise_llm_config
from my_company import load_my_company
from ubl_samples import SAMPLES

INVOICE = {
    **SAMPLES["line_discount"], "invoice_id": "2026-1",
    "line_items": [{"description": "Dienst", "quantity": "3", "unit_price": "100.00", "net_amount": "277.50", "vat_rate": "21"}],
}


def unexpected_dialog(*args):
    raise AssertionError(f"Unexpected dialog: {args[1:]}")


class GuiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.dir = Path(directory.name)
        self.saved_provider = {}
        for target, value in (
            ("app_config.CONFIG_FILE", self.dir / "config.json"),
            ("llm_settings.CONFIG_FILE", self.dir / "config.json"),
            ("llm_settings.APP_DIR", self.dir),
            ("extractor.CORRECTIONS_FILE", self.dir / "corrections.json"),
            ("batch_store.BATCH_QUEUE_FILE", self.dir / "queue.json"),
            ("llm_settings.load_api_key", lambda *_: ""),
            ("llm_settings.save_api_key", lambda *_: True),
            ("ai_settings_dialog.AiSettingsDialog.refresh_models", lambda _self: None),
            ("gui_qt.InvoiceQtApp._refresh_models", lambda _self: None),
            ("gui_qt.InvoiceQtApp._startup_checks", lambda _self: None),
            ("gui_qt.InvoiceQtApp._load_preview", lambda _self, _path: None),
            ("gui_qt.QMessageBox.question", unexpected_dialog),  # A real one would block the test run.
            ("gui_qt.show_copyable_error", unexpected_dialog),
            ("gui_qt.start_worker", lambda worker: self.started.append(worker)),
        ):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.started = []
        self.window = self.open_window()

    def open_window(self):
        window = gui_qt.InvoiceQtApp()
        self.addCleanup(self.destroy, window)
        return window

    def destroy(self, window):
        """Delete windows while Qt still runs; leaving them to interpreter exit crashes."""
        window._batch_save_timer.stop()
        window.deleteLater()
        self.app.sendPostedEvents(None, QEvent.DeferredDelete)

    def add_invoices(self, *names):
        paths = [str(self.dir / name) for name in names]
        for path in paths:
            Path(path).touch()
        self.window._add_batch_files(paths)
        return paths

    def test_result_goes_to_the_invoice_it_was_started_for(self):
        first, second = self.add_invoices("a.pdf", "b.pdf")
        self.window._open_batch_item(1)

        self.window._extraction_done(first, {**INVOICE, "_raw_text": "text"})

        self.assertEqual(self.window.extracted, {})
        self.assertEqual(self.window.batch_items[0]["status"], "Extracted")
        self.window._open_batch_item(0)
        self.assertEqual(self.window.fields["invoice_id"].text(), "2026-1")
        self.assertEqual(self.window.batch_items[0]["status"], "Extracted")

    def test_editing_after_generating_discards_the_old_xml(self):
        (path,) = self.add_invoices("a.pdf")
        self.window._extraction_done(path, {**INVOICE, "_raw_text": "text"})
        self.window._generate_ubl()
        self.assertIn("2026-1", self.window.ubl_xml)

        self.window.fields["invoice_id"].setText("2026-2")

        self.assertEqual(self.window.ubl_xml, "")

    def test_extracted_net_amount_is_kept(self):
        (path,) = self.add_invoices("a.pdf")
        self.window._extraction_done(path, {**INVOICE, "_raw_text": "text"})

        self.assertEqual(self.window.item_rows[0]["net_amount"], "277.50")

    def test_batch_survives_a_restart(self):
        (path,) = self.add_invoices("a.pdf")
        self.window._extraction_done(path, {**INVOICE, "_raw_text": "text"})
        self.window.close()

        window = self.open_window()

        self.assertEqual(window.fields["invoice_id"].text(), "2026-1")
        self.assertFalse(window.save_training_btn.isEnabled())

    def test_cloud_use_is_confirmed_once(self):
        (path,) = self.add_invoices("a.pdf")
        self.window.llm_config = normalise_llm_config({"provider": "anthropic", "api_key": "key"})

        with patch.object(QMessageBox, "question", return_value=QMessageBox.No) as ask:
            self.window._run_extraction()
        self.assertEqual((ask.call_count, len(self.started)), (1, 0))

        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes) as ask:
            self.window._run_extraction()
            self.window._run_extraction()
        self.assertEqual((ask.call_count, len(self.started)), (1, 2))

    def test_settings_dialog_offers_models_and_accepts_typed_names(self):
        for lang in ("en", "nl"):
            self.window.lang = lang
            dialog = AiSettingsDialog(self.window, self.window.s, provider="anthropic")
            dialog._pending = llm = dialog.current_config()
            dialog._models_loaded(llm, ModelChoices(["claude-opus-5-6", "claude-haiku-5-5"], "claude-opus-5-6"))

            self.assertEqual(dialog.selected_model(), "claude-opus-5-6")
            self.assertIn("$4", dialog.model_label.text())
            dialog.model_combo.setCurrentIndex(1)
            self.assertEqual(dialog.selected_model(), "claude-haiku-5-5")
            dialog.model_combo.setCurrentText("claude-something-new")
            self.assertEqual(dialog.selected_model(), "claude-something-new")

    def test_my_company_dialog_saves_and_fills_the_open_invoice(self):
        (path,) = self.add_invoices("a.pdf")
        invoice = {**INVOICE, "buyer_vat": "", "buyer_kvk": "", "buyer_name": "J. Jansen"}
        self.window._extraction_done(path, {**invoice, "_raw_text": "Factuur aan Klant Fictief"})
        own = {"name": "Klant Fictief BV", "vat": "NL987654321B01", "kvk": "87654321", "address": "Kerkweg 5",
               "postcode": "3511 AA", "city": "Utrecht", "country": "NL"}

        def fill_in(dialog):
            self.assertEqual(dialog.edits["name"].text(), "J. Jansen")
            for key, value in own.items():
                dialog.edits[key].setText(value)
            dialog._save()
            return dialog.result()

        with patch("gui_qt.MyCompanyDialog.exec", fill_in):
            self.window._open_my_company()

        self.assertEqual(load_my_company()["kvk"], "87654321")
        self.assertEqual(self.window.fields["buyer_name"].text(), "Klant Fictief BV")
        self.assertEqual(self.window.fields["buyer_kvk"].text(), "87654321")
        self.assertEqual(self.window.ubl_xml, "")

    def test_large_pages_can_be_scrolled(self):
        self.window.resize(1100, 680)
        self.window.show()
        self.window.page_images = [QPixmap(1200, 1700)]
        self.window._render_current_page()
        self.app.processEvents()

        area = self.window.preview.parentWidget().parentWidget()
        self.assertGreater(area.horizontalScrollBar().maximum(), 0)
        self.assertGreater(area.verticalScrollBar().maximum(), 0)

    def test_both_languages_have_the_same_texts(self):
        self.assertEqual(set(gui_qt.STRINGS["en"]), set(gui_qt.STRINGS["nl"]))


if __name__ == "__main__":
    unittest.main()
