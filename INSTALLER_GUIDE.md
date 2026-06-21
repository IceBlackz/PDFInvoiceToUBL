# Invoice AI UBL - Installer And Update Guide

This project ships installable builds through GitHub Releases:

- Windows: `InvoiceAI-<version>-windows-x64-setup.exe`
- Debian/Ubuntu: `invoice-ai-ubl_<version>_amd64.deb`

The built-in updater checks the latest GitHub Release for `IceBlackz/PDFInvoiceToUBL`, compares it with `APP_VERSION`, and offers the matching installer for the user's platform. It never forces an update while the user is working.

## Version Checklist

Before creating a release:

1. Update `APP_VERSION` in `app_config.py`.
2. Update `version` in `pyproject.toml`.
3. Add an entry to `RELEASE_NOTES.md`.
4. Commit the changes.
5. Tag and push the release:

```powershell
git tag v0.10.0
git push origin v0.10.0
```

The `Build Installers` workflow builds both installers and publishes them to the tagged GitHub Release.

## Windows Installer

Requirements:

- Windows 10/11 x64
- Python 3.12
- Inno Setup 6

Build locally from PowerShell:

```powershell
.\packaging\windows\build_windows.ps1
```

Output:

```text
release\InvoiceAI-0.10.0-windows-x64-setup.exe
```

The setup installs `InvoiceAI.exe`, release notes, license text, Start Menu shortcut, and an optional desktop shortcut.

## Debian/Ubuntu Package

Requirements:

- Python 3.12
- `dpkg-deb`
- Runtime desktop libraries listed in `packaging/linux/build_deb.sh`

Build locally from Linux:

```bash
PYTHON=python3.12 bash packaging/linux/build_deb.sh
```

Output:

```text
release/invoice-ai-ubl_0.10.0_amd64.deb
```

Install:

```bash
sudo apt install ./release/invoice-ai-ubl_0.10.0_amd64.deb
```

Run:

```bash
invoice-ai-ubl
```

## Updater Behavior

The updater is implemented in `updater.py` and integrated into the Qt app:

- Checks automatically on startup and then every 6 hours.
- Uses GitHub's latest Release API.
- Selects `.exe` on Windows and `.deb` on Linux.
- Shows a prompt before downloading.
- Opens the downloaded installer only after another confirmation.
- Lets the user skip the current version.
- Stores updater state in `.invoice_ai_config.json`.

If no matching asset exists, the app opens the GitHub Release page instead.

## Notes About Ollama

The installers package Invoice AI itself. Ollama and model downloads are still external because model files are large and users may prefer Ollama, LM Studio, vLLM, llama.cpp, LocalAI, or another OpenAI-compatible server.

For first-time local use:

```powershell
ollama pull qwen3.5:0.8b
```
