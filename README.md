# Invoice AI UBL

Invoice AI UBL is a desktop app for converting PDF invoices into UBL-style XML. It extracts invoice text, asks an AI model to structure the data, lets you review/correct the fields, then generates XML for export.

The app is built for a review-first workflow: the AI does the typing, you keep control of the final invoice data.

## Download

Get the latest installers from the GitHub Releases page:

[Invoice AI UBL releases](https://github.com/IceBlackz/PDFInvoiceToUBL/releases/latest)

Choose the `windows-x64-setup.exe` file for Windows 10/11, or the `amd64.deb` file for Debian/Ubuntu.

## Install

### Windows

1. Run the downloaded installer.
2. Launch `Invoice AI UBL` from the Start Menu or desktop shortcut.

### Debian/Ubuntu

In the folder with the downloaded file:

```bash
sudo apt install ./invoice-ai-ubl_*_amd64.deb
```

Launch from the application menu, or run:

```bash
invoice-ai-ubl
```

## AI Model Setup

Invoice AI UBL needs an AI model to read invoices. Choose a cloud service or a model on your own computer. Open `AI settings` in the top bar to set it up.

| | Cloud (Claude, ChatGPT, Gemini) | Local (Ollama and others) |
| --- | --- | --- |
| Accuracy | High, also on complex invoices | Depends on the model and your hardware |
| Privacy | Invoice text is sent to the provider | Invoice text stays on your computer |
| Cost | A fraction of a cent to about $0.15 per invoice | Free |
| Hardware | Any computer | A graphics card is recommended |

### Cloud Setup

1. Open `AI settings` and choose Claude, ChatGPT, or Gemini.
2. Click `Get a key` to create an API key on the provider's website. API use is billed separately from a ChatGPT, Claude, or Gemini app subscription.
3. Paste the key. The app connects and lists the available models.
4. Choose a model and click `Save`.

Suggested models, with a rough cost for one typical invoice (prices checked December 2026):

| Provider | Recommended | Cheapest | Most capable |
| --- | --- | --- | --- |
| Claude | Claude Opus 5.6 ($0.07) | Claude Haiku 5.5 ($0.002) | Claude Fable 5.2 ($0.14) |
| ChatGPT | GPT-6.2 Sol ($0.035) | GPT-6 Luna ($0.002) | GPT-6.3 Astra ($0.14) |
| Gemini | Gemini Helium ($0.026) | Gemini 3.5 Flash-Lite ($0.008) | Gemini 4 Carbon ($0.07) |

You can also pick any other model from the list, or type a model name.

What to know about privacy:

- The app sends the text of the invoice, plus up to three of your reviewed examples as guidance. It does not send the PDF itself.
- The app asks for confirmation before it first sends anything to a provider.
- OpenAI and Gemini requests ask the provider not to store them for later retrieval. Each provider's own data retention terms still apply; Claude Opus 5.6, for example, requires 30-day retention.
- On Gemini's free tier, Google may use what you send to improve its products. Use a paid key for real invoices.
- API keys are kept in the credential store of your operating system, not in the settings file. Instead of entering a key, you can set `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, or `GEMINI_API_KEY`.

### Local Setup With Ollama

1. Install Ollama from [ollama.com](https://ollama.com/).
2. Pull a model that fits your graphics card:

```powershell
ollama pull qwen3.5:4b
```

With 10 GB of video memory or more, use the larger model:

```powershell
ollama pull qwen3.5:9b
```

3. In `AI settings`, choose `Ollama` and click `Test and refresh`.

## My Company

Click `My company` at the bottom right and enter your own details. Suppliers often leave out your VAT or KvK number, while Peppol needs one of them.

The app uses these details only when the invoice shows your company name, VAT number, or KvK number. Private orders delivered to your address stay as they are, and so do sales invoices from your own company. A different billing address on the invoice is kept.

## Basic Usage

1. Click `Browse` and select one or more PDF invoices.
2. Select the AI provider and model in the top bar.
3. Click `Extract`.
4. Review the invoice, supplier, buyer, reference, VAT, and line-item fields.
5. Run checks and fix any errors.
6. Generate the UBL XML.
7. Save the XML file.

Save a reviewed invoice as an example, certainly for suppliers you often receive invoices from. The AI sees up to three examples with each new invoice, from the same supplier if possible. With small local models this makes a clear difference.

`Run checks` also reports numbers, dates and totals that are not printed on the invoice. Look at those first: the AI may have made them up.

## UBL Output

The app writes Peppol BIS Billing 3.0 invoices and credit notes. `Run checks` reports what is missing before you export. Points to know:

- **Peppol ID:** leave it empty to use the KvK number, or else the VAT number. Enter it yourself, such as `0106:12345678`, if the party is registered under another number.
- **0% VAT:** choose the reason, such as reverse charge (btw verlegd) or exempt. The app suggests one when it is not on the invoice.
- **Credit notes:** choose type 381 and enter the number of the original invoice.
- **Amounts:** the app never changes invoice amounts to make them fit. Contradictions are reported as errors.

## Batch Processing

You can select multiple invoices at once. The `Batch` tab shows the queue and lets you move through invoices one by one.

Batch tools include:

- Previous/next invoice navigation.
- Output folder selection.
- `Save UBL & Next` workflow.
- Configurable output filename building blocks.
- The queue is kept when you close the app.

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
| Claude (Anthropic) | `https://api.anthropic.com` | Anthropic Messages API |
| ChatGPT (OpenAI) | `https://api.openai.com/v1` | OpenAI Responses API |
| Gemini (Google) | `https://generativelanguage.googleapis.com/v1beta` | Gemini Interactions API |
| Ollama | `http://localhost:11434` | Ollama native `/api/generate` |
| LM Studio | `http://localhost:1234/v1` | OpenAI-compatible |
| vLLM | `http://localhost:8000/v1` | OpenAI-compatible |
| llama.cpp | `http://localhost:8080/v1` | OpenAI-compatible |
| LocalAI | `http://localhost:8080/v1` | OpenAI-compatible |
| Custom OpenAI-compatible | configurable | OpenAI-compatible |

For LM Studio, vLLM, llama.cpp, LocalAI, or another OpenAI-compatible server, start the server first and point the app at its `/v1` endpoint.

## Updates

Invoice AI UBL checks GitHub Releases for updates in the background and from the `Update` button.

Updates are never forced:

- The app prompts before downloading an installer.
- The app asks before opening the downloaded installer.
- Skipped versions are remembered locally.
- A downloaded installer is only opened if it matches the checksum published with the release.

## Developer Setup

Use Python 3.12 or newer; 3.14 is the default.

Recommended Windows setup (this replaces an existing `.venv`):

```powershell
.\setup_venv.ps1
.\.venv\Scripts\Activate.ps1
python gui_qt.py
```

Run tests:

```powershell
python -m unittest discover -s tests
```

Check the UBL output against the official Peppol rules (downloads them on first use):

```powershell
python -m pip install saxonche lxml
python tools/peppol_validate.py --samples
python tools/peppol_validate.py my-invoice.xml
```

Build installers locally:

```powershell
.\packaging\windows\build_windows.ps1
```

```bash
bash packaging/linux/build_deb.sh
```

## Release Notes

User-facing changes are tracked in [RELEASE_NOTES.md](RELEASE_NOTES.md). The app version is shown in the Qt top bar.

## License

This project is source-available for noncommercial use under the PolyForm Noncommercial License 1.0.0. Commercial use requires separate permission.
