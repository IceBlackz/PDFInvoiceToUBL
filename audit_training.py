"""Audit saved correction examples without changing them."""

from __future__ import annotations

import json
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

from invoice_checks import validate_invoice_data


CORRECTIONS_FILE = Path(__file__).parent / "corrections.json"


def _correction_payload(entry: dict) -> dict:
    return entry.get("correct_output") or entry.get("corrected") or entry.get("extracted") or {}


def _fingerprint(entry: dict) -> str:
    payload = json.dumps(
        {
            "supplier": entry.get("supplier"),
            "text_snippet": entry.get("text_snippet"),
            "correct_output": _correction_payload(entry),
        },
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    return sha256(payload.encode("utf-8")).hexdigest()


def _load_entries() -> list[dict]:
    if not CORRECTIONS_FILE.exists():
        return []
    return json.loads(CORRECTIONS_FILE.read_text(encoding="utf-8"))


def _clean_entries(entries: list[dict], drop_warnings: bool = False) -> tuple[list[dict], dict]:
    cleaned = []
    seen = set()
    stats = Counter()

    for entry in entries:
        fingerprint = _fingerprint(entry)
        if fingerprint in seen:
            stats["duplicates_removed"] += 1
            continue
        seen.add(fingerprint)

        issues = validate_invoice_data(_correction_payload(entry))
        has_error = any(issue["severity"] == "error" for issue in issues)
        has_warning = any(issue["severity"] == "warn" for issue in issues)
        if has_error:
            stats["error_examples_removed"] += 1
            continue
        if drop_warnings and has_warning:
            stats["warning_examples_removed"] += 1
            continue

        entry = dict(entry)
        entry["fingerprint"] = fingerprint
        cleaned.append(entry)

    stats["kept"] = len(cleaned)
    return cleaned, dict(stats)


def _write_cleaned(entries: list[dict], stats: dict):
    backup = CORRECTIONS_FILE.with_suffix(".before-cleanup.json")
    if CORRECTIONS_FILE.exists() and not backup.exists():
        backup.write_text(CORRECTIONS_FILE.read_text(encoding="utf-8"), encoding="utf-8")
    CORRECTIONS_FILE.write_text(
        json.dumps(entries, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    print("\nCleaned corrections.json")
    print(f"Backup: {backup.name}")
    for key in ("duplicates_removed", "error_examples_removed", "warning_examples_removed", "kept"):
        if key in stats:
            print(f"{key}: {stats[key]}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit saved correction examples.")
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Remove duplicate examples and examples with validation errors.",
    )
    parser.add_argument(
        "--drop-warnings",
        action="store_true",
        help="With --clean, also remove examples that still have warnings.",
    )
    args = parser.parse_args()

    entries = _load_entries()
    if not entries:
        print("No corrections.json found.")
        return 0

    print(f"Training examples: {len(entries)}")

    fingerprints = Counter(_fingerprint(entry) for entry in entries)
    duplicates = sum(count - 1 for count in fingerprints.values() if count > 1)
    print(f"Duplicate examples: {duplicates}")

    issue_counts = Counter()
    supplier_issues = defaultdict(Counter)
    for entry in entries:
        supplier = entry.get("supplier") or "unknown"
        for issue in validate_invoice_data(_correction_payload(entry)):
            key = f"{issue['severity']}:{issue['code']}"
            issue_counts[key] += 1
            supplier_issues[supplier][key] += 1

    if not issue_counts:
        print("No internal invoice-data issues found in saved examples.")
        if args.clean:
            cleaned, stats = _clean_entries(entries, args.drop_warnings)
            _write_cleaned(cleaned, stats)
        return 0

    print("\nIssue counts:")
    for key, count in issue_counts.most_common():
        print(f"  {key:<36} {count}")

    print("\nBy supplier:")
    for supplier, counts in sorted(supplier_issues.items()):
        summary = ", ".join(f"{key}={count}" for key, count in counts.most_common())
        print(f"  {supplier}: {summary}")

    if args.clean:
        cleaned, stats = _clean_entries(entries, args.drop_warnings)
        _write_cleaned(cleaned, stats)
        remaining_errors = any(
            issue["severity"] == "error"
            for entry in cleaned
            for issue in validate_invoice_data(_correction_payload(entry))
        )
        return 1 if remaining_errors else 0

    return 1 if any(key.startswith("error:") for key in issue_counts) else 0


if __name__ == "__main__":
    raise SystemExit(main())
