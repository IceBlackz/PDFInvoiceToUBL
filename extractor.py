"""
extractor.py  –  Invoice field extraction with a cloud or local LLM

How it works:
  1. Extract raw text from PDF or image (pdfplumber / RapidOCR)
  2. Load any saved correction examples for this supplier
  3. Build a prompt with those examples + the new invoice text
  4. Send it to the configured provider (llm_providers.py) → structured JSON
  5. The reviewed JSON is converted to UBL XML by ubl_builder.py

The 'training' is just saving correction examples to corrections.json.
"""

from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile

from app_paths import data_file, save_json
from evidence import extraction_problems, supplier_vat_from_footer
from llm_providers import normalise_llm_config, run_llm, supports_schema
from my_company import apply_my_company, prompt_hint
from reconcile import reconcile


# ── Text extraction ───────────────────────────────────────────────────────────

def _remove_leader_dots(line: str) -> str:
    """Clean lines where dot leaders run through the text: ".J..u.l. .3.1" → "Jul 31"."""
    if line.count(".") < 12 or line.count(".") * 3 < len(line.replace(" ", "")):
        return line
    line = re.sub(r"\.{4,}", "    ", line)
    return re.sub(r"(?<!\d)\.|\.(?!\d\d(?![.\d]))", "", line)


def _tidy_layout(text: str) -> str:
    """Keep columns apart, but without the full width of the page."""
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    margin = min((len(line) - len(line.lstrip()) for line in lines), default=0)
    tidy = []
    for line in lines:
        indent = (len(line) - len(line.lstrip()) - margin) // 3
        tidy.append(" " * indent + re.sub(r" {4,}", "    ", _remove_leader_dots(line.strip())))
    return "\n".join(tidy)


def extract_text_digital(pdf_path: str) -> str:
    """Selectable text with its layout, so that columns next to each other stay apart."""
    import pdfplumber
    pages = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            t = page.extract_text(layout=True, x_tolerance_ratio=0.15)
            if t and t.strip():
                pages.append(_tidy_layout(t))
    return "\n\n".join(pages)


def _text_only_in_ocr(digital_text: str, ocr_text: str) -> list[str]:
    """OCR lines whose content is not in the selectable text, such as text in a logo."""
    def compact(text: str) -> str:
        return re.sub(r"[^a-z0-9]", "", text.lower())

    known = compact(digital_text)
    words = {compact(word) for word in digital_text.split()}
    extra = []
    for line in ocr_text.splitlines():
        parts = [compact(word) for word in line.split()]
        unknown = [part for part in parts if part and part not in words]
        if len(compact(line)) > 3 and compact(line) not in known and len(unknown) * 2 > len(parts):
            extra.append(line)
    return extra


@lru_cache(maxsize=1)
def _ocr_engine():
    from rapidocr import RapidOCR

    return RapidOCR(params={"Global.log_level": "warning"})


def extract_text_ocr(image_path: str) -> str:
    """OCR for scanned PDFs and photos. RapidOCR runs on CPU and ships its models."""
    result = _ocr_engine()(image_path)
    return "\n".join(result.txts or ())


def pdf_to_images(pdf_path: str, dpi: int = 200) -> list:
    """Render each PDF page to a PIL Image using pypdfium2 (already installed)."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf_path)
    images = []
    scale = dpi / 72  # pypdfium2 uses 72 dpi base
    for page in doc:
        bitmap = page.render(scale=scale, rotation=0)
        images.append(bitmap.to_pil())
    return images


def extract_text(path: str) -> str:
    """
    Hybrid extraction: always run BOTH pdfplumber (for selectable text)
    AND OCR (for image-based text like stamps, logos, embedded images).
    Merge and deduplicate the results so nothing is missed.
    """
    suffix = Path(path).suffix.lower()

    digital_text = ""
    ocr_text     = ""

    if suffix == ".pdf":
        # Layer 1: pdfplumber for selectable text
        try:
            digital_text = extract_text_digital(path)
            print(f"  → pdfplumber extracted {len(digital_text)} chars")
        except Exception as e:
            print(f"  → pdfplumber failed: {e}")

        # Layer 2: OCR on rendered page images
        try:
            images = pdf_to_images(path, dpi=200)
            print(f"  → OCR on {len(images)} page(s)...")
            ocr_parts = []
            for img in images:
                # Write then close before passing to OCR (avoids Windows file locking)
                tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
                tmp_path = tmp.name
                tmp.close()
                try:
                    img.save(tmp_path)
                    ocr_parts.append(extract_text_ocr(tmp_path))
                finally:
                    try: os.unlink(tmp_path)
                    except OSError: pass
            ocr_text = "\n\n".join(ocr_parts)
            print(f"  → OCR extracted {len(ocr_text)} chars")
        except Exception as e:
            print(f"  → OCR failed: {e}")

        # Merge: start with digital (more accurate layout), append OCR lines
        # that contain content not already present in the digital text
        if digital_text and ocr_text:
            extra_lines = _text_only_in_ocr(digital_text, ocr_text)
            merged = digital_text
            if extra_lines:
                merged += "\n\n--- Additional text from OCR ---\n" + "\n".join(extra_lines)
                print(f"  → Merged: added {len(extra_lines)} extra lines from OCR")
            return merged
        return digital_text or ocr_text

    elif suffix in {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".webp"}:
        print("  → Image file, using OCR")
        return extract_text_ocr(path)
    else:
        raise ValueError(f"Unsupported file type: {suffix}")


# ── Correction store ──────────────────────────────────────────────────────────

CORRECTIONS_FILE = data_file("corrections.json")


def load_corrections() -> list:
    """Load all saved correction examples."""
    try:
        return json.loads(CORRECTIONS_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except json.JSONDecodeError:
        # Set a damaged file aside instead of overwriting it with the next save.
        CORRECTIONS_FILE.replace(CORRECTIONS_FILE.with_suffix(".damaged.json"))
        return []


def save_corrections(corrections: list) -> None:
    save_json(CORRECTIONS_FILE, corrections)


def save_correction(raw_text: str, extracted: dict, corrected: dict):
    """
    Save one correction example.
    'extracted' = what the AI got (may have errors)
    'corrected' = what the user fixed it to
    Also records which fields were changed.
    """
    corrections = load_corrections()

    # Detect which fields were changed
    changes = {k: v for k, v in corrected.items() if corrected.get(k) != extracted.get(k)}
    # An invoice that was right first time is a good example too, so save it as well.

    # Identify supplier so we can use their examples as priority
    supplier = corrected.get("supplier_name") or extracted.get("supplier_name") or "unknown"

    # Keep the raw text short (first 800 chars is enough for the prompt)
    text_snippet = raw_text[:800]
    fingerprint_payload = json.dumps(
        {
            "supplier": supplier,
            "text_snippet": text_snippet,
            "correct_output": corrected,
        },
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    fingerprint = sha256(fingerprint_payload.encode("utf-8")).hexdigest()

    for existing in corrections:
        if existing.get("fingerprint") == fingerprint:
            print("  Training example already exists, nothing saved.")
            return
        if (
            existing.get("supplier") == supplier
            and existing.get("text_snippet") == text_snippet
            and existing.get("correct_output") == corrected
        ):
            existing["fingerprint"] = fingerprint
            save_corrections(corrections)
            print("  Training example already exists, fingerprint added.")
            return

    entry = {
        "supplier": supplier,
        "text_snippet": text_snippet,
        "correct_output": corrected,
        "fields_corrected": list(changes.keys()),
        "fingerprint": fingerprint,
    }
    corrections.append(entry)
    save_corrections(corrections)
    print(f"  Saved correction for supplier '{supplier}' "
          f"(fields: {', '.join(changes.keys())})")
    print(f"  Total examples in store: {len(corrections)}")


COMMON_NAME_WORDS = {"nederland", "netherlands", "belgium", "holland", "group", "groep", "products", "services", "limited"}


def get_relevant_examples(raw_text: str, max_examples: int = 3) -> list:
    """
    Pick the most relevant correction examples for the current invoice.
    Strategy: prefer same supplier, then most recent.
    """
    corrections = load_corrections()
    if not corrections:
        return []

    searchable_text = raw_text.lower()  # The supplier is often only in the footer.

    # Score supplier matches across the visible header/body, then prefer recent
    # examples. Deduplicate exact old entries so repeated saves do not dominate.
    scored = []
    seen = set()
    for i, c in enumerate(corrections):
        identity = json.dumps(
            {
                "supplier": c.get("supplier"),
                "text_snippet": c.get("text_snippet"),
                "correct_output": c.get("correct_output"),
            },
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        )
        if identity in seen:
            continue
        seen.add(identity)

        score = i * 0.1  # recency
        supplier = str(c.get("supplier", "")).lower()
        if supplier and supplier in searchable_text:
            score += 2
        elif supplier and any(token in searchable_text for token in supplier.split() if len(token) >= 5 and token not in COMMON_NAME_WORDS):
            score += 0.75
        scored.append((score, c))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [c for _, c in scored[:max_examples]]



# ── GPU detection ─────────────────────────────────────────────────────────────
def _format_vram(mb):
    if not mb:
        return "?"
    if mb >= 1024:
        return f"{mb / 1024:.1f} GB ({mb:,} MB)"
    return f"{mb:,} MB"


def _vendor_from_name(name: str) -> str:
    lowered = name.lower()
    if "amd" in lowered or "radeon" in lowered:
        return "amd"
    if "nvidia" in lowered or "geforce" in lowered or "rtx" in lowered:
        return "nvidia"
    if "intel" in lowered:
        return "intel"
    return "unknown"


def _gpu_info(name, vendor, vram_mb, source, has_gpu=True) -> dict:
    return {
        "has_gpu": has_gpu,
        "gpu_name": name,
        "vendor": vendor,
        "vram": _format_vram(vram_mb),
        "vram_mb": vram_mb,
        "vram_source": source,
    }


def _parse_windows_gpu_registry_json(raw_json: str) -> list:
    """Parse display-adapter registry output, preferring 64-bit qwMemorySize."""
    if not raw_json or not raw_json.strip():
        return []

    payload = json.loads(raw_json)
    if isinstance(payload, dict):
        payload = [payload]

    gpus = []
    for item in payload:
        name = str(item.get("Name") or "")
        if "\x00" in name:
            name = name.split("\x00", 1)[0]
        name = name.replace("\ufffd", "").strip()
        matching_id = str(item.get("MatchingDeviceId") or "")

        vram_bytes = None
        source = ""
        for key, key_source in (
            ("QwMemorySize", "registry.qwMemorySize"),
            ("MemorySize", "registry.MemorySize"),
        ):
            try:
                candidate = int(item.get(key))
            except (TypeError, ValueError):
                continue
            if candidate > 0:
                vram_bytes = candidate
                source = key_source
                break

        matching_upper = matching_id.upper()
        if not name and "VEN_1002" in matching_upper:
            name = "AMD Radeon GPU"
        elif not name and "VEN_10DE" in matching_upper:
            name = "NVIDIA GPU"
        elif not name and "VEN_8086" in matching_upper:
            name = "Intel GPU"
        if not name:
            continue

        vram_mb = (vram_bytes // (1024**2)) if vram_bytes else None
        gpus.append(_gpu_info(
            name,
            _vendor_from_name(f"{name} {matching_id}"),
            vram_mb,
            source or "registry",
        ))

    return sorted(gpus, key=lambda gpu: gpu.get("vram_mb") or 0, reverse=True)


def _detect_windows_gpu_registry():
    """Detect real Windows GPU VRAM via 64-bit registry values.

    Win32_VideoController.AdapterRAM and registry MemorySize often cap at about
    4 GB on modern AMD cards. HardwareInformation.qwMemorySize is the 64-bit
    value that reports cards like the RX 9070 XT correctly.
    """
    import subprocess

    ps_cmd = r"""
$items = Get-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\Video\*\0000' -ErrorAction SilentlyContinue |
  ForEach-Object {
    $rawName = $_.'HardwareInformation.AdapterString'
    if ($rawName -is [byte[]]) {
      $name = [Text.Encoding]::Unicode.GetString($rawName).Trim([char]0)
    } else {
      $name = [string]$rawName
    }
    [PSCustomObject]@{
      Name = $name
      QwMemorySize = $_.'HardwareInformation.qwMemorySize'
      MemorySize = $_.'HardwareInformation.MemorySize'
      MatchingDeviceId = $_.MatchingDeviceId
    }
  } |
  Where-Object { $_.Name -or $_.QwMemorySize -or $_.MemorySize -or $_.MatchingDeviceId }
$items | ConvertTo-Json -Compress
"""
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
        capture_output=True,
        text=True,
        timeout=8,
    )
    if result.returncode != 0:
        return None

    try:
        gpus = _parse_windows_gpu_registry_json(result.stdout)
    except (json.JSONDecodeError, TypeError, ValueError):
        return None
    return gpus[0] if gpus else None


def detect_gpu() -> dict:
    """
    Detect the GPU, used to suggest a local model that fits its memory.
    Returns dict with keys: has_gpu, gpu_name, vendor, vram, vram_mb, vram_source.
    """
    import subprocess

    # Try nvidia-smi first
    try:
        # Query name and VRAM separately to avoid comma-in-name parsing issues
        r_name = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=5)
        r_vram = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5)
        if r_name.returncode == 0 and r_name.stdout.strip():
            name = r_name.stdout.strip().splitlines()[0].strip()
            vram_mb = r_vram.stdout.strip().splitlines()[0].strip()                       if r_vram.returncode == 0 else "?"
            try:
                vram_mb_int = int(vram_mb)
            except ValueError:
                vram_mb_int = None
            return _gpu_info(name, "nvidia", vram_mb_int, "nvidia-smi")
    except Exception:
        pass

    # Prefer Windows registry over CIM. CIM/AdapterRAM often caps modern AMD
    # cards at ~4 GB; HardwareInformation.qwMemorySize reports the real VRAM.
    try:
        registry_gpu = _detect_windows_gpu_registry()
        if registry_gpu:
            return registry_gpu
    except Exception:
        pass

    # Try AMD rocm-smi
    try:
        result = subprocess.run(
            ["rocm-smi", "--showproductname"],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0 and "GPU" in result.stdout:
            name_m = re.search(r"Card Series:\s+(.+)", result.stdout)
            name   = name_m.group(1).strip() if name_m else "AMD GPU"
            return _gpu_info(name, "amd", None, "rocm-smi")
    except Exception:
        pass

    # PowerShell CIM query — returns full 64-bit VRAM, works on Windows for any GPU vendor
    try:
        ps_cmd = (
            "Get-CimInstance Win32_VideoController | "
            "Select-Object -First 1 Name,AdapterRAM | "
            "ForEach-Object { $_.Name + '|' + $_.AdapterRAM }"
        )
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive",
             "-Command", ps_cmd],
            capture_output=True, text=True, timeout=8
        )
        if result.returncode == 0 and "|" in result.stdout:
            line = result.stdout.strip().splitlines()[0]
            parts = line.split("|", 1)
            name = parts[0].strip()
            try:
                ram_bytes = int(parts[1].strip())
                vram_mb = ram_bytes // (1024**2) if ram_bytes > 0 else None
            except (ValueError, IndexError):
                vram_mb = None
            if name:
                vendor = ("amd"    if "amd"    in name.lower() else
                          "intel"  if "intel"  in name.lower() else
                          "nvidia" if "nvidia" in name.lower() else "unknown")
                return _gpu_info(name, vendor, vram_mb, "cim.AdapterRAM")
    except Exception:
        pass

    return _gpu_info(None, None, None, None, has_gpu=False)

# ── LLM prompt builder ────────────────────────────────────────────────────────

FIELDS_SCHEMA = """
{
  "invoice_id":         "invoice number (factuurnummer), not the customer or debtor number",
  "invoice_type_code":  "PEPPOL type: 380=commercial invoice, 381=credit note",
  "issue_date":         "invoice date YYYY-MM-DD, not the start of the billing period",
  "due_date":           "payment due date YYYY-MM-DD",
  "order_date":         "date the order was placed YYYY-MM-DD (if present)",
  "delivery_date":      "actual delivery date YYYY-MM-DD (if present), not a payment date",
  "currency":           "3-letter ISO currency code e.g. EUR",
  "supplier_name":      "full legal name of the seller",
  "supplier_vat":       "seller VAT number",
  "supplier_kvk":       "seller KvK/chamber of commerce number",
  "supplier_iban":      "seller IBAN",
  "supplier_bic":       "seller BIC/SWIFT",
  "supplier_address":   "seller street + house number",
  "supplier_postcode":  "seller postal code",
  "supplier_city":      "seller city",
  "supplier_country":   "seller 2-letter ISO country code e.g. NL",
  "buyer_name":         "company name of the buyer; a contact person only if there is no company",
  "buyer_vat":          "buyer VAT number",
  "buyer_kvk":          "buyer KvK/chamber of commerce number",
  "buyer_ref":          "buyer internal reference or cost centre",
  "buyer_address":      "buyer street + house number",
  "buyer_postcode":     "buyer postal code",
  "buyer_city":         "buyer city",
  "buyer_country":      "buyer 2-letter ISO country code e.g. NL",
  "order_ref":          "purchase order or reference number",
  "delivery_ref":       "delivery note or despatch advice number",
  "contract_ref":       "contract or framework agreement number",
  "payment_terms":      "payment terms as text e.g. '30 dagen netto' or '2% 10 days net 30'",
  "preceding_invoice_ref": "credit notes only: number of the original invoice being credited",
  "payment_means":      "30=bank transfer, 58=SEPA credit transfer, 48=bank card, 49=direct debit, 59=SEPA direct debit",
  "mandate_ref":        "direct debit mandate reference (machtigingskenmerk), if present",
  "subtotal":           "sum of line amounts before invoice-level discounts, decimal",
  "discount_amount":    "total invoice-level discount, decimal (0 if none)",
  "total_excl_vat":     "total after all discounts before VAT, decimal: the amount VAT is calculated on",
  "tax_lines": [
    {
      "rate":   "VAT percentage as decimal e.g. 21.00",
      "base":   "taxable amount at this rate, decimal",
      "amount": "VAT amount at this rate, decimal"
    }
  ],
  "zero_vat_reason":    "only if 0% VAT is charged: AE=reverse charge (btw verlegd), K=intra-community supply of goods, G=export outside the EU, E=exempt (vrijgesteld), Z=zero rate",
  "total_vat":          "sum of all VAT amounts, decimal",
  "total_incl_vat":     "total including all VAT, decimal",
  "payable_amount":     "final amount payable after payment discount, decimal; 0 if the invoice is already paid (betaald)",
  "payment_discount":   "early payment discount amount if applicable, decimal",
  "line_items": [
    {
      "id":           "article/product number",
      "description":  "product description",
      "quantity":     "quantity invoiced, a number without unit",
      "unit":         "unit of measure e.g. EA, KG, L, PCE",
      "unit_price":   "price per unit before discount, excluding VAT, decimal; null if not printed, never the VAT amount",
      "discount_pct": "line discount percentage e.g. 5.00",
      "net_amount":   "line total for the whole quantity after discount, excluding VAT, decimal",
      "vat_rate":     "VAT rate for this line e.g. 21"
    }
  ]
}
"""

def _strict_schema(shape):
    """Turn the example shape above into a strict JSON schema.

    Every value is a required string, empty when unknown: nullable fields would
    exceed the union-type limit of some providers.
    """
    if isinstance(shape, dict):
        return {
            "type": "object",
            "properties": {key: _strict_schema(value) for key, value in shape.items()},
            "required": list(shape),
            "additionalProperties": False,
        }
    if isinstance(shape, list):
        return {"type": "array", "items": _strict_schema(shape[0])}
    return {"type": "string", "description": shape}


INVOICE_JSON_SCHEMA = _strict_schema(json.loads(FIELDS_SCHEMA))


def _blank_to_none(value):
    if isinstance(value, dict):
        return {key: _blank_to_none(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_blank_to_none(item) for item in value]
    return None if isinstance(value, str) and not value.strip() else value


def _example_output(output, structured: bool):
    """Write missing example values the way the prompt asks for them."""
    if not structured:
        return output
    if isinstance(output, dict):
        return {key: _example_output(value, structured) for key, value in output.items()}
    if isinstance(output, list):
        return [_example_output(value, structured) for value in output]
    return "" if output is None else output


def build_prompt(raw_text: str, structured: bool = False, company: dict | None = None) -> str:
    """
    Build the extraction prompt with any relevant correction examples
    injected as few-shot demonstrations. "structured" is for providers that
    enforce INVOICE_JSON_SCHEMA, where a missing value is an empty string.
    """
    examples = get_relevant_examples(raw_text)

    system = (
        "You are an invoice data extraction expert. "
        "Extract all fields from the invoice text below and return ONLY valid JSON. "
        "No explanation, no markdown code fences, no extra text. Just the JSON object.\n"
        f"Use {'an empty string' if structured else 'null'} for any field you cannot find. Never guess.\n"
        "For amounts: always use dot as decimal separator (e.g. 183.24).\n"
        "For dates: always use YYYY-MM-DD format.\n"
        "For tax_lines: create one entry per VAT rate found (e.g. separate entries for 9% and 21%).\n"
        "Shipping, surcharges and other costs on the invoice are line_items too.\n"
        "The supplier sends the invoice and receives the money: the IBAN, KvK number and payment details are the supplier's.\n"
        "The buyer is the addressee (factuuradres). 'Uw BTW-nummer' or 'Your VAT number' is the buyer's.\n"
        f"{prompt_hint(raw_text, company or {})}"
        "Text next to each other with wide spaces is in separate columns: do not mix addresses of different columns.\n"
        "If a later page repeats the same lines in more detail, list them only once.\n"
        "The invoice may be in Dutch, German, French, or English.\n"
        "Do NOT wrap your response in ```json``` or any other markdown.\n"
    )

    few_shot = ""
    if examples:
        few_shot = "\n\nHere are examples of correctly extracted invoices from similar suppliers:\n"
        for i, ex in enumerate(examples, 1):
            few_shot += f"\n--- Example {i} ---\n"
            few_shot += f"Invoice text snippet:\n{ex['text_snippet']}\n\n"
            few_shot += f"Correct output:\n{json.dumps(_example_output(ex['correct_output'], structured), ensure_ascii=False, indent=2)}\n"
        few_shot += "\n--- Now extract the following invoice using the same approach ---\n"

    schema_instruction = f"\nReturn a JSON object with exactly these fields:\n{FIELDS_SCHEMA}\n"
    invoice_block = f"\nInvoice text:\n{raw_text}\n\nJSON output:"

    return system + schema_instruction + few_shot + invoice_block


def build_review_prompt(prompt: str, answer: dict, problems: list[str]) -> str:
    """Ask for a corrected answer, listing what does not agree with the invoice."""
    listed = "\n".join(f"- {problem}" for problem in problems)
    return (
        f"{prompt}\n{json.dumps(answer, ensure_ascii=False)}\n\n"
        f"That answer has these problems:\n{listed}\n\n"
        "Read the invoice text again and return the complete corrected JSON object. "
        "Copy numbers exactly as printed; never calculate or invent a value.\n\nCorrected JSON output:"
    )


# ── Response parsing ──────────────────────────────────────────────────────────

def parse_llm_response(response_text: str) -> dict:
    """
    Extract JSON from LLM output, tolerating:
    - markdown fences, trailing commas, comments
    - <think>...</think> reasoning blocks (qwen3, deepseek-r1)
    - Vision model image tokens and multimodal artifacts
    - Empty or refused responses
    """
    text = response_text.strip()
    print(f"  LLM returned {len(text)} chars")

    if not text:
        raise ValueError("LLM returned empty response. Is the model running?")

    # Strip <think>...</think> reasoning blocks (qwen3, deepseek-r1, etc.)
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)

    # Well-formed JSON needs no repairs; those could damage URLs or markup in values.
    start = text.find("{")
    if start != -1:
        try:
            result, _end = json.JSONDecoder().raw_decode(text[start:])
            return result
        except json.JSONDecodeError:
            pass

    # Strip vision model artifacts: image tokens, special tokens
    text = re.sub(r"<image>|<\|image_pad\|>|<\|vision_start\|>.*?<\|vision_end\|>",
                  "", text, flags=re.DOTALL)
    text = re.sub(r"<[a-z_]+>.*?</[a-z_]+>", "", text, flags=re.DOTALL)

    # Strip markdown code fences
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"```\s*$", "", text, flags=re.MULTILINE)
    text = text.strip()

    if not text:
        raise ValueError(
            "LLM response was empty after stripping reasoning/vision tokens.\n"
            "This model may not support text-only invoice extraction.\n"
            "Try ministral-3:3b or qwen3.5:4b instead."
        )

    # Find outermost { ... } block
    brace_start = text.find('{')
    if brace_start == -1:
        raise ValueError(f"No JSON object found in LLM response:\n{text[:300]}")

    depth = 0
    brace_end = -1
    for i, ch in enumerate(text[brace_start:], brace_start):
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                brace_end = i + 1
                break

    if brace_end == -1:
        raise ValueError("JSON object not properly closed in LLM response")

    raw = text[brace_start:brace_end]

    # Fix trailing commas before } or ]
    raw = re.sub(r',\s*([}\]])', r'\1', raw)

    # Remove // line comments
    raw = re.sub(r'(?<!:)//[^\n]*', '', raw)

    # Replace Python None/True/False
    raw = re.sub(r'\bNone\b', 'null', raw)
    raw = re.sub(r'\bTrue\b', 'true', raw)
    raw = re.sub(r'\bFalse\b', 'false', raw)

    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(
            f"Could not parse LLM response as JSON: {e}\n"
            f"Raw text:\n{raw[:500]}"
        )

# ── Main extraction pipeline ──────────────────────────────────────────────────

def extract_invoice(file_path: str, llm_config: dict | None = None, company: dict | None = None) -> dict:
    """
    Full pipeline: file → text → LLM → dict. "company" is the user's own company, if known.
    Returns the extracted fields as a Python dict.
    """
    llm = normalise_llm_config(llm_config)
    structured = supports_schema(llm)

    print(f"\n[1/3] Extracting text from: {file_path}")
    raw_text = extract_text(file_path)

    if not raw_text.strip():
        raise ValueError("No text could be extracted from the file.")

    print(f"  Extracted {len(raw_text)} characters")
    print("\n[2/3] Building prompt and running LLM...")
    prompt = build_prompt(raw_text, structured, company)
    schema = INVOICE_JSON_SCHEMA if structured else None

    def ask(question: str) -> tuple[dict, list[str]]:
        answer = reconcile(_blank_to_none(parse_llm_response(run_llm(question, llm, schema))), raw_text)
        apply_my_company(answer, raw_text, company or {}, supplier_vat_from_footer(raw_text))
        return answer, extraction_problems(answer, raw_text, company)

    result, problems = ask(prompt)
    if problems:
        # One second look, with the contradictions spelled out. Keep the better answer.
        print(f"\n[3/3] Checking {len(problems)} problem(s) with a second look...")
        try:
            second, remaining = ask(build_review_prompt(prompt, result, problems))
            if len(remaining) < len(problems):
                result = second
        except (RuntimeError, ValueError) as exc:
            print(f"  Second look failed, keeping the first answer: {exc}")

    # Attach raw text so we can save it if user makes corrections
    result["_raw_text"] = raw_text

    return result
