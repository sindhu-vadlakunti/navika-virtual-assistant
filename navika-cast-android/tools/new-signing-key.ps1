<#
.SYNOPSIS
    Creates the NAVIKA Cast release signing key ONCE, outside the repository.

.DESCRIPTION
    Every release build of com.navika.cast must be signed with the same key, or headsets
    already running it need an uninstall before updating. Run this once for the product,
    then copy the resulting folder to the offline backup location. Never commit it.

    Creates:  %USERPROFILE%\.navika\signing\navika-cast.jks         (keystore, alias navika-cast)
              %USERPROFILE%\.navika\signing\navika-cast.properties  (read by app/build.gradle)
    Refuses to run if either file already exists.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File navika-cast-android\tools\new-signing-key.ps1
#>
[CmdletBinding()]
param(
    [string]$Dir = (Join-Path $env:USERPROFILE '.navika\signing'),
    [string]$UnityAndroidPlayer = $env:NAVIKA_UNITY_ANDROID
)
$ErrorActionPreference = 'Stop'

$keystore = Join-Path $Dir 'navika-cast.jks'
$props = Join-Path $Dir 'navika-cast.properties'
if ((Test-Path $keystore) -or (Test-Path $props)) {
    Write-Host "A NAVIKA Cast signing key already exists in $Dir. Not overwriting it." -ForegroundColor Yellow
    exit 1
}

if (-not $UnityAndroidPlayer) {
    $UnityAndroidPlayer = Get-ChildItem (Join-Path $env:ProgramFiles 'Unity\Hub\Editor') -Directory -ErrorAction SilentlyContinue |
        Sort-Object Name -Descending |
        ForEach-Object { Join-Path $_.FullName 'Editor\Data\PlaybackEngines\AndroidPlayer' } |
        Where-Object { Test-Path (Join-Path $_ 'OpenJDK\bin\keytool.exe') } | Select-Object -First 1
}
$keytool = Join-Path $UnityAndroidPlayer 'OpenJDK\bin\keytool.exe'
if (-not (Test-Path $keytool)) { Write-Host "keytool not found (needs Unity Android Build Support)." -ForegroundColor Red; exit 1 }

$secure = Read-Host 'Choose a keystore password (min 8 characters)' -AsSecureString
$password = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
if ($password.Length -lt 8) { Write-Host 'Password too short.' -ForegroundColor Red; exit 1 }

New-Item -ItemType Directory -Force $Dir | Out-Null
& $keytool -genkeypair -v -keystore $keystore -alias navika-cast -keyalg RSA -keysize 3072 -validity 10000 `
    -storepass $password -keypass $password -dname 'CN=NAVIKA Cast, O=Edgeforce Solution Pvt Ltd'
if ($LASTEXITCODE -ne 0) { Write-Host 'keytool failed.' -ForegroundColor Red; exit 1 }

$content = "storeFile=navika-cast.jks`nstorePassword=$password`nkeyAlias=navika-cast`nkeyPassword=$password`n"
[IO.File]::WriteAllText($props, $content, (New-Object Text.UTF8Encoding $false))

Write-Host "Created $keystore" -ForegroundColor Green
Write-Host 'BACK IT UP NOW: copy the whole folder below to two offline locations (e.g. an encrypted' -ForegroundColor Yellow
Write-Host "USB drive kept by the project lead and the deployment archive): $Dir" -ForegroundColor Yellow
Write-Host 'Losing it means headsets need an uninstall before the next NAVIKA Cast update.' -ForegroundColor Yellow
