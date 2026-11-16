param(
    [switch]$SkipPyInstaller
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

if (-not $SkipPyInstaller) {
    $pyinstaller = "C:\Antigravity\.venv\Scripts\pyinstaller.exe"
    if (-not (Test-Path $pyinstaller)) {
        $pyinstaller = "pyinstaller"
    }
    Write-Host "Building HomeCarePortal.exe with PyInstaller..." -ForegroundColor Cyan
    & $pyinstaller --noconfirm HomeCarePortal.spec
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed with exit code $LASTEXITCODE"
    }
}

$isccCandidates = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
    "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe"
)
$iscc = $isccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $iscc) {
    Write-Warning "Inno Setup 6 (ISCC.exe) was not found. HomeCarePortal.exe is ready at dist\HomeCarePortal.exe; install Inno Setup 6 and re-run installer\build_installer.ps1 to compile the Setup .exe."
    exit 0
}

Write-Host "Compiling Windows Setup installer via $iscc..." -ForegroundColor Cyan
& $iscc (Join-Path $PSScriptRoot "HomeCarePortal.iss")
if ($LASTEXITCODE -ne 0) {
    throw "ISCC.exe failed with exit code $LASTEXITCODE"
}

Write-Host "Installer built successfully in dist\installer\" -ForegroundColor Green
