# Invoice AI UBL

Invoice AI UBL is a desktop app for converting PDF invoices into UBL-style XML. It extracts invoice text, asks an AI model to structure the data, lets you review/correct the fields, then generates XML for export.

The app is built for a review-first workflow: the AI does the typing, you keep control of the final invoice data.

## Download

Get the latest installers from the GitHub Releases page:

[Invoice AI UBL releases](https://github.com/IceBlackz/PDFInvoiceToUBL/releases/latest)

Current v0.10.0 downloads:

- Windows 10/11: [InvoiceAI-0.10.0-windows-x64-setup.exe](https://github.com/IceBlackz/PDFInvoiceToUBL/releases/download/v0.10.0/InvoiceAI-0.10.0-windows-x64-setup.exe)
- Debian/Ubuntu: [invoice-ai-ubl_0.10.0_amd64.deb](https://github.com/IceBlackz/PDFInvoiceToUBL/releases/download/v0.10.0/invoice-ai-ubl_0.10.0_amd64.deb)

## Install

### Windows

1. Download `InvoiceAI-0.10.0-windows-x64-setup.exe`.
2. Run the installer.
3. Launch `Invoice AI UBL` from the Start Menu or desktop shortcut.

### Debian/Ubuntu

Download the `.deb`, then install it:

```bash
sudo apt install ./invoice-ai-ubl_0.10.0_amd64.deb
```

Launch from the application menu, or run:

```bash
invoice-ai-ubl
```

## AI Model Setup

Invoice AI UBL needs an AI backend. For private/offline use, install a local model server such as Ollama. Hosted OpenAI API is also supported, but invoice text is sent to OpenAI when that provider is selected.

### Recommended Local Setup With Ollama

1. Install Ollama from [ollama.com](https://ollama.com/).
2. Pull a model:

```powershell
ollama pull qwen3.5:0.8b
```

On a stronger machine, especially with a 16 GB GPU, you can try:

```powershell
ollama pull qwen3.5:4b
```

3. In Invoice AI UBL, choose `Ollama` as the server.
4. Click `Refresh` to load available models.
5. Click `Test` to verify the connection.

## Basic Usage

1. Click `Browse` and select one or more PDF invoices.
2. Select the AI provider and model in the top bar.
3. Click `Extract`.
4. Review the invoice, supplier, buyer, reference, VAT, and line-item fields.
5. Run checks and fix any errors.
6. Generate the UBL XML.
7. Save the XML file.

Corrections can be saved as reviewed examples. These examples help future extractions for similar suppliers.

## Batch Processing

You can select multiple invoices at once. The `Batch` tab shows the queue and lets you move through invoices one by one.

Batch tools include:

- Previous/next invoice navigation.
- Output folder selection.
- `Save UBL & Next` workflow.
- Configurable output filename building blocks.

The default output filename pattern is:

```text
invoice_number_supplier_name_invoice_date_internal_invoice_number_internal_invoice_reference
```

Missing values are skipped automatically.

## Output Filename Blocks

The Batch tab lets you choose which fields are used for saved XML filenames:

- Invoice number
- Supplier name
- Invoice date
- Internal invoice number
- Internal invoice reference
- Source filename

Unsafe filename characters are cleaned automatically.

## AI Provider Options

| Provider | Default URL | API style |
| --- | --- | --- |
| Ollama | `http://localhost:11434` | Ollama native `/api/generate` |
| OpenAI API | `https://api.openai.com/v1` | OpenAI Responses API |
| LM Studio | `http://localhost:1234/v1` | OpenAI-compatible |
| vLLM | `http://localhost:8000/v1` | OpenAI-compatible |
| llama.cpp | `http://localhost:8080/v1` | OpenAI-compatible |
| LocalAI | `http://localhost:8080/v1` | OpenAI-compatible |
| Custom OpenAI-compatible | configurable | OpenAI-compatible |

For OpenAI API, enter an API key in the top bar or set `OPENAI_API_KEY`.

For LM Studio, vLLM, llama.cpp, LocalAI, or another OpenAI-compatible server, start the server first and point the app at its `/v1` endpoint.

## Updates

Invoice AI UBL checks GitHub Releases for updates in the background and from the `Update` button.

Updates are never forced:

- The app prompts before downloading an installer.
- The app asks before opening the downloaded installer.
- Skipped versions are remembered locally.

## Developer Setup

Use Python 3.12. The OCR dependency currently supports Python `<3.13`, so Python 3.14 is not a good default for development yet.

Recommended Windows setup:

```powershell
.\setup_venv.ps1 -PythonVersion 3.12
.\.venv\Scripts\Activate.ps1
python gui_qt.py
```

Run tests:

```powershell
python -m unittest discover -s tests
```

Build installers locally:

```powershell
.\packaging\windows\build_windows.ps1
```

```bash
PYTHON=python3.12 bash packaging/linux/build_deb.sh
```

## Release Notes

User-facing changes are tracked in [RELEASE_NOTES.md](RELEASE_NOTES.md). The app version is shown in the Qt top bar.

## License

This project is source-available for noncommercial use under the PolyForm Noncommercial License 1.0.0. Commercial use requires separate permission.
