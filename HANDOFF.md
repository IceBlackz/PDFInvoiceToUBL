# Session Handoff

Living handoff for future AI/code sessions. Update this file incrementally: delete items that are done or obsolete, keep only current project rules and active work, and add new decisions that matter for the next session.

## Project Shape

- Goal: Windows desktop app that converts PDF/image invoices to reviewed invoice JSON and UBL-style XML.
- Supported Python: 3.12 or newer, 3.14 by default. OCR uses `rapidocr` + `onnxruntime` (the old `rapidocr-onnxruntime` package blocked 3.13+).
- Main app: `gui_qt.py` using PySide6. The old Tkinter/legacy `gui.py`, `main.py`, and `main_backup_noAI.py` were removed.
- Shared UI/schema/config: `app_config.py`.
- Current app version: keep `app_config.APP_VERSION`, `pyproject.toml`, and `RELEASE_NOTES.md` in sync.
- Text extraction, OCR, prompt, JSON parsing, GPU detection: `extractor.py`.
- The user's own company (the buyer): `my_company.py`, `my_company_dialog.py`. Applied only when the invoice shows its name, VAT or KvK number; an address alone is no proof.
- Repairs of AI mistakes: `reconcile.py`. Only change a value when the invoice text or a printed total proves it; never hide a missing line. Made-up values and the second look: `evidence.py`.
- `examples/` holds private real invoices: never commit them, or copy their contents into tests.
- AI providers, model suggestions and prices, requests: `llm_providers.py`. Update `CLOUD_MODELS` and its check date when providers release models.
- Provider settings and API keys: `llm_settings.py`, `secret_store.py`. Never write keys to the settings JSON.
- AI settings window: `ai_settings_dialog.py`.
- User data location: `app_paths.py`. Batch queue: `batch_store.py`. Set `INVOICE_AI_DATA_DIR` to test with separate data.
- UBL writer: `ubl_builder.py`, using stdlib `xml.etree.ElementTree` rather than `lxml`.
- Peppol rules: `peppol_checks.py` (kept apart so older training examples stay valid). Run `python tools/peppol_validate.py --samples` after every change to `ubl_builder.py`, and update its versions when Peppol releases new rules (spring and autumn).
- Validation helpers: `invoice_checks.py`, `validate_invoice.py`, `audit_training.py`.
- Tests: `tests/`, run with `python -m unittest discover -s tests`.
- Setup: `setup_venv.ps1` creates a Python 3.12 `.venv` and installs `requirements.txt`.

## Design Rules

- Prefer the Qt GUI path only; do not revive Tkinter.
- Keep UI practical and review-focused: dense fields, readable dark theme, clear next-step hints, copyable errors.
- Error dialogs for technical failures should be selectable/copyable.
- Model selection should favor text invoice extraction models and hide unsuitable `embed`, `embedding`, `vl`, `vision`, and `coder` models from the normal dropdown.
- The AI model currently receives text only. PDF/image content is extracted locally with `pdfplumber` and RapidOCR, then sent as text. True multimodal PDF/page-image prompting is not implemented yet.
- Cloud requests use a strict JSON schema derived from `FIELDS_SCHEMA`. Keep every field a required string: nullable fields exceed provider limits.
- Ask for consent before invoice text leaves the network.
- Do not add heavy dependencies unless they clearly improve the app.
- Keep saved reviewed examples useful: corrected examples and first-try correct examples can both be training data.
- Release notes are user-facing. Update `RELEASE_NOTES.md` for every version bump.

## Recently Finished

- Switched from Tkinter to PySide6 Qt as the active GUI.
- Removed `lxml` dependency from active app and UBL generation.
- Removed legacy GUI/app files.
- Added Claude and Gemini, provider settings window, keychain storage, persistent batch queue.
- Added copyable error dialogs for preview/extraction/server failures.
- Added model filtering and better Ollama HTTP/empty-response diagnostics.
- Restored PDF preview text boxes and drag/drop into fields/table cells.
- Added hover/drag/drop visual indicators for PDF text dragging.
- Added visible app version and release notes dialog.

## Active Work / Open Issues

- PDF text-box overlay alignment still needs real-world verification. High-DPI handling plus persistent Box X/Y calibration controls were added; re-check with `Voorbeeld_factuur_hills.pdf`.
- Improve drag selection beyond single word/line fallback: multi-word region selection would be more ergonomic for addresses and references.
- Consider true vision-model fallback later: render page images and send them to a multimodal model only when text/OCR confidence is poor. This needs a different request shape than current Ollama text `/api/generate`.
- Package/deployment guide is still rough and should be revisited after the Qt app stabilizes.

## Verification Commands

```powershell
.\.venv\Scripts\Activate.ps1
python -m unittest discover -s tests
python hardware_check.py
python gui_qt.py
```
