param(
    [string]$PythonVersion = "3.14"
)

$ErrorActionPreference = "Stop"

Write-Host "Invoice AI setup" -ForegroundColor Cyan
Write-Host "Using Python $PythonVersion via the Windows Python Launcher."

if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    Write-Error "The Python Launcher 'py' was not found. Install Python $PythonVersion from python.org and enable the launcher."
}

py -$PythonVersion --version
py -$PythonVersion -m venv --clear .venv

& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt

Write-Host ""
Write-Host "Done. Start the app with:" -ForegroundColor Green
Write-Host "  .\.venv\Scripts\Activate.ps1"
Write-Host "  python gui_qt.py"
