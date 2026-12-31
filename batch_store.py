"""Persistence for the resumable batch-review queue."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from app_paths import data_file, load_json, save_json


BATCH_QUEUE_FILE = data_file("batch_queue.json")
QUEUE_VERSION = 1
PERSISTED_ITEM_KEYS = ("path", "status", "data", "ubl_xml", "output_path")
VALID_STATUSES = {"Queued", "Extracted", "Reviewed", "Generated", "Saved", "Failed"}


def _normalise_item(raw: dict) -> dict | None:
    path = str(raw.get("path") or "").strip()
    if not path:
        return None
    status = raw.get("status") if raw.get("status") in VALID_STATUSES else "Queued"
    return {
        "path": path,
        "status": status,
        "data": deepcopy(raw.get("data") or {}),
        "raw_text": "",  # Do not persist full invoice text in the queue.
        "ubl_xml": str(raw.get("ubl_xml") or ""),
        "output_path": str(raw.get("output_path") or ""),
    }


def load_batch_queue() -> tuple[list[dict], int]:
    raw = load_json(BATCH_QUEUE_FILE, {})
    if not isinstance(raw, dict) or raw.get("version") != QUEUE_VERSION:
        return [], -1
    items = [item for item in (_normalise_item(entry) for entry in raw.get("items", [])) if item]
    index = raw.get("current_index", -1)
    if not isinstance(index, int) or not 0 <= index < len(items):
        index = -1
    return items, index


def save_batch_queue(items: list[dict], current_index: int) -> None:
    saved_items = [
        {key: deepcopy(item.get(key, {} if key == "data" else "")) for key in PERSISTED_ITEM_KEYS}
        for item in items
    ]
    save_json(
        BATCH_QUEUE_FILE,
        {
            "version": QUEUE_VERSION,
            "current_index": current_index,
            "items": saved_items,
        },
    )


def clear_batch_queue() -> None:
    save_batch_queue([], -1)


def queue_has_missing_files(items: list[dict]) -> list[str]:
    return [item["path"] for item in items if not Path(item["path"]).exists()]
