# Session Handoff

Living handoff for future AI/code sessions. Update this file incrementally: delete items that are done or obsolete, keep only current project rules and active work, and add new decisions that matter for the next session.

## Project Shape

- Goal: Windows desktop app that converts PDF/image invoices to reviewed invoice JSON and UBL-style XML.
- Supported Python: 3.12 only for now. `rapidocr-onnxruntime` requires Python `<3.13`; do not move back to 3.14 unless OCR dependencies change.
- Main app: `gui_qt.py` using PySide6. The old Tkinter/legacy `gui.py`, `main.py`, and `main_backup_noAI.py` were removed.
- Shared UI/schema/config: `app_config.py`.
- Current app version: keep `app_config.APP_VERSION`, `pyproject.toml`, and `RELEASE_NOTES.md` in sync.
- Extraction/LLM/OCR/GPU: `extractor.py`.
- UBL writer: `ubl_builder.py`, using stdlib `xml.etree.ElementTree` rather than `lxml`.
- Validation helpers: `invoice_checks.py`, `validate_invoice.py`, `audit_training.py`.
- Tests: `tests/`, run with `python -m unittest discover -s tests`.
- Setup: `setup_venv.ps1` creates a Python 3.12 `.venv` and installs `requirements.txt`.

## Design Rules

- Prefer the Qt GUI path only; do not revive Tkinter.
- Keep UI practical and review-focused: dense fields, readable dark theme, clear next-step hints, copyable errors.
- Error dialogs for technical failures should be selectable/copyable.
- Model selection should favor text invoice extraction models and hide unsuitable `embed`, `embedding`, `vl`, `vision`, and `coder` models from the normal dropdown.
- The AI model currently receives text only. PDF/image content is extracted locally with `pdfplumber` and RapidOCR, then sent as text. True multimodal PDF/page-image prompting is not implemented yet.
- OCR default is RapidOCR on Python 3.12. EasyOCR is optional only, not a default dependency.
- Do not add heavy dependencies unless they clearly improve the app.
- Keep saved reviewed examples useful: corrected examples and first-try correct examples can both be training data.
- Release notes are user-facing. Update `RELEASE_NOTES.md` for every version bump.

## Recently Finished

- Switched from Tkinter to PySide6 Qt as the active GUI.
- Fixed AMD VRAM detection; RX 9070 XT now reports about 16 GB via registry `qwMemorySize`.
- Reverted project default to Python 3.12 after `rapidocr-onnxruntime` blocked Python 3.14 clean installs.
- Removed `lxml` dependency from active app and UBL generation.
- Removed legacy GUI/app files.
- Added configurable LLM providers: Ollama, LM Studio, vLLM, llama.cpp, LocalAI, and custom OpenAI-compatible.
- Added copyable error dialogs for preview/extraction/server failures.
- Added model filtering and better Ollama HTTP/empty-response diagnostics.
- Restored PDF preview text boxes and drag/drop into fields/table cells.
- Added hover/drag/drop visual indicators for PDF text dragging.
- Added visible app version and release notes dialog.

## Active Work / Open Issues

- PDF text-box overlay alignment still needs real-world verification. High-DPI handling plus persistent Box X/Y calibration controls were added; re-check with `Voorbeeld_factuur_hills.pdf`.
- Improve drag selection beyond single word/line fallback: multi-word region selection would be more ergonomic for addresses and references.
- Consider true vision-model fallback later: render page images and send them to a multimodal model only when text/OCR confidence is poor. This needs a different request shape than current Ollama text `/api/generate`.
- Improve model recommendations for installed text models. Current suggested model can still be too small; stronger defaults for 16 GB VRAM should prefer `qwen2.5:7b`, `qwen3:8b`, `qwen3.5:9b`, or similar text models.
- Package/deployment guide is still rough and should be revisited after the Qt app stabilizes.

## Verification Commands

```powershell
cd C:\Users\Falco\OneDrive\Projecten\Invoice_naar_UBL\VScode_Invoice_OCR_UBL
.\.venv\Scripts\Activate.ps1
python -m unittest discover -s tests
python hardware_check.py
python gui_qt.py
```
