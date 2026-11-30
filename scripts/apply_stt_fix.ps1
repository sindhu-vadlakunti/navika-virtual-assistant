<#
Rolls out the offline-STT fix (see docs/ARCHITECTURE.md Section 10) onto
THIS workstation. Run this once on every machine that has NAVIKA already
set up. Safe to re-run.

What it does, in order:
  1. Pulls the latest code from the shared repo (git pull).
  2. Rebuilds media/stt_models/whisper-hinglish-preview-ct2/tokenizer.json
     from the files already on this machine -- no internet access used or
     required, nothing is downloaded.
  3. Tells you to restart NAVIKA so it picks up the fix.

Usage (from PowerShell, in the project folder -- or just double-click this
file if your system runs .ps1 on double-click):
    .\scripts\apply_stt_fix.ps1
#>

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $projectRoot

Write-Host "== NAVIKA STT fix rollout ==" -ForegroundColor Cyan
Write-Host "Project folder: $projectRoot"
Write-Host ""

# --- Step 1: pull latest code -------------------------------------------
Write-Host "[1/3] Pulling latest code (git pull)..." -ForegroundColor Yellow
try {
    git rev-parse --is-inside-work-tree | Out-Null
} catch {
    Write-Host "This folder doesn't look like a git repository. Run this script from inside your NAVIKA project folder." -ForegroundColor Red
    exit 1
}

$pullOutput = git pull 2>&1
Write-Host $pullOutput
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "git pull failed -- see the message above. A common cause is uncommitted local changes blocking the pull (git status will show them). Resolve that, then re-run this script." -ForegroundColor Red
    exit 1
}

# --- Step 2: rebuild tokenizer.json --------------------------------------
Write-Host ""
Write-Host "[2/3] Rebuilding tokenizer.json locally (no internet used)..." -ForegroundColor Yellow
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "Could not find $python -- is the .venv virtual environment set up? (See README section 2.)" -ForegroundColor Red
    exit 1
}

& $python "scripts\build_stt_tokenizer.py"
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "build_stt_tokenizer.py failed -- see the error above." -ForegroundColor Red
    exit 1
}

# --- Step 3: remind to restart --------------------------------------------
Write-Host ""
Write-Host "[3/3] Done on this machine." -ForegroundColor Green
Write-Host ""
Write-Host "If NAVIKA is currently running, double-click Stop_NAVIKA.exe, then Start_NAVIKA.exe again so it picks up the fix." -ForegroundColor Cyan
Write-Host "If it isn't running, just start it normally -- Start_NAVIKA.exe." -ForegroundColor Cyan
