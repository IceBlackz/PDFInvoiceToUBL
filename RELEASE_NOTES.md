# Release Notes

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

