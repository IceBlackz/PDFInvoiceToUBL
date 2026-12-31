"""Shared configuration, labels, and form definitions for the Qt app."""

from __future__ import annotations

import re
from pathlib import Path

from amounts import normalise_amount
from app_paths import data_file, load_json, save_json


APP_DIR = Path(__file__).parent
CONFIG_FILE = data_file("config.json", ".invoice_ai_config.json")
APP_VERSION = "0.11.0"
RELEASE_NOTES_FILE = APP_DIR / "RELEASE_NOTES.md"


def load_config() -> dict:
    return load_json(CONFIG_FILE, {})


def save_config(update: dict) -> dict:
    config = load_config()
    config.update(update)
    save_json(CONFIG_FILE, config)
    return config


def sanitise_amount(raw) -> str:
    return "" if str(raw).strip() == "null" else normalise_amount(raw)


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
            ("384", "384 - Corrected invoice (Germany and Slovakia only)"),
        ],
    },
    "payment_means": {
        "tip": "Common Peppol payment means code.",
        "values": [
            ("30", "30 - Credit transfer"),
            ("58", "58 - SEPA credit transfer"),
            ("48", "48 - Bank card"),
            ("49", "49 - Direct debit"),
            ("59", "59 - SEPA direct debit"),
            ("57", "57 - Standing agreement"),
        ],
    },
    "zero_vat_reason": {
        "tip": "Only for invoices with 0% VAT: why no VAT is charged.",
        "values": [
            ("AE", "AE - Reverse charge (btw verlegd)"),
            ("K", "K - Goods to another EU country (intracommunautair)"),
            ("G", "G - Export outside the EU"),
            ("E", "E - Exempt (vrijgesteld)"),
            ("Z", "Z - Zero rate (nultarief)"),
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
            ("supplier_endpoint", None, False),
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
            ("buyer_kvk", None, False),
            ("buyer_endpoint", None, False),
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
            ("preceding_invoice_ref", None, False),
            ("payment_terms", None, False),
            ("payment_means", None, False),
            ("mandate_ref", None, False),
        ],
    ),
    (
        "totals",
        [
            ("subtotal", sanitise_amount, False),
            ("discount_amount", sanitise_amount, False),
            ("total_excl_vat", sanitise_amount, True),
            ("total_vat", sanitise_amount, True),
            ("zero_vat_reason", None, False),
            ("total_incl_vat", sanitise_amount, True),
            ("payable_amount", sanitise_amount, False),
            ("payment_discount", sanitise_amount, False),
        ],
    ),
]

FIELD_TIPS = {
    "supplier_endpoint": "Peppol address such as 0106:12345678. Leave empty to use the KvK or VAT number.",
    "buyer_endpoint": "Peppol address such as 0106:12345678. Leave empty to use the KvK or VAT number.",
    "preceding_invoice_ref": "Number of the invoice that this credit note corrects.",
    "mandate_ref": "Required for direct debit.",
}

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
    "supplier_endpoint": "Supplier Peppol ID",
    "supplier_iban": "Supplier IBAN",
    "supplier_bic": "Supplier BIC",
    "supplier_address": "Supplier address",
    "supplier_postcode": "Supplier postcode",
    "supplier_city": "Supplier city",
    "supplier_country": "Supplier country",
    "buyer_name": "Buyer name",
    "buyer_vat": "Buyer VAT",
    "buyer_kvk": "Buyer KvK",
    "buyer_endpoint": "Buyer Peppol ID",
    "buyer_ref": "Buyer reference",
    "buyer_address": "Buyer address",
    "buyer_postcode": "Buyer postcode",
    "buyer_city": "Buyer city",
    "buyer_country": "Buyer country",
    "order_ref": "Order reference",
    "delivery_ref": "Delivery reference",
    "contract_ref": "Contract reference",
    "preceding_invoice_ref": "Original invoice (credit)",
    "payment_terms": "Payment terms",
    "payment_means": "Payment means",
    "mandate_ref": "Direct debit mandate",
    "subtotal": "Subtotal",
    "discount_amount": "Invoice discount",
    "total_excl_vat": "Total excl. VAT",
    "total_vat": "Total VAT",
    "zero_vat_reason": "Reason for 0% VAT",
    "total_incl_vat": "Total incl. VAT",
    "payable_amount": "Payable amount",
    "payment_discount": "Payment discount",
}

BASE_STRINGS = {
    "hint_start": "Start by choosing a PDF, check the AI provider and model, then run extraction.",
    "hint_file": "PDF preview loaded. Drag boxed text into fields if needed, or run extraction when the AI provider and model look right.",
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
    "ai_lbl": "AI:",
    "ai_settings": "AI settings",
    "ai_title": "AI settings",
    "ai_group_cloud": "Cloud",
    "ai_group_local": "On this computer or network",
    "ai_provider": "Provider:",
    "ai_key": "API key:",
    "ai_get_key": "Get a key",
    "ai_key_env": "Using {0} from the environment",
    "ai_key_needed": "Paste your API key",
    "ai_key_optional": "Usually not needed",
    "ai_key_session": "No secure key storage is available on this computer. The API key works until you close the app.",
    "ai_model_tip": "Choose a suggested model, or type any model name your provider offers.",
    "ai_test": "Test and refresh",
    "ai_url": "Server address:",
    "ai_save": "Save",
    "ai_cancel": "Cancel",
    "ai_tier_recommended": "recommended",
    "ai_tier_best": "most capable",
    "ai_tier_balanced": "balanced",
    "ai_tier_budget": "cheapest",
    "ai_private": "Invoice text stays on this computer or your own network.",
    "ai_cloud_note": "Invoice text, and reviewed examples used as guidance, are sent to {0}. You pay the provider per invoice.",
    "ai_gemini_note": "On Gemini's free tier, Google may use what you send to improve its products. Use a paid key for real invoices.",
    "ai_cost": "{0}: ${1} in / ${2} out per million tokens, about ${3} per invoice. Prices checked December 2026.",
    "ai_loading": "Connecting to {0}...",
    "ai_enter_key": "Enter an API key to connect. The suggested models are listed already.",
    "ai_failed": "Could not connect: {0}",
    "ai_no_models": "Connected, but no suitable text model was found. With Ollama, try: ollama pull qwen3.5:4b",
    "ai_connected": "Connected. {0} suitable models available.",
    "ai_consent_title": "Send invoice to the cloud?",
    "ai_consent": "{0} runs in the cloud. The text of this invoice, and of reviewed examples used as guidance, will be sent to:\n\n{1}\n\nContinue? You will not be asked again for this provider.",
    "status_done_other": "Extraction complete for {0}.",
    "company_title": "My company",
    "company_info": "Your own company, the buyer on invoices from your suppliers. The app fills in missing details on invoices addressed to you, and no longer takes your company for the supplier.",
    "company_endpoint_hint": "Leave empty to use the KvK or VAT number",
    "company_problems": "Check these details:\n\n{0}\n\nSave anyway?",
    "company_fields": {
        "name": "Company name:",
        "vat": "VAT number:",
        "kvk": "KvK number:",
        "endpoint": "Peppol ID:",
        "address": "Address:",
        "postcode": "Postcode:",
        "city": "City:",
        "country": "Country:",
    },
}

STRINGS = {
    "en": BASE_STRINGS,
    "nl": {
        **BASE_STRINGS,
        "hint_start": "Begin met een PDF kiezen, controleer AI-aanbieder en model en start daarna extractie.",
        "hint_file": "PDF-preview geladen. Sleep tekstvakken naar velden als dat nodig is, of start extractie wanneer AI-aanbieder en model goed staan.",
        "hint_extracting": "Factuurgegevens worden uitgelezen. Controleer de velden zodra het klaar is.",
        "hint_details": "Controleer factuur, leverancier, klant, referenties en totalen. Verplichte velden hebben *.",
        "hint_tax": "Controleer per BTW-tarief één regel op de factuur.",
        "hint_items": "Controleer regeldescripties, aantallen, prijzen, kortingen en BTW-tarieven.",
        "hint_checks": "Los fouten op voordat je UBL genereert. Waarschuwingen zijn nuttige controlepunten.",
        "hint_ubl": "Genereer en sla de UBL-XML op zodra de factuurgegevens kloppen.",
        "hint_batch": "Selecteer een rij om een factuur te controleren, genereer/sla de UBL op en ga door naar de volgende.",
        "hint_training": "Sla gecontroleerde voorbeelden op na corrigeren of bevestigen. Ook direct correcte voorbeelden helpen.",
        "hint_done": "UBL gegenereerd. Sla hem op en bewaar het gecontroleerde voorbeeld als het toekomstige extracties moet trainen.",
        "status_start": "Klaar.",
        "browse": "Bladeren",
        "extract": "Extraheren",
        "extracting": "Bezig met extraheren...",
        "model_lbl": "Model:",
        "refresh": "Vernieuwen",
        "preview_title": "Voorbeeld",
        "prev_page": "Vorige",
        "next_page": "Volgende",
        "zoom_lbl": "Zoom:",
        "highlight_lbl": "Tekstvakken tonen",
        "tab_details": "Details",
        "tab_tax": "BTW",
        "tab_items": "Regels",
        "tab_checks": "Controles",
        "tab_ubl": "UBL",
        "tab_training": "Training",
        "sections": {
            "invoice": "Factuur",
            "supplier": "Leverancier",
            "buyer": "Klant",
            "references": "Referenties en betaling",
            "totals": "Totalen",
        },
        "fields": {
            "invoice_id": "Factuurnummer",
            "invoice_type_code": "Factuurtype",
            "issue_date": "Factuurdatum",
            "due_date": "Vervaldatum",
            "order_date": "Besteldatum",
            "delivery_date": "Leverdatum",
            "currency": "Valuta",
            "supplier_name": "Naam leverancier",
            "supplier_vat": "BTW-nummer leverancier",
            "supplier_kvk": "KvK-nummer leverancier",
            "supplier_endpoint": "Peppol-ID leverancier",
            "supplier_iban": "IBAN leverancier",
            "supplier_bic": "BIC leverancier",
            "supplier_address": "Adres leverancier",
            "supplier_postcode": "Postcode leverancier",
            "supplier_city": "Plaats leverancier",
            "supplier_country": "Land leverancier",
            "buyer_name": "Naam klant",
            "buyer_vat": "BTW-nummer klant",
            "buyer_kvk": "KvK-nummer klant",
            "buyer_endpoint": "Peppol-ID klant",
            "buyer_ref": "Referentie klant",
            "buyer_address": "Adres klant",
            "buyer_postcode": "Postcode klant",
            "buyer_city": "Plaats klant",
            "buyer_country": "Land klant",
            "order_ref": "Bestelreferentie",
            "delivery_ref": "Leverreferentie",
            "contract_ref": "Contractreferentie",
            "preceding_invoice_ref": "Oorspronkelijke factuur (credit)",
            "payment_terms": "Betalingsvoorwaarden",
            "payment_means": "Betaalmiddel",
            "mandate_ref": "Incassomachtiging",
            "subtotal": "Subtotaal",
            "discount_amount": "Factuurkorting",
            "total_excl_vat": "Totaal excl. BTW",
            "total_vat": "Totaal BTW",
            "zero_vat_reason": "Reden 0% BTW",
            "total_incl_vat": "Totaal incl. BTW",
            "payable_amount": "Te betalen bedrag",
            "payment_discount": "Betalingskorting",
        },
        "info_tax": "BTW-overzicht van de factuur.",
        "add_tax": "BTW-regel toevoegen",
        "del_tax": "Selectie verwijderen",
        "tax_cols": {"rate": "Tarief %", "base": "Grondslag", "amount": "BTW-bedrag"},
        "info_items": "Factuurregels. Netto incl. BTW wordt alleen voor controle berekend.",
        "add_item": "Regel toevoegen",
        "del_item": "Selectie verwijderen",
        "item_cols": {
            "id": "ID",
            "description": "Omschrijving",
            "quantity": "Aantal",
            "unit": "Eenheid",
            "unit_price": "Eenheidsprijs",
            "discount_pct": "Korting %",
            "discount_unit": "Korting/stuk",
            "net_amount": "Netto",
            "net_incl_vat": "Netto incl. BTW",
            "vat_rate": "BTW %",
        },
        "checks_hint": "Voer interne consistentiecontroles uit voordat je UBL genereert.",
        "run_checks_btn": "Controles uitvoeren",
        "info_ubl": "Gegenereerde UBL-XML.",
        "training_info": "Gecontroleerde voorbeelden verbeteren toekomstige extracties voor vergelijkbare leveranciers.",
        "training_refresh": "Vernieuwen",
        "training_delete": "Selectie verwijderen",
        "training_clean": "Slechte voorbeelden opschonen",
        "save_training": "Gecontroleerd voorbeeld opslaan",
        "run_checks": "Controles uitvoeren",
        "generate_ubl": "UBL genereren",
        "save_ubl": "UBL opslaan als...",
        "footer": "Controleer, valideer, genereer en sla daarna op.",
        "preview_page": "Pagina {0} van {1}",
        "no_file": "Kies eerst een PDF of afbeelding.",
        "not_found": "Bestand niet gevonden: {0}",
        "status_done": "Extractie voltooid.",
        "status_error": "Extractie mislukt: {0}",
        "ubl_gen_ok": "UBL gegenereerd.",
        "nothing_to_save": "Nog niets om op te slaan.",
        "save_reviewed_title": "Gecontroleerd voorbeeld opslaan",
        "save_reviewed_confirm": "Deze gecontroleerde factuur opslaan als trainingsvoorbeeld?",
        "save_ok": "Opgeslagen",
        "save_reviewed_done": "Voorbeeld opgeslagen. Totaal voorbeelden: {0}",
        "training_lbl": "{0} gecontroleerde voorbeeld(en)",
        "training_cleanup": "Training opschonen",
        "training_none_bad": "Geen slechte voorbeelden gevonden.",
        "training_confirm": "{0} slechte trainingsvoorbeeld(en) verwijderen?",
        "cpu_only": "Geen GPU gevonden",
        "ai_lbl": "AI:",
        "ai_settings": "AI-instellingen",
        "ai_title": "AI-instellingen",
        "ai_group_cloud": "Cloud",
        "ai_group_local": "Op deze computer of dit netwerk",
        "ai_provider": "Aanbieder:",
        "ai_key": "API-sleutel:",
        "ai_get_key": "Sleutel aanmaken",
        "ai_key_env": "Gebruikt {0} uit de omgeving",
        "ai_key_needed": "Plak je API-sleutel",
        "ai_key_optional": "Meestal niet nodig",
        "ai_key_session": "Deze computer heeft geen veilige opslag voor sleutels. De API-sleutel werkt tot je de app sluit.",
        "ai_model_tip": "Kies een voorgesteld model, of typ een modelnaam van je aanbieder.",
        "ai_test": "Testen en vernieuwen",
        "ai_url": "Serveradres:",
        "ai_save": "Opslaan",
        "ai_cancel": "Annuleren",
        "ai_tier_recommended": "aanbevolen",
        "ai_tier_best": "meest capabel",
        "ai_tier_balanced": "gebalanceerd",
        "ai_tier_budget": "goedkoopst",
        "ai_private": "Factuurtekst blijft op deze computer of je eigen netwerk.",
        "ai_cloud_note": "Factuurtekst, en gecontroleerde voorbeelden die als leidraad dienen, gaan naar {0}. Je betaalt de aanbieder per factuur.",
        "ai_gemini_note": "In de gratis versie van Gemini mag Google gebruiken wat je verstuurt om producten te verbeteren. Gebruik voor echte facturen een betaalde sleutel.",
        "ai_cost": "{0}: ${1} in / ${2} uit per miljoen tokens, ongeveer ${3} per factuur. Prijzen gecontroleerd in december 2026.",
        "ai_loading": "Verbinden met {0}...",
        "ai_enter_key": "Voer een API-sleutel in om te verbinden. De voorgestelde modellen staan al in de lijst.",
        "ai_failed": "Verbinden mislukt: {0}",
        "ai_no_models": "Verbonden, maar geen geschikt tekstmodel gevonden. Probeer met Ollama: ollama pull qwen3.5:4b",
        "ai_connected": "Verbonden. {0} geschikte modellen beschikbaar.",
        "ai_consent_title": "Factuur naar de cloud sturen?",
        "ai_consent": "{0} draait in de cloud. De tekst van deze factuur, en van gecontroleerde voorbeelden die als leidraad dienen, wordt verstuurd naar:\n\n{1}\n\nDoorgaan? Voor deze aanbieder wordt dit niet opnieuw gevraagd.",
        "status_done_other": "Extractie voltooid voor {0}.",
        "company_title": "Mijn bedrijf",
        "company_info": "Je eigen bedrijf, de klant op facturen van je leveranciers. De app vult ontbrekende gegevens aan op facturen aan jou, en ziet je bedrijf niet meer aan voor de leverancier.",
        "company_endpoint_hint": "Leeg laten om het KvK- of BTW-nummer te gebruiken",
        "company_problems": "Controleer deze gegevens:\n\n{0}\n\nToch opslaan?",
        "company_fields": {
            "name": "Bedrijfsnaam:",
            "vat": "BTW-nummer:",
            "kvk": "KvK-nummer:",
            "endpoint": "Peppol-ID:",
            "address": "Adres:",
            "postcode": "Postcode:",
            "city": "Plaats:",
            "country": "Land:",
        },
    },
}
