"""
correct.py  –  Interactive correction tool with undo, suggestions, and multi-VAT support

Usage:
    python correct.py invoice.pdf
    python correct.py invoice.pdf --model claude-opus-5-6
"""

import argparse
import copy
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from extractor import extract_invoice, save_correction, load_corrections
from llm_settings import load_llm_settings
from my_company import load_my_company
from ubl_builder import write_ubl

# ── Colour helpers ────────────────────────────────────────────────────────────

def c(text, code):  return f"\033[{code}m{text}\033[0m"
def green(t):       return c(t, "32")
def yellow(t):      return c(t, "33")
def cyan(t):        return c(t, "36")
def red(t):         return c(t, "31")
def bold(t):        return c(t, "1")
def dim(t):         return c(t, "2")


# ── Candidate suggester ───────────────────────────────────────────────────────

def find_candidates(raw_text: str, field_key: str) -> list:
    """
    Scan the raw invoice text for values that look like they could
    belong to the given field. Returns up to 5 suggestions.
    """
    candidates = []

    patterns = {
        "invoice_id":    r'\b(\d{7,12})\b',
        "issue_date":    r'\b(\d{1,2}[./\-]\d{1,2}[./\-]\d{2,4})\b',
        "due_date":      r'\b(\d{1,2}[./\-]\d{1,2}[./\-]\d{2,4})\b',
        "supplier_vat":  r'\b(NL\d{9}B\d{2}|[A-Z]{2}\d{8,12})\b',
        "buyer_vat":     r'\b(NL\d{9}B\d{2}|[A-Z]{2}\d{8,12})\b',
        "supplier_kvk":  r'\b(\d{5,8})\b',
        "supplier_iban": r'\b([A-Z]{2}\d{2}[A-Z0-9]{4,})\b',
        "supplier_bic":  r'\b([A-Z]{4}[A-Z]{2}[A-Z0-9]{2}(?:[A-Z0-9]{3})?)\b',
        "order_ref":     r'\b(\d{6,12})\b',
        "buyer_postcode":r'\b(\d{4}\s*[A-Z]{2})\b',
        "total_excl_vat":r'\b(\d{1,6}[.,]\d{2})\b',
        "total_incl_vat":r'\b(\d{1,6}[.,]\d{2})\b',
        "payable_amount":r'\b(\d{1,6}[.,]\d{2})\b',
        "subtotal":      r'\b(\d{1,6}[.,]\d{2})\b',
        "vat_amount":    r'\b(\d{1,5}[.,]\d{2})\b',
        "discount_amount":r'\b(\d{1,5}[.,]\d{2})\b',
    }

    pattern = patterns.get(field_key)
    if not pattern:
        return []

    seen = set()
    for m in re.finditer(pattern, raw_text):
        val = m.group(1).strip()
        if val not in seen:
            seen.add(val)
            candidates.append(val)
        if len(candidates) >= 5:
            break

    return candidates


# ── Single field prompt ───────────────────────────────────────────────────────

def prompt_field(label: str, current_value, field_key: str,
                 raw_text: str, history: list) -> tuple:
    """
    Show a single field for review. Returns (new_value, action).
    action is one of: 'next', 'undo', 'skip'
    """
    display = green(str(current_value)) if current_value not in (None, "", "null") \
              else yellow("(not found)")

    print(f"\n  {bold(label)}")
    print(f"  Current value: {display}")

    # Show candidates from raw text
    candidates = find_candidates(raw_text, field_key)
    if candidates:
        cand_str = "  " + "  ".join(
            f"{dim(str(i+1))}) {cyan(v)}" for i, v in enumerate(candidates)
        )
        print(f"  Suggestions:   {cand_str}")
        print(dim("  (type a number to pick a suggestion, or type your own value)"))

    print(dim("  Commands: [Enter]=accept  [u]=undo  [s]=skip  [?]=show raw text"))

    while True:
        try:
            user_input = input("  > ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n  Cancelled.")
            sys.exit(0)

        if user_input == "":
            return current_value, "next"
        elif user_input.lower() == "u":
            return current_value, "undo"
        elif user_input.lower() == "s":
            return current_value, "skip"
        elif user_input == "?":
            print(f"\n{dim('─'*60)}")
            print(dim(raw_text[:1000]))
            print(dim('─'*60))
            continue
        elif user_input.isdigit() and 1 <= int(user_input) <= len(candidates):
            chosen = candidates[int(user_input) - 1]
            print(f"  Selected: {green(chosen)}")
            return chosen, "next"
        else:
            return user_input, "next"


# ── Header fields review ──────────────────────────────────────────────────────

# (field_key, label)
HEADER_FIELDS = [
    ("invoice_id",       "Invoice number"),
    ("issue_date",       "Issue date (YYYY-MM-DD)"),
    ("due_date",         "Due date (YYYY-MM-DD)"),
    ("currency",         "Currency"),
    ("supplier_name",    "Supplier name"),
    ("supplier_vat",     "Supplier VAT number"),
    ("supplier_kvk",     "Supplier KvK (chamber of commerce)"),
    ("supplier_iban",    "Supplier IBAN"),
    ("supplier_bic",     "Supplier BIC"),
    ("buyer_name",       "Buyer name"),
    ("buyer_kvk",        "Buyer KvK (chamber of commerce)"),
    ("buyer_vat",        "Buyer VAT number"),
    ("buyer_address",    "Buyer street address"),
    ("buyer_postcode",   "Buyer postcode"),
    ("buyer_city",       "Buyer city"),
    ("order_ref",        "Order reference"),
    ("preceding_invoice_ref", "Original invoice number (credit notes)"),
    ("zero_vat_reason",  "Reason for 0% VAT (AE, K, G, E or Z)"),
    ("subtotal",         "Subtotal (before invoice discounts)"),
    ("discount_amount",  "Invoice discount amount"),
    ("total_excl_vat",   "Total excl. VAT (after all discounts)"),
    ("total_incl_vat",   "Total incl. VAT (before payment discount)"),
    ("payable_amount",   "Final payable amount (after payment discount)"),
    ("payment_means",    "Payment means (49=direct debit, 30=transfer)"),
]


def review_header(data: dict, raw_text: str) -> dict:
    result = copy.deepcopy(data)

    print(f"\n{bold('═'*60)}")
    print(bold("  STEP 1 of 2 — Review invoice header fields"))
    print(f"  {dim('Enter=accept  u=undo  s=skip  number=pick suggestion  ?=show text')}")
    print(bold('═'*60))

    i = 0
    while i < len(HEADER_FIELDS):
        field_key, label = HEADER_FIELDS[i]
        current = result.get(field_key)

        value, action = prompt_field(label, current, field_key, raw_text, [])

        if action == "undo":
            if i > 0:
                i -= 1
                print(f"  {yellow('↩ Going back to previous field')}")
            else:
                print(f"  {yellow('Already at first field, cannot go back')}")
            continue
        elif action == "skip":
            i += 1
            continue
        else:
            result[field_key] = value if value not in ("", None) else result.get(field_key)
            i += 1

    return result


# ── Tax lines review ──────────────────────────────────────────────────────────

def review_tax_lines(data: dict, raw_text: str) -> dict:
    result = copy.deepcopy(data)
    tax_lines = result.get("tax_lines") or []

    print(f"\n{bold('─'*60)}")
    print(bold("  TAX LINES"))

    if not tax_lines:
        print(yellow("  No tax lines extracted."))
        add = input("  Add tax line manually? (y/N) ").strip().lower()
        if add == "y":
            tax_lines = [{}]
        else:
            return result

    print(f"  Found {len(tax_lines)} tax line(s). In NL common rates: 0%, 9%, 21%")

    corrected_lines = []
    i = 0
    while i < len(tax_lines):
        line = tax_lines[i]
        print(f"\n  {cyan(f'Tax line {i+1}:')}")

        # Rate
        rate_val, _ = prompt_field(
            "VAT rate (%)", line.get("rate"), "vat_rate", raw_text, [])
        # Base
        base_val, _ = prompt_field(
            "Taxable base amount", line.get("base"), "total_excl_vat", raw_text, [])
        # Amount
        amount_val, action = prompt_field(
            "VAT amount", line.get("amount"), "vat_amount", raw_text, [])

        if action == "undo" and i > 0:
            i -= 1
            print(yellow("  ↩ Going back to previous tax line"))
            continue

        corrected_lines.append({
            "rate":   rate_val,
            "base":   base_val,
            "amount": amount_val,
        })

        i += 1
        if i < len(tax_lines):
            skip_rest = input(f"\n  Skip remaining {len(tax_lines)-i} tax line(s)? (y/N) ").strip().lower()
            if skip_rest == "y":
                corrected_lines.extend(tax_lines[i:])
                break

    # Offer to add extra tax lines (e.g. 9% line that was missed)
    while True:
        add_more = input("\n  Add another tax line? (y/N) ").strip().lower()
        if add_more != "y":
            break
        rate_val,   _ = prompt_field("VAT rate (%)",      "", "vat_rate",     raw_text, [])
        base_val,   _ = prompt_field("Taxable base",      "", "total_excl_vat", raw_text, [])
        amount_val, _ = prompt_field("VAT amount",        "", "vat_amount",   raw_text, [])
        corrected_lines.append({"rate": rate_val, "base": base_val, "amount": amount_val})

    result["tax_lines"] = corrected_lines
    return result


# ── Line items review ─────────────────────────────────────────────────────────

def review_line_items(data: dict, raw_text: str) -> dict:
    result = copy.deepcopy(data)
    items = result.get("line_items") or []

    print(f"\n{bold('═'*60)}")
    print(bold(f"  STEP 2 of 2 — Review {len(items)} line item(s)"))
    print(f"  {dim('Enter=accept  u=undo within item  s=skip item  ?=show text')}")
    print(bold('═'*60))

    if not items:
        print(yellow("  No line items extracted."))
        return result

    LINE_FIELDS = [
        ("id",           "Article number",             "invoice_id"),
        ("description",  "Description",                ""),
        ("quantity",     "Quantity",                    ""),
        ("unit_price",   "Unit price (gross)",          "total_excl_vat"),
        ("discount_pct", "Discount %",                  ""),
        ("net_amount",   "Net amount (after discount)", "total_excl_vat"),
    ]

    corrected_items = []
    item_idx = 0

    while item_idx < len(items):
        item = copy.deepcopy(items[item_idx])
        line_header = f'── Line {item_idx+1} of {len(items)}: {item.get("description","")}'
        print(f'\n  {cyan(line_header)}')
        field_idx = 0
        while field_idx < len(LINE_FIELDS):
            fkey, flabel, fhint = LINE_FIELDS[field_idx]
            value, action = prompt_field(flabel, item.get(fkey), fhint or fkey, raw_text, [])

            if action == "undo":
                if field_idx > 0:
                    field_idx -= 1
                    print(yellow("  ↩ Going back"))
                elif item_idx > 0:
                    # Go back to previous item
                    item_idx -= 1
                    item = copy.deepcopy(items[item_idx])
                    # Remove last saved item so we can redo it
                    if corrected_items:
                        corrected_items.pop()
                    field_idx = 0
                    print(yellow(f"  ↩ Going back to line {item_idx+1}"))
                else:
                    print(yellow("  Already at first field of first item"))
                continue

            item[fkey] = value if value not in ("", None) else item.get(fkey)
            field_idx += 1

        corrected_items.append(item)
        item_idx += 1

        if item_idx < len(items):
            print(f"\n  {dim(f'{len(items)-item_idx} item(s) remaining')}")
            choice = input(
                f"  {dim('[Enter]=next item  [s]=skip remaining  [u]=redo this item')} > "
            ).strip().lower()
            if choice == "s":
                corrected_items.extend(items[item_idx:])
                break
            elif choice == "u":
                corrected_items.pop()
                item_idx -= 1

    result["line_items"] = corrected_items
    return result


# ── Summary ───────────────────────────────────────────────────────────────────

def show_summary(data: dict):
    print(f"\n{bold('═'*60)}")
    print(bold("  SUMMARY"))
    print(bold('═'*60))

    for fkey, label in HEADER_FIELDS:
        val = data.get(fkey)
        if val not in (None, "", "null"):
            print(f"  {label:<38} {green(str(val))}")

    tax_lines = data.get("tax_lines") or []
    for i, tl in enumerate(tax_lines):
        print(f"  Tax line {i+1}: {tl.get('rate')}%  "
              f"base={tl.get('base')}  VAT={tl.get('amount')}")

    items = data.get("line_items") or []
    print(f"\n  Line items: {len(items)}")
    for item in items:
        disc = f"  disc={item.get('discount_pct')}%" if item.get('discount_pct') else ""
        print(f"    {str(item.get('id','?')):8}  "
              f"{str(item.get('description',''))[:38]:<38}  "
              f"qty={item.get('quantity','?'):4}  "
              f"net={item.get('net_amount','?')}{disc}")
    print(bold('═'*60))


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Extract invoice fields and review/correct them")
    parser.add_argument("invoice",       help="Path to invoice PDF or image")
    parser.add_argument("--model",       default="",
                        help="Model name (default: the model chosen in the app)")
    parser.add_argument("--output",      default="",
                        help="Output UBL XML path (default: invoicename_ubl.xml)")
    parser.add_argument("--skip-items",  action="store_true",
                        help="Skip line item review")
    args = parser.parse_args()

    invoice_path = args.invoice
    output_path  = args.output or Path(invoice_path).stem + "_ubl.xml"

    print(f"\n{bold('Invoice AI Extractor')}")
    print(f"Correction examples in store: {len(load_corrections())}")

    # ── Extract ───────────────────────────────────────────────────────────────
    extracted = extract_invoice(invoice_path, load_llm_settings(model=args.model), load_my_company())
    raw_text  = extracted.pop("_raw_text", "")

    print(f"\n{green('✓')} Extraction complete. Starting review...\n")
    print(dim("Tip: press [u] at any field to go back, [?] to see invoice text"))

    # ── Review header ─────────────────────────────────────────────────────────
    corrected = review_header(extracted, raw_text)

    # ── Review tax lines ──────────────────────────────────────────────────────
    corrected = review_tax_lines(corrected, raw_text)

    # ── Review line items ─────────────────────────────────────────────────────
    if not args.skip_items:
        corrected = review_line_items(corrected, raw_text)

    # ── Summary ───────────────────────────────────────────────────────────────
    show_summary(corrected)

    # ── Save correction ───────────────────────────────────────────────────────
    save = input("\n  Save as training example? (Y/n) ").strip().lower()
    if save != "n":
        save_correction(raw_text, extracted, corrected)

    # ── Write UBL ─────────────────────────────────────────────────────────────
    write_ubl_prompt = input(f"\n  Write UBL to '{output_path}'? (Y/n) ").strip().lower()
    if write_ubl_prompt != "n":
        write_ubl(corrected, output_path)
        print(green(f"\n  ✓ Done! UBL saved to: {output_path}"))


if __name__ == "__main__":
    main()
