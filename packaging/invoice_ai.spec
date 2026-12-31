# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules


ROOT = Path(SPECPATH).parent

datas = [
    (str(ROOT / "RELEASE_NOTES.md"), "."),
    (str(ROOT / "LICENSE.md"), "."),
]

for package in ("rapidocr", "onnxruntime", "pdfplumber", "pypdfium2"):
    datas += collect_data_files(package)

hiddenimports = [
    "pdfminer",
    "pdfminer.high_level",
    "anthropic",
] + collect_submodules("rapidocr") + collect_submodules("onnxruntime") + collect_submodules("keyring.backends")

a = Analysis(
    [str(ROOT / "gui_qt.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="InvoiceAI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
