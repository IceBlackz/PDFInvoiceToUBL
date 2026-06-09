"""CLI for internal invoice checks before UBL export."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from invoice_checks import validate_invoice_data


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate extracted invoice JSON.")
    parser.add_argument("json_file", help="Path to extracted/corrected invoice JSON")
    args = parser.parse_args()

    path = Path(args.json_file)
    data = json.loads(path.read_text(encoding="utf-8"))
    data.pop("_raw_text", None)

    issues = validate_invoice_data(data)
    if not issues:
        print("OK: no internal invoice-data issues found.")
        return 0

    has_error = False
    for issue in issues:
        severity = issue["severity"].upper()
        has_error = has_error or issue["severity"] == "error"
        print(f"{severity}: {issue['code']}: {issue['message']}")
    return 1 if has_error else 0


if __name__ == "__main__":
    sys.exit(main())
