$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

python -m PyInstaller --noconfirm --clean packaging/mysticd.spec
python -m PyInstaller --noconfirm --clean packaging/mystic-ui.spec

Write-Host "Built dist\mysticd\mysticd.exe"
Write-Host "Built dist\mystic-ui\mystic-ui.exe"
