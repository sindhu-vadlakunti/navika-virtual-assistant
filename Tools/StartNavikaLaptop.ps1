[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw ("NAVIKA Python environment was not found at $pythonPath. " +
           "If this folder was copied from another PC, run Tools\Setup-NavikaEnvironment.ps1 " +
           "(or double-click Setup_NAVIKA.bat) to rebuild it.")
}

$existingListener = Get-NetTCPConnection -LocalPort 8030 -State Listen -ErrorAction SilentlyContinue
if ($existingListener) {
    throw "Port 8030 is already in use. Stop the existing NAVIKA process before starting another one."
}

Write-Host "NAVIKA standalone laptop mode is starting." -ForegroundColor Green
Write-Host "Open http://127.0.0.1:8030/ in Chrome or Edge." -ForegroundColor Cyan
Write-Host "Connect Meta Quest 3 directly to this laptop with a USB data cable." -ForegroundColor Cyan

Push-Location $projectRoot
try {
    & $pythonPath "backend\rag_server.py"
}
finally {
    Pop-Location
}
