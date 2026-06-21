"""Build safe output filenames for generated UBL files."""

from __future__ import annotations

from pathlib import Path
import re


OUTPUT_NAME_BLOCKS = [
    ("invoice_id", "Invoice number"),
    ("supplier_name", "Supplier name"),
    ("issue_date", "Invoice date"),
    ("buyer_ref", "Internal invoice number"),
    ("order_ref", "Internal invoice reference"),
    ("source_stem", "Source filename"),
]

DEFAULT_OUTPUT_BLOCKS = ["invoice_id", "supplier_name", "issue_date", "buyer_ref", "order_ref"]


def safe_filename_part(value) -> str:
    text = str(value or "").strip()
    if not text or text.lower() == "null":
        return ""
    text = re.sub(r"[\\/:*?\"<>|]+", "-", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+", "_", text)
    text = re.sub(r"_+", "_", text)
    text = re.sub(r"-+", "-", text)
    text = re.sub(r"[-_]{2,}", "_", text)
    return text.strip("._-")


def build_output_stem(data: dict, blocks: list[str] | tuple[str, ...], source_path: str = "") -> str:
    values = dict(data or {})
    values["source_stem"] = Path(source_path).stem if source_path else ""
    parts = [safe_filename_part(values.get(block)) for block in blocks]
    parts = [part for part in parts if part]
    if not parts:
        fallback = safe_filename_part(values.get("invoice_id")) or safe_filename_part(values.get("source_stem")) or "invoice"
        parts = [fallback]
    return "_".join(parts)


def build_output_filename(data: dict, blocks: list[str] | tuple[str, ...], source_path: str = "") -> str:
    return f"{build_output_stem(data, blocks, source_path)}.xml"
