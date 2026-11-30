[CmdletBinding()]
param(
    [ValidateRange(1, 65535)]
    [int]$Port = 8030,

    [switch]$DeepCableCheck
)

$ErrorActionPreference = "Stop"

function Resolve-AdbExecutable {
    $command = Get-Command adb.exe -ErrorAction SilentlyContinue
    if ($command) {
        return $command.Source
    }

    $knownPaths = @(
        "C:\Program Files\Meta Quest Developer Hub\resources\bin\adb.exe",
        "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
    )
    foreach ($candidate in $knownPaths) {
        if (Test-Path -LiteralPath $candidate) {
            return $candidate
        }
    }
    throw "adb.exe was not found. Install the NAVIKA Quest Gateway platform-tools bundle."
}

function Assert-ServerReady {
    try {
        $response = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 5
        if ($null -eq $response) {
            throw "Empty health response"
        }
    }
    catch {
        throw "NAVIKA is not responding on http://127.0.0.1:$Port. Start backend\rag_server.py first."
    }
}

function Get-AuthorizedDevices([string]$AdbPath) {
    $output = & $AdbPath devices -l 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "adb devices failed: $($output -join ' ')"
    }
    $authorized = @($output | Where-Object {
        $_ -match "^\S+\s+device(?:\s|$)" -and $_ -notmatch "^List of devices"
    })
    $unauthorized = @($output | Where-Object { $_ -match "\sunauthorized(?:\s|$)" })
    $offline = @($output | Where-Object { $_ -match "\soffline(?:\s|$)" })
    if ($unauthorized.Count -gt 0) {
        throw "Quest is unauthorized. Put on the headset and accept the USB debugging/RSA prompt."
    }
    if ($offline.Count -gt 0) {
        throw "Quest is offline. Reconnect the USB data cable, unlock the headset, and retry."
    }
    if ($authorized.Count -ne 1) {
        throw "Expected exactly one authorized Quest, but found $($authorized.Count). Check the data cable and Developer Mode."
    }
    return $authorized[0]
}

Assert-ServerReady
Write-Host "NAVIKA server ready on 127.0.0.1:$Port" -ForegroundColor Green

$status = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/quest/status" -TimeoutSec 5
Write-Host "Quest Gateway state: $($status.state) ($($status.diagnostic_code))" -ForegroundColor Cyan
Write-Host $status.diagnostic_message -ForegroundColor Cyan

if ($DeepCableCheck) {
    Write-Warning "Deep cable check is diagnostic-only. Do not run it while Screen Cast is connected."
    $adbPath = Resolve-AdbExecutable
    $device = Get-AuthorizedDevices -AdbPath $adbPath
    Write-Host "Authorized Quest: $device" -ForegroundColor Green
}

Write-Host "NAVIKA Cast state: $($status.navika_cast.cast_state) ($($status.navika_cast.diagnostic_code))" -ForegroundColor Cyan
Write-Host "Use NAVIKA > Screen Cast > Start Cast. The local Quest Gateway owns ADB (USB transport only) and reverse networking; capture runs in the NAVIKA Cast app on the headset." -ForegroundColor Green
