# Invoice AI UBL

Offline Windows tool for converting PDF invoices into UBL-style XML. The current pipeline is:

1. Extract text from the PDF with `pdfplumber`.
2. Render pages and OCR them with RapidOCR when useful.
3. Ask a local LLM server for structured invoice JSON.
4. Let the user review/correct fields in the GUI or CLI.
5. Save corrected examples for future few-shot extraction.
6. Generate UBL XML.

The Qt app also supports batch review: select multiple invoices at once, process them one by one in the same review interface, and save UBL files with configurable output-name building blocks. The default output pattern is:

```text
invoicenr_suppliername_dateofinvoice_internalinvoicenr_internalinvoiceref
```

Missing values are automatically skipped.

## Python version

Use Python 3.12 for this project. The OCR package `rapidocr-onnxruntime` currently supports Python `<3.13`, so Python 3.14 is not the right default for this app yet. If you created a Python 3.14 `.venv`, recreate it with Python 3.12.

Recommended Windows PowerShell setup:

```powershell
cd C:\Users\Falco\OneDrive\Projecten\Invoice_naar_UBL\VScode_Invoice_OCR_UBL
.\setup_venv.ps1
```

If you want to be explicit about the version:

```powershell
.\setup_venv.ps1 -PythonVersion 3.12
```

If `py -3.12` is not found, install Python 3.12 from python.org and make sure the Python Launcher is enabled.

## Ollama

Install Ollama for Windows and pull a local model:

```powershell
ollama pull qwen3.5:0.8b
```

On a 16 GB GPU you can also try a stronger 4B model:

```powershell
ollama pull qwen3.5:4b
```

Then run the GUI:

```powershell
.\.venv\Scripts\Activate.ps1
python gui_qt.py
```

Check GPU VRAM detection and model fit:

```powershell
python hardware_check.py
```

## LLM server options

The Qt GUI can connect to multiple local/server backends from the top bar:

| Provider | Default URL | API style |
| --- | --- | --- |
| OpenAI API | `https://api.openai.com/v1` | OpenAI Responses API |
| Ollama | `http://localhost:11434` | Ollama native `/api/generate` |
| LM Studio | `http://localhost:1234/v1` | OpenAI-compatible |
| vLLM | `http://localhost:8000/v1` | OpenAI-compatible |
| llama.cpp | `http://localhost:8080/v1` | OpenAI-compatible |
| LocalAI | `http://localhost:8080/v1` | OpenAI-compatible |
| Custom OpenAI-compatible | configurable | OpenAI-compatible |

Use `Refresh` to load models from the selected server and `Test` to verify the connection. For OpenAI API, enter an API key in the top bar or set `OPENAI_API_KEY`; invoice text is sent to OpenAI when this provider is selected. For LM Studio, start the local server in LM Studio first. For vLLM/llama.cpp/LocalAI, start their OpenAI-compatible server and point the URL field at its `/v1` endpoint.

## Validation and tests

Run the lightweight regression tests:

```powershell
python -m unittest discover -s tests
```

Run internal checks on an extracted/corrected JSON file:

```powershell
python validate_invoice.py path\to\invoice_data.json
```

Audit the saved correction examples:

```powershell
python audit_training.py
```

These checks are not a replacement for official Peppol Schematron validation, but they catch common issues before export: missing party fields, bad dates, line/tax total mismatches, and missing buyer/order references.

## Release notes

The app version is shown in the Qt top bar. User-facing changes are tracked in `RELEASE_NOTES.md`; update it whenever the app version changes.

## Installers and updates

Release builds are produced from GitHub tags:

```powershell
git tag v0.10.0
git push origin v0.10.0
```

The `Build Installers` GitHub Actions workflow attaches these assets to the GitHub Release:

- `InvoiceAI-0.10.0-windows-x64-setup.exe`
- `invoice-ai-ubl_0.10.0_amd64.deb`

The Qt app checks `IceBlackz/PDFInvoiceToUBL` GitHub Releases in the background and from the `Update` button. It only downloads/opens an installer after the user confirms, and skipped versions are remembered locally.

Local build commands:

```powershell
.\packaging\windows\build_windows.ps1
```

```bash
PYTHON=python3.12 bash packaging/linux/build_deb.sh
```

## License

This project is source-available for noncommercial use under the PolyForm Noncommercial License 1.0.0. Commercial use requires separate permission.
