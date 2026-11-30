<#
Prepares THIS copy of the NAVIKA project folder to run on THIS machine.

Run this once after copying (or cloning) the project onto a new PC, or any
time Start_NAVIKA.exe reports that the Python environment was not found.

Everything NAVIKA itself reads -- models, data, vector DB, web assets -- is
already resolved relative to this project folder, so the folder can live
anywhere under any name. The one thing that cannot travel with a folder copy
is .venv: a Python virtual environment hardcodes the absolute path of both
the Python installation that created it and the folder it was created in
(see .venv\pyvenv.cfg), so a copied .venv keeps pointing at the old PC and
fails as soon as it is launched. This script rebuilds it in place.

What it does, in order:
  1. Locates a Python 3.13 installation on this machine.
  2. Checks the existing .venv and rebuilds it if it belongs to another
     machine or folder (you are asked before anything is deleted).
  3. Installs the pinned Python dependencies from requirements.txt.
  4. Installs the Node dependencies for the Quest screen-cast gateway
     (node_modules is likewise never copied between machines).
  5. Runs scripts\verify_setup.py to confirm the result.

Usage (PowerShell, from anywhere):
    .\Tools\Setup-NavikaEnvironment.ps1
    .\Tools\Setup-NavikaEnvironment.ps1 -Force        # no confirmation prompts
    .\Tools\Setup-NavikaEnvironment.ps1 -SkipNode     # Python environment only
#>

[CmdletBinding()]
param(
    [switch]$Force,
    [switch]$SkipNode
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$venvPath = Join-Path $projectRoot ".venv"
$venvPython = Join-Path $venvPath "Scripts\python.exe"

Write-Host "== NAVIKA environment setup ==" -ForegroundColor Cyan
Write-Host "Project folder: $projectRoot"
Write-Host ""

# --- Step 1: find Python 3.13 on this machine ----------------------------
Write-Host "[1/5] Locating Python 3.13..." -ForegroundColor Yellow

function Get-PythonVersion($exe, $prefixArgs) {
    try {
        $output = & $exe @prefixArgs "-c" "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -eq 0) { return ($output | Select-Object -Last 1).Trim() }
    } catch { }
    return $null
}

$basePython = $null
$basePythonArgs = @()

$launcher = (Get-Command "py" -ErrorAction SilentlyContinue)
if ($launcher) {
    if ((Get-PythonVersion $launcher.Source @("-3.13")) -eq "3.13") {
        $basePython = $launcher.Source
        $basePythonArgs = @("-3.13")
    }
}

if (-not $basePython) {
    # Skip a "python" that resolves to this project's own .venv (it is on PATH
    # whenever the environment is activated) -- a venv cannot rebuild itself,
    # and the whole point here may be that this one is broken.
    $python = (Get-Command "python" -ErrorAction SilentlyContinue)
    if ($python -and -not $python.Source.StartsWith($venvPath, [System.StringComparison]::OrdinalIgnoreCase)) {
        if ((Get-PythonVersion $python.Source @()) -eq "3.13") {
            $basePython = $python.Source
        }
    }
}

if (-not $basePython) {
    Write-Host ""
    Write-Host "Python 3.13 (64-bit) was not found on this PC." -ForegroundColor Red
    Write-Host "Install it from https://www.python.org/downloads/release/python-3130/ ," -ForegroundColor Red
    Write-Host "tick 'Add Python to PATH' during installation, then re-run this script." -ForegroundColor Red
    exit 1
}
Write-Host "      Using: $basePython $($basePythonArgs -join ' ')"

# --- Step 2: check / rebuild .venv ---------------------------------------
Write-Host ""
Write-Host "[2/5] Checking the virtual environment (.venv)..." -ForegroundColor Yellow

$venvIsUsable = $false
if (Test-Path -LiteralPath $venvPython) {
    # A venv copied from another PC still has python.exe sitting there, so
    # existence proves nothing -- it has to actually run, and it has to
    # believe it lives in THIS folder.
    try {
        $reportedPrefix = & $venvPython "-c" "import sys; print(sys.prefix)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $reportedPrefix) {
            $reportedPrefix = ($reportedPrefix | Select-Object -Last 1).Trim()
            if ($reportedPrefix -and
                ([System.IO.Path]::GetFullPath($reportedPrefix).TrimEnd('\') -ieq
                 [System.IO.Path]::GetFullPath($venvPath).TrimEnd('\'))) {
                $venvIsUsable = $true
            }
        }
    } catch { }
}

if ($venvIsUsable) {
    Write-Host "      Existing .venv belongs to this folder and runs -- keeping it."
} else {
    if (Test-Path -LiteralPath $venvPath) {
        Write-Host "      The existing .venv was built on another PC (or in another" -ForegroundColor Yellow
        Write-Host "      folder) and cannot be used here. It has to be rebuilt." -ForegroundColor Yellow
        if (-not $Force) {
            $answer = Read-Host "      Delete '$venvPath' and rebuild it? [y/N]"
            if ($answer -notmatch '^[Yy]') {
                Write-Host "Cancelled -- nothing was changed." -ForegroundColor Red
                exit 1
            }
        }
        Write-Host "      Removing the unusable .venv..."
        Remove-Item -LiteralPath $venvPath -Recurse -Force
    }

    Write-Host "      Creating a fresh .venv..."
    & $basePython @basePythonArgs "-m" "venv" $venvPath
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Could not create the virtual environment -- see the error above." -ForegroundColor Red
        exit 1
    }
}

# --- Step 3: Python dependencies -----------------------------------------
Write-Host ""
Write-Host "[3/5] Installing Python dependencies (this downloads several GB the first time)..." -ForegroundColor Yellow
& $venvPython "-m" "pip" "install" "--upgrade" "pip"
if ($LASTEXITCODE -ne 0) {
    Write-Host "pip could not be upgraded -- see the error above." -ForegroundColor Red
    exit 1
}
& $venvPython "-m" "pip" "install" "-r" (Join-Path $projectRoot "requirements.txt")
if ($LASTEXITCODE -ne 0) {
    Write-Host "Dependency installation failed -- see the error above." -ForegroundColor Red
    exit 1
}

# --- Step 4: Node dependencies -------------------------------------------
Write-Host ""
if ($SkipNode) {
    Write-Host "[4/5] Skipping Node dependencies (-SkipNode)." -ForegroundColor Yellow
} else {
    Write-Host "[4/5] Installing Node dependencies for the Quest screen-cast gateway..." -ForegroundColor Yellow
    if (-not (Get-Command "npm.cmd" -ErrorAction SilentlyContinue)) {
        Write-Host "      npm was not found on PATH -- skipping. Install Node.js LTS and re-run" -ForegroundColor Yellow
        Write-Host "      this script if you need Screen Cast / Quest support." -ForegroundColor Yellow
    } else {
        Push-Location (Join-Path $projectRoot "screen_copy_web")
        try {
            & npm.cmd ci
            if ($LASTEXITCODE -ne 0) {
                Write-Host "      npm ci failed in screen_copy_web -- Screen Cast may not work." -ForegroundColor Yellow
            }
        } finally {
            Pop-Location
        }
    }
}

# --- Step 5: verify -------------------------------------------------------
Write-Host ""
Write-Host "[5/5] Verifying the setup..." -ForegroundColor Yellow
& $venvPython (Join-Path $projectRoot "scripts\verify_setup.py")
$verifyExitCode = $LASTEXITCODE

Write-Host ""
if ($verifyExitCode -eq 0) {
    Write-Host "NAVIKA is ready on this machine." -ForegroundColor Green
    Write-Host "Double-click Start_NAVIKA.exe in the project folder to launch it." -ForegroundColor Cyan
} else {
    Write-Host "The Python environment is built, but verification reported missing items" -ForegroundColor Yellow
    Write-Host "(listed above). Model weights under media\ are not part of a Git clone --" -ForegroundColor Yellow
    Write-Host "copy them in as described in README section 4, then re-run:" -ForegroundColor Yellow
    Write-Host "    .\.venv\Scripts\python.exe scripts\verify_setup.py" -ForegroundColor Cyan
}
exit $verifyExitCode
