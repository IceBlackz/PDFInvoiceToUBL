# Move And GitHub Setup

Use this when moving the project out of OneDrive and publishing it to GitHub.

## Recommended Target

Example:

```powershell
C:\Dev\InvoiceAI
```

Avoid OneDrive/Dropbox/iCloud folders for git working trees and Python virtual environments.

## Move The Project

From a normal PowerShell window:

```powershell
deactivate

$source = "C:\Users\Falco\OneDrive\Projecten\Invoice_naar_UBL\VScode_Invoice_OCR_UBL"
$target = "C:\Dev\InvoiceAI"

New-Item -ItemType Directory -Force -Path (Split-Path $target)
robocopy $source $target /E /XD .venv "__pycache__" ".pytest_cache" "models" /XF ".invoice_ai_config.json" "corrections.json" "corrections.before-cleanup.json" "*.pdf" "*.PDF" "*.xml"
```

`robocopy` may return `1` when files copied successfully. That is normal.

## Recreate The Virtual Environment

```powershell
cd C:\Dev\InvoiceAI
.\setup_venv.ps1
.\.venv\Scripts\Activate.ps1
python -m unittest discover -s tests
python gui_qt.py
```

## Initialize Git

Check what would be committed first:

```powershell
git init
git status --short
```

Expected: source files, docs, tests, setup files, and no `.venv`, PDFs, XML exports, private config, or correction data.

Then commit:

```powershell
git add .
git commit -m "Initial Qt invoice UBL app"
```

## Push To GitHub

Create an empty GitHub repository first, then run:

```powershell
git branch -M main
git remote add origin https://github.com/YOUR-USER/YOUR-REPO.git
git push -u origin main
```

If using GitHub CLI:

```powershell
gh repo create YOUR-USER/YOUR-REPO --private --source . --remote origin --push
```

## Privacy Checklist

Before pushing, run:

```powershell
git status --short
git ls-files
```

Do not commit:

- `.venv`
- `.invoice_ai_config.json`
- `corrections.json`
- invoice PDFs/images
- generated UBL XML files
- local model files

If you want public sample invoices later, create sanitized files under a clearly named folder and deliberately unignore only those files.

