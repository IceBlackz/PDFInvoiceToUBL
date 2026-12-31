"""Locations and safe persistence helpers for user-owned Invoice AI data."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile


APP_DIR = Path(__file__).resolve().parent


def _user_data_dir() -> Path:
    explicit = os.environ.get("INVOICE_AI_DATA_DIR")
    if explicit:
        return Path(explicit).expanduser()
    if sys.platform == "win32":
        root = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return root / "Invoice AI UBL"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Invoice AI UBL"
    root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return root / "invoice-ai-ubl"


USER_DATA_DIR = _user_data_dir()


def data_file(name: str, legacy_name: str | None = None) -> Path:
    """Return a writable user-data file and migrate a legacy app-folder file once."""

    target = USER_DATA_DIR / name
    legacy = APP_DIR / (legacy_name or name)
    if not target.exists() and legacy.exists():
        try:
            USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
            shutil.copy2(legacy, target)
        except OSError:
            # A read-only legacy installation should not stop the app from starting.
            pass
    return target


def atomic_write_text(path: Path, text: str, *, encoding: str = "utf-8") -> None:
    """Replace a text file atomically so a crash cannot leave partial JSON behind."""

    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding=encoding,
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    )
    try:
        with handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(handle.name, path)
    except Exception:
        try:
            Path(handle.name).unlink(missing_ok=True)
        except OSError:
            pass
        raise


def load_json(path: Path, default):
    """Read JSON without making a damaged local state file fatal to the app."""

    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def save_json(path: Path, value) -> None:
    atomic_write_text(path, json.dumps(value, ensure_ascii=False, indent=2))
