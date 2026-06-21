"""
extractor.py  –  Invoice field extraction using a local LLM

How it works:
  1. Extract raw text from PDF or image (pdfplumber / RapidOCR)
  2. Load any saved correction examples for this supplier
  3. Build a prompt with those examples + the new invoice text
  4. Send to local LLM (llama-cpp-python) → get structured JSON back
  5. Convert JSON → UBL XML

The 'training' is just saving correction examples to corrections.json.
No GPU, no cloud, no retraining ever needed.
"""

import json
import os
import re
import sys
from pathlib import Path
from datetime import date
from hashlib import sha256
from urllib.parse import urljoin

DEFAULT_MODEL = "ministral-3:3b"

# ── Input sanitisation helpers ────────────────────────────────────────────────

def normalise_date(raw) -> str:
    """Convert any common date format to YYYY-MM-DD."""
    import re
    if not raw or str(raw).strip() in ("", "null"):
        return ""
    s = str(raw).strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        return s
    m = re.match(r"^(\d{1,2})[./\-](\d{1,2})[./\-](\d{4})$", s)
    if m:
        d, mo, y = m.groups()
        return f"{y}-{mo.zfill(2)}-{d.zfill(2)}"
    m = re.match(r"^(\d{1,2})[./\-](\d{1,2})[./\-](\d{2})$", s)
    if m:
        d, mo, y = m.groups()
        return f"20{y}-{mo.zfill(2)}-{d.zfill(2)}"
    return s


def sanitise_amount(raw) -> str:
    """Strip %, currency symbols; normalise decimal separator."""
    import re
    if not raw or str(raw).strip() in ("", "null"):
        return ""
    s = str(raw).strip()
    s = re.sub(r"[€$£%\s]", "", s)
    if re.search(r",\d{2}$", s):
        s = s.replace(".", "").replace(",", ".")
    s = re.sub(r"[^\d.]", "", s)
    return s


def sanitise_pct(raw) -> str:
    """Extract percentage from '5.00-%' → '5.00'."""
    import re
    if not raw or str(raw).strip() in ("", "null"):
        return ""
    s = re.sub(r"[^0-9.,]", "", str(raw))
    return s.replace(",", ".")


# ── Text extraction ───────────────────────────────────────────────────────────

def extract_text_digital(pdf_path: str) -> str:
    """Fast extraction for PDFs with selectable text."""
    import pdfplumber
    pages = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            t = page.extract_text()
            if t:
                pages.append(t)
    return "\n\n".join(pages)


def extract_text_ocr(image_path: str) -> str:
    """
    OCR for scanned PDFs and photos.
    Uses RapidOCR – lightweight (~10 MB), runs on CPU, works on Android.
    Install: pip install rapidocr-onnxruntime
    """
    try:
        from rapidocr_onnxruntime import RapidOCR
        ocr = RapidOCR()
        result, _ = ocr(image_path)
        if result:
            return "\n".join([line[1] for line in result])
        return ""
    except ImportError:
        # Fallback to EasyOCR if RapidOCR not installed
        import easyocr
        reader = easyocr.Reader(["nl", "en"], gpu=False)
        return "\n".join(reader.readtext(image_path, detail=0, paragraph=True))


def pdf_to_images(pdf_path: str, dpi: int = 200) -> list:
    """Render each PDF page to a PIL Image using pypdfium2 (already installed)."""
    import pypdfium2 as pdfium
    from PIL import Image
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
            import pdfplumber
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
                import tempfile, os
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
            digital_lines = set(l.strip() for l in digital_text.splitlines() if l.strip())
            extra_lines = [
                l for l in ocr_text.splitlines()
                if l.strip() and l.strip() not in digital_lines
                and len(l.strip()) > 3  # skip tiny fragments
            ]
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

CORRECTIONS_FILE = Path(__file__).parent / "corrections.json"

def load_corrections() -> list:
    """Load all saved correction examples."""
    if CORRECTIONS_FILE.exists():
        return json.loads(CORRECTIONS_FILE.read_text(encoding="utf-8"))
    return []


def save_correction(raw_text: str, extracted: dict, corrected: dict):
    """
    Save one correction example.
    'extracted' = what the AI got (may have errors)
    'corrected' = what the user fixed it to
    Only saves fields that were actually changed.
    """
    corrections = load_corrections()

    # Detect which fields were changed
    changes = {k: v for k, v in corrected.items() if corrected.get(k) != extracted.get(k)}
    if not changes:
        print("  No changes detected, nothing saved.")
        return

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
            CORRECTIONS_FILE.write_text(
                json.dumps(corrections, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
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
    CORRECTIONS_FILE.write_text(
        json.dumps(corrections, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    print(f"  Saved correction for supplier '{supplier}' "
          f"(fields: {', '.join(changes.keys())})")
    print(f"  Total examples in store: {len(corrections)}")


def get_relevant_examples(raw_text: str, max_examples: int = 3) -> list:
    """
    Pick the most relevant correction examples for the current invoice.
    Strategy: prefer same supplier, then most recent.
    """
    corrections = load_corrections()
    if not corrections:
        return []

    searchable_text = raw_text[:2000].lower()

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
        elif supplier and any(token in searchable_text for token in supplier.split() if len(token) >= 5):
            score += 0.75
        scored.append((score, c))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [c for _, c in scored[:max_examples]]



# ── GPU detection ─────────────────────────────────────────────────────────────
MODEL_RECOMMENDATIONS = [
    (14000, ("qwen3.5:9b", "qwen3:14b", "qwen2.5:14b", "qwen2.5:7b", "qwen3:8b", "qwen2:7b", "mistral:7b", "ministral-3:3b")),
    (10000, ("qwen3.5:9b", "qwen3:8b", "qwen2.5:7b", "qwen2:7b", "mistral:7b", "ministral-3:3b")),
    (6000, ("ministral-3:3b", "qwen2.5:3b", "qwen3:4b", "qwen2:3b", "mistral:7b")),
    (0, ("qwen2.5:0.5b", "qwen3:0.6b", "qwen2:0.5b", "ministral-3:3b")),
]

MODEL_EXCLUDE_PATTERNS = ("embed", "embedding", "vl", "vision", "coder")

LLM_PROVIDER_PRESETS = {
    "openai": {
        "label": "OpenAI API",
        "base_url": "https://api.openai.com/v1",
        "api_kind": "openai_responses",
        "api_key": "",
        "api_key_env": "OPENAI_API_KEY",
        "default_model": "gpt-5.4-mini",
    },
    "ollama": {
        "label": "Ollama",
        "base_url": "http://localhost:11434",
        "api_kind": "ollama",
        "api_key": "",
    },
    "lm_studio": {
        "label": "LM Studio",
        "base_url": "http://localhost:1234/v1",
        "api_kind": "openai_compat",
        "api_key": "lm-studio",
    },
    "vllm": {
        "label": "vLLM",
        "base_url": "http://localhost:8000/v1",
        "api_kind": "openai_compat",
        "api_key": "",
    },
    "llama_cpp": {
        "label": "llama.cpp",
        "base_url": "http://localhost:8080/v1",
        "api_kind": "openai_compat",
        "api_key": "",
    },
    "localai": {
        "label": "LocalAI",
        "base_url": "http://localhost:8080/v1",
        "api_kind": "openai_compat",
        "api_key": "",
    },
    "custom_openai": {
        "label": "Custom OpenAI-compatible",
        "base_url": "http://localhost:8000/v1",
        "api_kind": "openai_compat",
        "api_key": "",
    },
}
DEFAULT_LLM_PROVIDER = "ollama"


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


def _normalise_model_name(name: str) -> str:
    return re.sub(r"\s+", "", str(name or "").lower())


def _is_invoice_text_model(name: str) -> bool:
    model = _normalise_model_name(name)
    return not any(pattern in model for pattern in MODEL_EXCLUDE_PATTERNS)


def filter_invoice_text_models(models: list[str]) -> list[str]:
    """Return models suitable for text-only invoice extraction."""
    return [model for model in models if _is_invoice_text_model(model)]


def recommend_model(models: list[str], vram_mb) -> str | None:
    """Pick the best installed text model for the available VRAM."""
    if not models:
        return None

    text_models = filter_invoice_text_models(models)
    if not text_models:
        return None

    normalised = [(_normalise_model_name(model), model) for model in text_models]
    vram = int(vram_mb or 0)
    for minimum_mb, preferred_patterns in MODEL_RECOMMENDATIONS:
        if vram < minimum_mb:
            continue
        for pattern in preferred_patterns:
            pattern_norm = _normalise_model_name(pattern)
            for model_norm, original in normalised:
                if pattern_norm in model_norm:
                    return original
    return text_models[0]


def _gpu_info(name, vendor, vram_mb, source, has_gpu=True) -> dict:
    return {
        "has_gpu": has_gpu,
        "gpu_name": name,
        "vendor": vendor,
        "vram": _format_vram(vram_mb),
        "vram_mb": vram_mb,
        "vram_source": source,
        "num_layers": 999 if has_gpu else 0,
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
    Detect available GPU and return info for Ollama num_gpu setting.
    Returns dict with keys: has_gpu, gpu_name, vendor, vram, vram_mb,
    vram_source, num_layers.
    """
    import subprocess, re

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
    except (FileNotFoundError, Exception):
        pass

    # Prefer Windows registry over CIM. CIM/AdapterRAM often caps modern AMD
    # cards at ~4 GB; HardwareInformation.qwMemorySize reports the real VRAM.
    try:
        registry_gpu = _detect_windows_gpu_registry()
        if registry_gpu:
            return registry_gpu
    except (FileNotFoundError, Exception):
        pass

    # Try AMD rocm-smi
    try:
        result = subprocess.run(
            ["rocm-smi", "--showproductname"],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0 and "GPU" in result.stdout:
            import re as _re
            name_m = _re.search(r"Card Series:\s+(.+)", result.stdout)
            name   = name_m.group(1).strip() if name_m else "AMD GPU"
            return _gpu_info(name, "amd", None, "rocm-smi")
    except (FileNotFoundError, Exception):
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
    except (FileNotFoundError, Exception):
        pass

    return _gpu_info(None, None, None, None, has_gpu=False)

# ── LLM prompt builder ────────────────────────────────────────────────────────

FIELDS_SCHEMA = """
{
  "invoice_id":         "invoice number",
  "invoice_type_code":  "PEPPOL type: 380=commercial invoice, 381=credit note, 384=corrected invoice",
  "issue_date":         "issue date YYYY-MM-DD",
  "due_date":           "payment due date YYYY-MM-DD",
  "order_date":         "date the order was placed YYYY-MM-DD (if present)",
  "delivery_date":      "actual delivery date YYYY-MM-DD (if present)",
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
  "buyer_name":         "full name of the buyer",
  "buyer_vat":          "buyer VAT number",
  "buyer_ref":          "buyer internal reference or cost centre",
  "buyer_address":      "buyer street + house number",
  "buyer_postcode":     "buyer postal code",
  "buyer_city":         "buyer city",
  "buyer_country":      "buyer 2-letter ISO country code e.g. NL",
  "order_ref":          "purchase order or reference number",
  "delivery_ref":       "delivery note or despatch advice number",
  "contract_ref":       "contract or framework agreement number",
  "payment_terms":      "payment terms as text e.g. '30 dagen netto' or '2% 10 days net 30'",
  "payment_means":      "49=direct debit, 30=credit transfer, 42=bank account",
  "subtotal":           "sum of line amounts before invoice-level discounts, decimal",
  "discount_amount":    "total invoice-level discount, decimal (0 if none)",
  "total_excl_vat":     "total after discounts before VAT, decimal",
  "tax_lines": [
    {
      "rate":   "VAT percentage as decimal e.g. 21.00",
      "base":   "taxable amount at this rate, decimal",
      "amount": "VAT amount at this rate, decimal"
    }
  ],
  "total_vat":          "sum of all VAT amounts, decimal",
  "total_incl_vat":     "total including all VAT, decimal",
  "payable_amount":     "final amount payable after payment discount, decimal",
  "payment_discount":   "early payment discount amount if applicable, decimal",
  "line_items": [
    {
      "id":           "article/product number",
      "description":  "product description",
      "quantity":     "quantity ordered",
      "unit":         "unit of measure e.g. EA, KG, L, PCE",
      "unit_price":   "gross price per unit before discounts, decimal",
      "discount_pct": "line discount percentage e.g. 5.00",
      "net_amount":   "final line total after discounts, decimal",
      "vat_rate":     "VAT rate for this line e.g. 21"
    }
  ]
}
"""

def build_prompt(raw_text: str) -> str:
    """
    Build the extraction prompt with any relevant correction examples
    injected as few-shot demonstrations.
    """
    examples = get_relevant_examples(raw_text)

    system = (
        "You are an invoice data extraction expert. "
        "Extract all fields from the invoice text below and return ONLY valid JSON. "
        "No explanation, no markdown code fences, no extra text. Just the JSON object.\n"
        "Use null for any field you cannot find.\n"
        "For amounts: always use dot as decimal separator (e.g. 183.24).\n"
        "For dates: always use YYYY-MM-DD format.\n"
        "For tax_lines: create one entry per VAT rate found (e.g. separate entries for 9% and 21%).\n"
        "The invoice may be in Dutch, German, French, or English.\n"
        "Do NOT wrap your response in ```json``` or any other markdown.\n"
    )

    few_shot = ""
    if examples:
        few_shot = "\n\nHere are examples of correctly extracted invoices from similar suppliers:\n"
        for i, ex in enumerate(examples, 1):
            few_shot += f"\n--- Example {i} ---\n"
            few_shot += f"Invoice text snippet:\n{ex['text_snippet']}\n\n"
            few_shot += f"Correct output:\n{json.dumps(ex['correct_output'], ensure_ascii=False, indent=2)}\n"
        few_shot += "\n--- Now extract the following invoice using the same approach ---\n"

    schema_instruction = f"\nReturn a JSON object with exactly these fields:\n{FIELDS_SCHEMA}\n"
    invoice_block = f"\nInvoice text:\n{raw_text}\n\nJSON output:"

    return system + schema_instruction + few_shot + invoice_block


# ── LLM runner ────────────────────────────────────────────────────────────────

def _normalise_base_url(base_url: str, api_kind: str) -> str:
    base = (base_url or "").strip().rstrip("/")
    if not base:
        base = LLM_PROVIDER_PRESETS[DEFAULT_LLM_PROVIDER]["base_url"]
    if api_kind in {"openai_compat", "openai_responses"} and not base.endswith("/v1"):
        base += "/v1"
    return base


def normalise_llm_config(config: dict | None = None, model: str | None = None) -> dict:
    """Return a complete provider config for LLM calls."""
    raw = dict(config or {})
    provider = raw.get("provider") or raw.get("provider_id") or DEFAULT_LLM_PROVIDER
    preset = LLM_PROVIDER_PRESETS.get(provider, LLM_PROVIDER_PRESETS[DEFAULT_LLM_PROVIDER])
    api_kind = raw.get("api_kind") or preset["api_kind"]
    api_key = raw.get("api_key")
    if api_key is None and preset.get("api_key_env"):
        api_key = os.environ.get(preset["api_key_env"], "")
    if api_key is None:
        api_key = preset.get("api_key", "")
    default_model = preset.get("default_model") or DEFAULT_MODEL
    out = {
        "provider": provider,
        "label": raw.get("label") or preset["label"],
        "api_kind": api_kind,
        "base_url": _normalise_base_url(raw.get("base_url") or preset["base_url"], api_kind),
        "api_key": api_key,
        "api_key_env": preset.get("api_key_env", ""),
        "model": (model or raw.get("model") or default_model).strip() or default_model,
    }
    return out


def _request_json(url: str, payload: dict | None = None, api_key: str = "", timeout: int = 30) -> dict:
    import urllib.error
    import urllib.request

    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, data=data, headers=headers, method="GET" if payload is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        detail = raw.strip()
        try:
            parsed = json.loads(detail)
            detail = parsed.get("error") or parsed.get("message") or detail
        except json.JSONDecodeError:
            pass
        raise RuntimeError(f"{url} returned HTTP {exc.code} {exc.reason}: {detail}") from exc


def list_llm_models(config: dict | None = None) -> list[str]:
    """List models from Ollama or OpenAI-compatible servers."""
    llm = normalise_llm_config(config)
    if llm["api_kind"] == "ollama":
        payload = _request_json(urljoin(llm["base_url"] + "/", "api/tags"), timeout=5)
        return [model["name"] for model in payload.get("models", []) if model.get("name")]

    if llm["api_kind"] == "openai_responses" and not llm["api_key"]:
        raise RuntimeError(
            f"{llm['label']} needs an API key. Enter one in the API key field or set "
            f"{llm.get('api_key_env') or 'OPENAI_API_KEY'}."
        )

    payload = _request_json(urljoin(llm["base_url"] + "/", "models"), api_key=llm["api_key"], timeout=5)
    models = payload.get("data") or payload.get("models") or []
    names = []
    for model in models:
        if isinstance(model, dict):
            names.append(model.get("id") or model.get("name"))
        else:
            names.append(str(model))
    return [name for name in names if name]


def _run_ollama(prompt: str, llm: dict) -> str:
    print(f"  Sending to Ollama ({llm['model']}) at {llm['base_url']}...")
    gpu = detect_gpu()
    if gpu["has_gpu"]:
        print(f"  GPU detected: {gpu['gpu_name']} — using {gpu['num_layers']} GPU layers")
    else:
        print("  No GPU detected — running on CPU")

    options = {
        "temperature": 0.0,
        "num_predict": 2048,
    }
    if gpu["has_gpu"]:
        options["num_gpu"] = 999   # 999 = offload all layers to GPU

    result = _request_json(
        urljoin(llm["base_url"] + "/", "api/generate"),
        {
        "model":   llm["model"],
        "prompt":  prompt,
        "stream":  False,
        "think":   False,
        "options": options,
        },
        timeout=300,
    )
    response = (result.get("response") or "").strip()
    if not response:
        done_reason = result.get("done_reason") or result.get("done")
        details = json.dumps(
            {k: result.get(k) for k in ("model", "done", "done_reason", "total_duration", "load_duration", "prompt_eval_count", "eval_count") if k in result},
            ensure_ascii=False,
            indent=2,
        )
        raise RuntimeError(
            f"Ollama model '{llm['model']}' returned no text content"
            f"{f' (done_reason={done_reason})' if done_reason is not None else ''}.\n\n"
            "This usually means the model is too small, stuck in reasoning mode, or not suitable for JSON extraction.\n"
            "Try qwen2.5:7b, qwen3:8b, qwen3.5:9b, or ministral-3:3b.\n\n"
            f"Ollama response metadata:\n{details}"
        )
    return response


def _run_openai_compatible(prompt: str, llm: dict) -> str:
    print(f"  Sending to {llm['label']} ({llm['model']}) at {llm['base_url']}...")
    result = _request_json(
        urljoin(llm["base_url"] + "/", "chat/completions"),
        {
            "model": llm["model"],
            "messages": [
                {"role": "user", "content": prompt},
            ],
            "temperature": 0,
            "max_tokens": 2048,
            "stream": False,
        },
        api_key=llm["api_key"],
        timeout=300,
    )
    choices = result.get("choices") or []
    if not choices:
        raise RuntimeError(f"{llm['label']} returned no choices.")
    choice = choices[0]
    message = choice.get("message") or {}
    return message.get("content") or choice.get("text") or ""


def _extract_openai_response_text(result: dict) -> str:
    text = result.get("output_text")
    if isinstance(text, str) and text.strip():
        return text.strip()

    parts = []
    for item in result.get("output") or []:
        for content in item.get("content") or []:
            if isinstance(content, dict):
                value = content.get("text") or content.get("output_text")
                if isinstance(value, str) and value:
                    parts.append(value)
    return "\n".join(parts).strip()


def _run_openai_responses(prompt: str, llm: dict) -> str:
    if not llm.get("api_key"):
        raise RuntimeError(
            f"{llm['label']} needs an API key. Enter one in the API key field or set "
            f"{llm.get('api_key_env') or 'OPENAI_API_KEY'}."
        )
    print(f"  Sending to {llm['label']} ({llm['model']}) at {llm['base_url']}...")
    result = _request_json(
        urljoin(llm["base_url"] + "/", "responses"),
        {
            "model": llm["model"],
            "input": prompt,
            "max_output_tokens": 2048,
        },
        api_key=llm["api_key"],
        timeout=300,
    )
    response = _extract_openai_response_text(result)
    if not response:
        raise RuntimeError(f"{llm['label']} returned no text content.")
    return response


def run_llm(prompt: str, model_path: str | dict, llm_config: dict | None = None) -> str:
    """Run the LLM through Ollama or an OpenAI-compatible server."""
    if isinstance(model_path, dict):
        llm = normalise_llm_config(model_path)
    else:
        llm = normalise_llm_config(llm_config, model_path)

    try:
        if llm["api_kind"] == "ollama":
            return _run_ollama(prompt, llm)
        if llm["api_kind"] == "openai_responses":
            return _run_openai_responses(prompt, llm)
        return _run_openai_compatible(prompt, llm)
    except Exception as e:
        if llm["api_kind"] == "ollama":
            hint = (
                "Make sure Ollama is running. If it is running, try a text model such as "
                "qwen2.5:7b, qwen3:8b, or ministral-3:3b. Vision, embedding, and coder "
                "models are not recommended for this text-only invoice prompt."
            )
        elif llm["api_kind"] == "openai_responses":
            hint = (
                "Make sure the API key is valid and the selected model is available to your OpenAI project. "
                "The hosted OpenAI provider uses the Responses API."
            )
        else:
            hint = (
                f"Make sure {llm['label']} is running and serving an OpenAI-compatible API at "
                f"{llm['base_url']}."
            )
        raise RuntimeError(f"Could not connect to {llm['label']}: {e}\n\n{hint}")
def parse_llm_response(response_text: str) -> dict:
    """
    Extract JSON from LLM output, tolerating:
    - markdown fences, trailing commas, comments
    - <think>...</think> reasoning blocks (qwen3, deepseek-r1)
    - Vision model image tokens and multimodal artifacts
    - Empty or refused responses
    """
    import re

    text = response_text.strip()
    print(f"  LLM returned {len(text)} chars")
    print(f"  Preview: {text[:200]}")

    if not text:
        raise ValueError("LLM returned empty response. Is the model running?")

    # Strip <think>...</think> reasoning blocks (qwen3, deepseek-r1, etc.)
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)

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
            "Try ministral-3:3b or qwen2.5:0.5b instead."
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
    raw = re.sub(r'//[^\n]*', '', raw)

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

def extract_invoice(file_path: str, model_path: str | dict, llm_config: dict | None = None) -> dict:
    """
    Full pipeline: file → text → LLM → dict
    Returns the extracted fields as a Python dict.
    """
    print(f"\n[1/3] Extracting text from: {file_path}")
    raw_text = extract_text(file_path)

    if not raw_text.strip():
        raise ValueError("No text could be extracted from the file.")

    print(f"  Extracted {len(raw_text)} characters")
    print(f"\n[2/3] Building prompt and running LLM...")
    examples = get_relevant_examples(raw_text)
    print(f"  Using {len(examples)} correction example(s) from store")

    prompt = build_prompt(raw_text)
    response = run_llm(prompt, model_path, llm_config)

    print(f"\n[3/3] Parsing LLM response...")
    result = parse_llm_response(response)

    # Attach raw text so we can save it if user makes corrections
    result["_raw_text"] = raw_text

    return result
