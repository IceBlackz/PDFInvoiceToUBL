param(
    [string]$Python = "py",
    [string]$PythonVersion = "3.14",
    [string]$Version = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $RepoRoot

function Invoke-Checked {
    param(
        [string]$FilePath,
        [string[]]$Arguments
    )
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$FilePath exited with code $LASTEXITCODE"
    }
}

if ($Python -eq "py") {
    $PythonArgs = @("-$PythonVersion")
} else {
    $PythonArgs = @()
}

if (-not $Version) {
    $Version = (& $Python @PythonArgs -c "from app_config import APP_VERSION; print(APP_VERSION)").Trim()
    if ($LASTEXITCODE -ne 0) {
        throw "$Python exited with code $LASTEXITCODE"
    }
}

Invoke-Checked $Python ($PythonArgs + @("-m", "pip", "install", "--upgrade", "pip"))
Invoke-Checked $Python ($PythonArgs + @("-m", "pip", "install", "-r", "requirements.txt", "-r", "requirements-build.txt"))
Invoke-Checked $Python ($PythonArgs + @("-m", "PyInstaller", "packaging\invoice_ai.spec", "--clean", "--noconfirm"))

$iscc = Get-Command ISCC.exe -ErrorAction SilentlyContinue
if (-not $iscc) {
    $isccPath = "$env:ProgramFiles\Inno Setup 7", "${env:ProgramFiles(x86)}\Inno Setup 7", "${env:ProgramFiles(x86)}\Inno Setup 6" |
        ForEach-Object { Join-Path $_ "ISCC.exe" } | Where-Object { Test-Path $_ } | Select-Object -First 1
} else {
    $isccPath = $iscc.Source
}
if (-not $isccPath) {
    throw "Inno Setup compiler (ISCC.exe) was not found. Install it from https://jrsoftware.org/isinfo.php."
}

New-Item -ItemType Directory -Force -Path release | Out-Null
Invoke-Checked $isccPath @("/DAppVersion=$Version", "packaging\windows\InvoiceAI.iss")

Write-Host "Built release\InvoiceAI-$Version-windows-x64-setup.exe"
