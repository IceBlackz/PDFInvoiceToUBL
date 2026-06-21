"""Shared configuration, labels, and form definitions for the Qt app."""

from __future__ import annotations

import json
import re
from pathlib import Path

from extractor import DEFAULT_MODEL


APP_DIR = Path(__file__).parent
CONFIG_FILE = APP_DIR / ".invoice_ai_config.json"
APP_VERSION = "0.10.0"
RELEASE_NOTES_FILE = APP_DIR / "RELEASE_NOTES.md"


def load_config() -> dict:
    if not CONFIG_FILE.exists():
        return {}
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(update: dict) -> dict:
    config = load_config()
    config.update(update)
    CONFIG_FILE.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    return config


def sanitise_amount(raw) -> str:
    if raw is None or str(raw).strip() in ("", "null"):
        return ""
    text = str(raw).strip()
    negative = text.endswith("-") or text.startswith("-")
    text = text.strip("-")
    text = re.sub(r"[^\d,.]", "", text)
    if not text:
        return ""
    if re.search(r",\d{1,4}$", text):
        text = text.replace(".", "").replace(",", ".")
    elif text.count(".") > 1:
        parts = text.split(".")
        text = "".join(parts[:-1]) + "." + parts[-1]
    if negative:
        text = "-" + text
    return text


def sanitise_pct(raw) -> str:
    if raw is None or str(raw).strip() in ("", "null"):
        return ""
    return re.sub(r"[^0-9,.-]", "", str(raw)).replace(",", ".").strip("-")


def to_float(raw) -> float:
    try:
        return float(sanitise_amount(raw) or 0)
    except (TypeError, ValueError):
        return 0.0


ENUM_FIELDS_DATA = {
    "invoice_type_code": {
        "tip": "Peppol invoice type code.",
        "values": [
            ("380", "380 - Commercial invoice"),
            ("381", "381 - Credit note"),
            ("384", "384 - Corrected invoice"),
        ],
    },
    "payment_means": {
        "tip": "Common Peppol payment means code.",
        "values": [
            ("30", "30 - Credit transfer"),
            ("42", "42 - Bank account"),
            ("49", "49 - Direct debit"),
        ],
    },
    "currency": {
        "tip": "ISO currency code.",
        "values": [
            ("EUR", "EUR"),
            ("USD", "USD"),
            ("GBP", "GBP"),
        ],
    },
}


def get_enum_values(key: str, _lang: str = "en") -> tuple[list[str], str]:
    data = ENUM_FIELDS_DATA[key]
    return [display for _code, display in data["values"]], data.get("tip", "")


def enum_display_to_code(value: str) -> str:
    text = str(value or "").strip()
    for data in ENUM_FIELDS_DATA.values():
        for code, display in data["values"]:
            if text == display or text == code or text.startswith(f"{code} "):
                return code
    return text


HEADER_SECTIONS_DEF = [
    (
        "invoice",
        [
            ("invoice_id", None, True),
            ("invoice_type_code", None, True),
            ("issue_date", None, True),
            ("due_date", None, False),
            ("order_date", None, False),
            ("delivery_date", None, False),
            ("currency", None, True),
        ],
    ),
    (
        "supplier",
        [
            ("supplier_name", None, True),
            ("supplier_vat", None, False),
            ("supplier_kvk", None, False),
            ("supplier_iban", None, False),
            ("supplier_bic", None, False),
            ("supplier_address", None, False),
            ("supplier_postcode", None, False),
            ("supplier_city", None, False),
            ("supplier_country", None, False),
        ],
    ),
    (
        "buyer",
        [
            ("buyer_name", None, True),
            ("buyer_vat", None, False),
            ("buyer_ref", None, False),
            ("buyer_address", None, False),
            ("buyer_postcode", None, False),
            ("buyer_city", None, False),
            ("buyer_country", None, False),
        ],
    ),
    (
        "references",
        [
            ("order_ref", None, False),
            ("delivery_ref", None, False),
            ("contract_ref", None, False),
            ("payment_terms", None, False),
            ("payment_means", None, False),
        ],
    ),
    (
        "totals",
        [
            ("subtotal", sanitise_amount, False),
            ("discount_amount", sanitise_amount, False),
            ("total_excl_vat", sanitise_amount, True),
            ("total_vat", sanitise_amount, True),
            ("total_incl_vat", sanitise_amount, True),
            ("payable_amount", sanitise_amount, False),
            ("payment_discount", sanitise_amount, False),
        ],
    ),
]

MANDATORY = {key for _section, fields in HEADER_SECTIONS_DEF for key, _san, required in fields if required}

TAX_COLS_DEF = [
    ("rate", sanitise_pct, True),
    ("base", sanitise_amount, True),
    ("amount", sanitise_amount, True),
]

ITEM_COLS_DEF = [
    ("id", None, False),
    ("description", None, True),
    ("quantity", sanitise_amount, True),
    ("unit", None, False),
    ("unit_price", sanitise_amount, False),
    ("discount_pct", sanitise_pct, False),
    ("discount_unit", sanitise_amount, False),
    ("net_amount", sanitise_amount, True),
    ("net_incl_vat", sanitise_amount, False),
    ("vat_rate", sanitise_pct, False),
]

FIELDS = {
    "invoice_id": "Invoice number",
    "invoice_type_code": "Invoice type",
    "issue_date": "Issue date",
    "due_date": "Due date",
    "order_date": "Order date",
    "delivery_date": "Delivery date",
    "currency": "Currency",
    "supplier_name": "Supplier name",
    "supplier_vat": "Supplier VAT",
    "supplier_kvk": "Supplier KvK",
    "supplier_iban": "Supplier IBAN",
    "supplier_bic": "Supplier BIC",
    "supplier_address": "Supplier address",
    "supplier_postcode": "Supplier postcode",
    "supplier_city": "Supplier city",
    "supplier_country": "Supplier country",
    "buyer_name": "Buyer name",
    "buyer_vat": "Buyer VAT",
    "buyer_ref": "Buyer reference",
    "buyer_address": "Buyer address",
    "buyer_postcode": "Buyer postcode",
    "buyer_city": "Buyer city",
    "buyer_country": "Buyer country",
    "order_ref": "Order reference",
    "delivery_ref": "Delivery reference",
    "contract_ref": "Contract reference",
    "payment_terms": "Payment terms",
    "payment_means": "Payment means",
    "subtotal": "Subtotal",
    "discount_amount": "Invoice discount",
    "total_excl_vat": "Total excl. VAT",
    "total_vat": "Total VAT",
    "total_incl_vat": "Total incl. VAT",
    "payable_amount": "Payable amount",
    "payment_discount": "Payment discount",
}

BASE_STRINGS = {
    "hint_start": "Start by choosing a PDF, check the server/model, then run extraction.",
    "hint_file": "PDF preview loaded. Drag boxed text into fields if needed, or run extraction when the server and model look right.",
    "hint_extracting": "Extracting invoice data. Review the fields when it finishes.",
    "hint_details": "Check invoice, supplier, buyer, references, and totals. Required fields are marked with *.",
    "hint_tax": "Check one VAT row per VAT rate on the invoice.",
    "hint_items": "Check line descriptions, quantities, prices, discounts, and VAT rates.",
    "hint_checks": "Resolve errors before generating UBL. Warnings are useful review prompts.",
    "hint_ubl": "Generate and save the UBL XML after the invoice data looks correct.",
    "hint_batch": "Select a row to review an invoice, then generate/save its UBL and move to the next one.",
    "hint_training": "Save reviewed examples after correcting or confirming an invoice. Correct first-try examples are useful too.",
    "hint_done": "UBL generated. Save it, and save the reviewed example if it should teach future extractions.",
    "status_start": "Ready.",
    "browse": "Browse",
    "extract": "Extract",
    "extracting": "Extracting...",
    "model_lbl": "Model:",
    "refresh": "Refresh",
    "preview_title": "Preview",
    "prev_page": "Previous",
    "next_page": "Next",
    "zoom_lbl": "Zoom:",
    "highlight_lbl": "Show text boxes",
    "tab_details": "Details",
    "tab_tax": "Tax",
    "tab_items": "Items",
    "tab_checks": "Checks",
    "tab_ubl": "UBL",
    "tab_training": "Training",
    "sections": {
        "invoice": "Invoice",
        "supplier": "Supplier",
        "buyer": "Buyer",
        "references": "References and payment",
        "totals": "Totals",
    },
    "fields": FIELDS,
    "info_tax": "VAT breakdown from the invoice.",
    "add_tax": "Add tax row",
    "del_tax": "Delete selected",
    "tax_cols": {"rate": "Rate %", "base": "Base", "amount": "VAT amount"},
    "info_items": "Invoice lines. Net incl. VAT is calculated for review only.",
    "add_item": "Add line",
    "del_item": "Delete selected",
    "item_cols": {
        "id": "ID",
        "description": "Description",
        "quantity": "Qty",
        "unit": "Unit",
        "unit_price": "Unit price",
        "discount_pct": "Discount %",
        "discount_unit": "Discount/unit",
        "net_amount": "Net",
        "net_incl_vat": "Net incl. VAT",
        "vat_rate": "VAT %",
    },
    "checks_hint": "Run internal consistency checks before generating UBL.",
    "run_checks_btn": "Run checks",
    "info_ubl": "Generated UBL XML.",
    "training_info": "Reviewed examples improve future extraction for similar suppliers.",
    "training_refresh": "Refresh",
    "training_delete": "Delete selected",
    "training_clean": "Clean bad examples",
    "save_training": "Save reviewed example",
    "run_checks": "Run checks",
    "generate_ubl": "Generate UBL",
    "save_ubl": "Save UBL as...",
    "footer": "Review, validate, generate, then save.",
    "preview_page": "Page {0} of {1}",
    "no_file": "Choose a PDF or image first.",
    "not_found": "File not found: {0}",
    "status_done": "Extraction complete.",
    "status_error": "Extraction failed: {0}",
    "ubl_gen_ok": "UBL generated.",
    "nothing_to_save": "Nothing to save yet.",
    "save_reviewed_title": "Save reviewed example",
    "save_reviewed_confirm": "Save this reviewed invoice as a training example?",
    "save_ok": "Saved",
    "save_reviewed_done": "Reviewed example saved. Total examples: {0}",
    "training_lbl": "{0} reviewed example{1}",
    "training_cleanup": "Training cleanup",
    "training_none_bad": "No bad examples found.",
    "training_confirm": "Remove {0} bad training example(s)?",
    "cpu_only": "No GPU detected",
}

STRINGS = {
    "en": BASE_STRINGS,
    "nl": {
        **BASE_STRINGS,
        "hint_start": "Begin met een PDF kiezen, controleer server/model en start daarna extractie.",
        "hint_file": "PDF-preview geladen. Sleep tekstvakken naar velden als dat nodig is, of start extractie wanneer server en model goed staan.",
        "hint_details": "Controleer factuur, leverancier, klant, referenties en totalen. Verplichte velden hebben *.",
        "hint_batch": "Selecteer een rij om een factuur te controleren, genereer/sla de UBL op en ga door naar de volgende.",
        "hint_training": "Sla gecontroleerde voorbeelden op na corrigeren of bevestigen. Ook direct correcte voorbeelden helpen.",
        "status_start": "Klaar.",
        "browse": "Bladeren",
        "extract": "Extractie",
        "extracting": "Bezig...",
        "model_lbl": "Model:",
        "refresh": "Vernieuwen",
        "preview_title": "Voorbeeld",
        "prev_page": "Vorige",
        "next_page": "Volgende",
        "tab_details": "Details",
        "tab_tax": "BTW",
        "tab_items": "Regels",
        "tab_checks": "Controles",
        "tab_training": "Training",
        "sections": {
            "invoice": "Factuur",
            "supplier": "Leverancier",
            "buyer": "Klant",
            "references": "Referenties en betaling",
            "totals": "Totalen",
        },
        "fields": FIELDS,
        "add_tax": "BTW-regel toevoegen",
        "del_tax": "Selectie verwijderen",
        "add_item": "Regel toevoegen",
        "del_item": "Selectie verwijderen",
        "run_checks_btn": "Controles uitvoeren",
        "save_training": "Gecontroleerd voorbeeld opslaan",
        "run_checks": "Controles uitvoeren",
        "generate_ubl": "UBL genereren",
        "save_ubl": "UBL opslaan als...",
        "no_file": "Kies eerst een PDF of afbeelding.",
        "status_done": "Extractie voltooid.",
        "ubl_gen_ok": "UBL gegenereerd.",
        "save_reviewed_title": "Gecontroleerd voorbeeld opslaan",
        "save_reviewed_confirm": "Deze gecontroleerde factuur opslaan als trainingsvoorbeeld?",
        "save_ok": "Opgeslagen",
        "save_reviewed_done": "Voorbeeld opgeslagen. Totaal voorbeelden: {0}",
        "training_lbl": "{0} gecontroleerde voorbeeld(en)",
        "training_cleanup": "Training opschonen",
        "training_none_bad": "Geen slechte voorbeelden gevonden.",
        "training_confirm": "{0} slechte trainingsvoorbeeld(en) verwijderen?",
        "cpu_only": "Geen GPU gevonden",
    },
}
