# Invoice AI — Deployment & Installer Guide

## Option A · Simple ZIP (for IT-savvy users, 30 min)

### What you need to bundle
```
invoice_ai/
├── gui.py
├── extractor.py
├── ubl_builder.py
├── correct.py
├── requirements.txt
└── install.bat          ← create this (see below)
```

### requirements.txt
```
pdfplumber>=0.10
pypdfium2>=4
rapidocr-onnxruntime>=1.3
cffi>=2
Pillow>=10
PySide6>=6.7
```

The repository now includes `requirements.txt` and `pyproject.toml`. Use Python
3.12; RapidOCR currently supports Python `<3.13`.

### install.bat
```bat
@echo off
echo === Invoice AI Installer ===

:: 1. Check Python 3.12
py -3.12 --version 2>nul || (
    echo Python 3.12 not found. Download from https://python.org/downloads
    pause & exit /b 1
)

:: 2. Create venv and install Python deps
py -3.12 -m venv .venv
call .venv\Scripts\activate
pip install -r requirements.txt

:: 3. Install Ollama (silent)
echo Downloading Ollama...
powershell -Command "Invoke-WebRequest -Uri 'https://ollama.com/download/OllamaSetup.exe' -OutFile OllamaSetup.exe"
OllamaSetup.exe /S
del OllamaSetup.exe

:: 4. Wait for Ollama service to start
echo Waiting for Ollama to start...
timeout /t 8 /nobreak >nul

:: 5. Pull the model
echo Downloading ministral-3:3b model (please wait)...
ollama pull ministral-3:3b

echo.
echo === Done! Run: start.bat ===
pause
```

### start.bat
```bat
@echo off
call .venv\Scripts\activate
start "" ollama serve
timeout /t 3 /nobreak >nul
python gui_qt.py
```

---

## Option B · PyInstaller single-exe (recommended, ~1 hour)

PyInstaller bundles Python + all packages into one `.exe`. Users just double-click.

### Step 1 — Install PyInstaller
```powershell
pip install pyinstaller
```

### Step 2 — Create invoice_ai.spec
```python
# invoice_ai.spec
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = []
datas += collect_data_files('rapidocr_onnxruntime')
datas += collect_data_files('onnxruntime')
datas += collect_data_files('pdfplumber')
datas += [('extractor.py','.'), ('ubl_builder.py','.'), ('correct.py','.')]

a = Analysis(
    ['gui_qt.py'],
    pathex=['.'],
    binaries=[],
    datas=datas,
    hiddenimports=[
        'rapidocr_onnxruntime',
        'pdfminer', 'pdfminer.high_level',
    ] + collect_submodules('onnxruntime'),
    noarchive=False,
)

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.zipfiles, a.datas,
    name='InvoiceAI',
    debug=False,
    console=False,           # no black terminal window
    icon='icon.ico',         # optional — add your own .ico
    uac_admin=False,
)
```

### Step 3 — Build
```powershell
pyinstaller invoice_ai.spec --clean
```
Output: `dist\InvoiceAI.exe` (~150 MB)

### Step 4 — Bundle with Ollama using Inno Setup (free)

Download **Inno Setup 6** from https://jrsoftware.org/isinfo.php

Create `installer.iss`:
```pascal
[Setup]
AppName=Invoice AI
AppVersion=0.7
DefaultDirName={autopf}\InvoiceAI
DefaultGroupName=Invoice AI
OutputBaseFilename=InvoiceAI_Setup
Compression=lzma2/ultra64
SolidCompression=yes

[Files]
; The bundled app
Source: "dist\InvoiceAI.exe"; DestDir: "{app}"

; Pre-downloaded Ollama installer (download separately and place next to .iss)
Source: "OllamaSetup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall

[Icons]
Name: "{group}\Invoice AI"; Filename: "{app}\InvoiceAI.exe"
Name: "{commondesktop}\Invoice AI"; Filename: "{app}\InvoiceAI.exe"

[Run]
; Install Ollama silently
Filename: "{tmp}\OllamaSetup.exe"; Parameters: "/S"; \
  StatusMsg: "Installing Ollama (AI engine)..."; Flags: waituntilterminated

; Pull the model after Ollama is installed
Filename: "ollama"; Parameters: "pull ministral-3:3b"; \
  StatusMsg: "Downloading AI model (2.3 GB, once only)..."; \
  Flags: waituntilterminated runhidden

[Code]
// Check if Ollama is already installed to skip re-download
function OllamaInstalled: Boolean;
begin
  Result := FileExists(ExpandConstant('{pf}\Ollama\ollama.exe'));
end;
```

Build: open `installer.iss` in Inno Setup → Compile.  
Result: `Output\InvoiceAI_Setup.exe` — single file, runs on any Windows 10/11 PC.

---

## Option C · Portable USB stick

1. Run Option B to get `InvoiceAI.exe`
2. Install Ollama normally on *your* machine, pull the model
3. Copy these to a USB stick:
   ```
   InvoiceAI.exe
   ollama.exe               (from C:\Users\<you>\AppData\Local\Programs\Ollama)
   models\                  (from C:\Users\<you>\.ollama\models)
   start_portable.bat
   ```
4. `start_portable.bat`:
   ```bat
   @echo off
   set OLLAMA_MODELS=%~dp0models
   start "" "%~dp0ollama.exe" serve
   timeout /t 4 /nobreak >nul
   "%~dp0InvoiceAI.exe"
   ```
This runs entirely offline, no installation needed on the target PC.

---

## Model size reference

| Model | Size | Speed (RX 9070 XT) | Quality |
|---|---|---|---|
| `ministral-3b` | 2.3 GB | ~5s | ★★★★☆ |
| `qwen2.5:7b` | 4.7 GB | ~12s | ★★★★★ |
| `mistral:7b` | 4.1 GB | ~10s | ★★★★☆ |

---

## Troubleshooting

**"Ollama not found"** — make sure Ollama is running: `ollama serve` in a terminal.

**"No module named X"** — run `pip install -r requirements.txt` inside the `.venv`.

**GPU not used** — check Task Manager → GPU tab during extraction. If 0%, run:
```powershell
ollama stop; ollama serve
```
Ollama auto-detects AMD/Nvidia GPU on startup.

**Model too slow** — switch to `qwen2.5:0.5b` in the model dropdown for fast testing.
