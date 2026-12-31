# Release Notes

## 0.12.0 - My Company

### Added

- My company: enter your own details once. On invoices addressed to you, the app fills in the missing VAT and KvK number, corrects the buyer name, and no longer takes your company for the supplier.

### Fixed

- A summary per product group could be added as extra invoice lines.
- The total including VAT could be taken for the total excluding VAT.
- VAT rows that contradicted the printed totals are corrected when the invoice shows the right amounts.
- The KvK number is also recognised when it is printed as a trade register number (Handelsregister).

## 0.11.0 - Cloud AI

### Added

- Claude (Anthropic) and Gemini (Google) as AI providers, next to an updated ChatGPT (OpenAI).
- AI settings window: provider, API key, connection test, and suggested models with an estimated cost per invoice.
- Confirmation before invoice text is first sent to a cloud provider.
- The batch queue is kept when the app closes.
- Downloaded updates are checked against a published checksum.
- Complete Dutch translation of the main screens.
- Credit notes are exported as real UBL credit notes, with a reference to the original invoice.
- New fields: buyer KvK number, Peppol IDs, reason for 0% VAT, original invoice, and direct debit mandate.
- Checks for the Peppol and Dutch rules before export.
- A check that numbers, dates and totals are really printed on the invoice, to catch values the AI made up.
- A second look: when amounts do not add up or values are not on the invoice, the AI corrects its answer once.

### Changed

- Invoice text keeps its columns, so addresses and numbers next to each other are no longer mixed up.
- Contradictions are repaired when the invoice itself proves the right value, such as line totals that include VAT.
- Reviewed examples are also saved when the AI was right first time, and the supplier is recognised by its footer.
- A missing buyer reference is a warning instead of an error.
- API keys are stored in the operating system's credential store. A key in the old settings file is moved there.
- Settings and reviewed examples are stored in your user profile, so installed versions keep them between sessions.
- Newer text recognition (OCR) models.
- Better suggestions for local models: the app no longer suggests a tiny model when a larger one fits.
- The window stays responsive while it connects to a server.

### Fixed

- Exported UBL now passes the official Peppol BIS Billing 3.0 validation (rules version 3.1.0, mandatory from 22 February 2027). Earlier versions produced files that did not.
- Line discounts were counted twice in the UBL.
- Amounts such as "1,234.56" and "€ -12,50" were read incorrectly.
- Long invoices were cut off.
- Editing a field after generating UBL could save the old XML.
- Switching invoices during extraction could put the result on the wrong invoice.
- Large pages in the preview could not be scrolled.
- Scrolling the form with the mouse wheel could change a dropdown value.
- Line discounts were rounded too coarsely on high prices.
- Line amounts from the invoice were overwritten by a calculation. They are now kept, and a mismatch is reported in Checks.

## 0.10.0 - Installers And Updates

Released during development.

### Added

- GitHub Releases updater check in the Qt app, with a manual Update button and background polling.
- User-confirmed installer download/open flow for Windows `.exe` and Debian/Ubuntu `.deb` assets.
- Skip-version memory so dismissed updates do not keep interrupting the user.
- First-class OpenAI API provider using the Responses API, with `OPENAI_API_KEY` fallback.
- Batch invoice selection/review tab with previous/next navigation and save-and-next workflow.
- Configurable UBL output filenames built from invoice number, supplier, invoice date, buyer reference, order reference, or source filename.
- PyInstaller build spec shared by Windows and Linux packaging.
- Windows Inno Setup installer script and Debian package build script.
- GitHub Actions workflow to build and publish release installer assets from version tags.

## 0.9.0 - Qt Review Workflow

Released during development.

### Added

- New PySide6/Qt interface as the main app.
- Configurable LLM server options: Ollama, LM Studio, vLLM, llama.cpp, LocalAI, and custom OpenAI-compatible servers.
- GPU/VRAM detection and model recommendation support, including AMD 64-bit VRAM detection.
- Copyable error dialogs for technical failures.
- PDF preview text boxes with drag/drop into fields and table cells.
- Training example review tools, including cleanup for bad examples.
- Internal invoice-data checks before UBL generation.

### Changed

- Python 3.12 is now the supported default because RapidOCR currently requires Python `<3.13`.
- Model selection hides embedding, vision, and coder models from the normal invoice-extraction list.
- UBL generation no longer depends on `lxml`; it uses Python's standard XML library.
- The old Tkinter/legacy app files were removed.

### Known Issues

- PDF text-box overlay alignment may need per-display/PDF calibration. Use the Box X/Y controls in the preview panel.
- The AI model receives extracted text only; true multimodal page-image prompting is not implemented yet.

## 0.8.0 - Validation And UBL Cleanup

### Added

- Invoice validation helpers and regression tests.
- Training-data audit tooling.
- Improved UBL totals, tax lines, addresses, references, and line discounts.
