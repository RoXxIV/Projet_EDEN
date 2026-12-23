# Construit EDEN.exe (un seul fichier) à la racine du projet.
# Usage : clic droit > Exécuter avec PowerShell, ou : powershell -ExecutionPolicy Bypass -File build_exe.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) {
    python -m venv .venv
}
.\.venv\Scripts\python -m pip install -q -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -q tests
$root = $PSScriptRoot
.\.venv\Scripts\pyinstaller --noconfirm --clean --onefile --console --name EDEN `
    --add-data "$root\eden\web;eden\web" `
    --add-data "$root\eden\modeles;eden\modeles" `
    --distpath build\dist --workpath build\work --specpath build `
    "$root\launcher.py"
Copy-Item build\dist\EDEN.exe .\EDEN.exe -Force
Write-Host "EDEN.exe prêt : $(Resolve-Path .\EDEN.exe)"
