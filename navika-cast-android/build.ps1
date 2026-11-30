<#
.SYNOPSIS
    Builds the NAVIKA Cast Android app offline using the JDK, Android SDK and Gradle that ship
    inside a Unity Editor install (no standalone Android SDK needed).

.DESCRIPTION
    -Flavor probe   Gate G1 measurement APK (com.navika.cast.probe, debug-signed).
                    Output: Tools/quest-cast/navika-cast-probe.apk (+ .json)
    -Flavor cast    Production cast APK (com.navika.cast, release-signed).
                    Output: Tools/quest-cast/navika-cast.apk (+ .json)
                    Requires the release key (see tools/new-signing-key.ps1); fails without it.
    -Flavor cast -DevSigned
                    Same app, signed with the local Android debug key, for development before
                    the release key exists. Marked "signing": "debug" in the .json. Switching a
                    headset to the release-signed build later needs one uninstall, which the
                    gateway does automatically.

    Unity location: $env:NAVIKA_UNITY_ANDROID (an ...\Editor\Data\PlaybackEngines\AndroidPlayer
    folder) or -UnityAndroidPlayer, otherwise the newest Unity Hub editor that has a complete
    Android toolchain.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File navika-cast-android\build.ps1 -Flavor probe -Install
#>
[CmdletBinding()]
param(
    [ValidateSet('probe', 'cast')]
    [string]$Flavor = 'probe',
    [switch]$Install,
    [switch]$DevSigned,
    [string]$UnityAndroidPlayer = $env:NAVIKA_UNITY_ANDROID
)

$ErrorActionPreference = 'Stop'
$ProjectDir = $PSScriptRoot
$RepoRoot = Split-Path $ProjectDir -Parent
$OutDir = Join-Path $RepoRoot 'Tools\quest-cast'
$CompileSdk = 'android-34'
$BuildTools = '36.0.0'

function Fail([string]$Message) {
    Write-Host "BUILD FAILED: $Message" -ForegroundColor Red
    exit 1
}

function Test-AndroidPlayer([string]$Dir) {
    return (Test-Path (Join-Path $Dir 'OpenJDK\bin\java.exe')) -and
           (Test-Path (Join-Path $Dir "SDK\platforms\$CompileSdk")) -and
           (Test-Path (Join-Path $Dir "SDK\build-tools\$BuildTools")) -and
           (Test-Path (Join-Path $Dir 'Tools\gradle\lib'))
}

# --- locate Unity's Android toolchain ------------------------------------------------------
if ($UnityAndroidPlayer) {
    if (-not (Test-AndroidPlayer $UnityAndroidPlayer)) {
        Fail "'$UnityAndroidPlayer' is not a complete Unity AndroidPlayer folder (needs OpenJDK, SDK $CompileSdk, build-tools $BuildTools, Tools\gradle)."
    }
} else {
    $hub = Join-Path $env:ProgramFiles 'Unity\Hub\Editor'
    $candidates = @(Get-ChildItem $hub -Directory -ErrorAction SilentlyContinue |
        Sort-Object Name -Descending |
        ForEach-Object { Join-Path $_.FullName 'Editor\Data\PlaybackEngines\AndroidPlayer' } |
        Where-Object { Test-AndroidPlayer $_ })
    if ($candidates.Count -eq 0) {
        Fail "No Unity editor with Android Build Support found under '$hub'. Install the Android module in Unity Hub or set NAVIKA_UNITY_ANDROID."
    }
    $UnityAndroidPlayer = $candidates[0]
}

$JavaHome = Join-Path $UnityAndroidPlayer 'OpenJDK'
$Java = Join-Path $JavaHome 'bin\java.exe'
$SdkDir = Join-Path $UnityAndroidPlayer 'SDK'
$Launcher = Get-ChildItem (Join-Path $UnityAndroidPlayer 'Tools\gradle\lib') -Filter 'gradle-launcher-*.jar' | Select-Object -First 1
if (-not $Launcher) { Fail "gradle-launcher jar not found in $UnityAndroidPlayer\Tools\gradle\lib" }

Write-Host "Unity Android toolchain: $UnityAndroidPlayer"
Write-Host "Gradle launcher:         $($Launcher.Name)"

# --- signing guard (cast only) --------------------------------------------------------------
if ($Flavor -eq 'cast' -and -not $DevSigned) {
    $signing = if ($env:NAVIKA_CAST_SIGNING) { $env:NAVIKA_CAST_SIGNING } else { Join-Path $env:USERPROFILE '.navika\signing\navika-cast.properties' }
    if (-not (Test-Path $signing)) {
        Fail "Release signing key not configured. Expected '$signing'. Restore it from the offline backup, or create it ONCE with navika-cast-android\tools\new-signing-key.ps1 (see docs/QUEST_CAST.md)."
    }
}

# --- build ---------------------------------------------------------------------------------
$sdkEscaped = $SdkDir.Replace('\', '\\').Replace(':', '\:')
[IO.File]::WriteAllText((Join-Path $ProjectDir 'local.properties'), "sdk.dir=$sdkEscaped`n", (New-Object Text.UTF8Encoding $false))

$env:JAVA_HOME = $JavaHome
$env:ANDROID_HOME = $SdkDir
$env:ANDROID_SDK_ROOT = $SdkDir

$debugSigned = ($Flavor -eq 'probe') -or $DevSigned
$buildType = if ($debugSigned) { 'debug' } else { 'release' }
$task = 'assemble' + (Get-Culture).TextInfo.ToTitleCase($Flavor) + (Get-Culture).TextInfo.ToTitleCase($buildType)

# --no-daemon: do not leave a background Gradle JVM running after the build.
& $Java -Xmx64m -cp $Launcher.FullName org.gradle.launcher.GradleMain --offline --no-daemon -p $ProjectDir $task
if ($LASTEXITCODE -ne 0) { Fail "Gradle task $task exited with $LASTEXITCODE" }

$apk = Get-ChildItem (Join-Path $ProjectDir "app\build\outputs\apk\$Flavor\$buildType") -Filter '*.apk' | Select-Object -First 1
if (-not $apk) { Fail "APK not found under app\build\outputs\apk\$Flavor\$buildType" }

# --- publish + metadata --------------------------------------------------------------------
New-Item -ItemType Directory -Force $OutDir | Out-Null
$baseName = if ($Flavor -eq 'probe') { 'navika-cast-probe' } else { 'navika-cast' }
$destApk = Join-Path $OutDir "$baseName.apk"
Copy-Item $apk.FullName $destApk -Force

$props = @{}
Get-Content (Join-Path $ProjectDir 'gradle.properties') | ForEach-Object {
    if ($_ -match '^\s*([A-Za-z0-9_.]+)\s*=\s*(.*)$') { $props[$Matches[1]] = $Matches[2].Trim() }
}
$package = if ($Flavor -eq 'probe') { 'com.navika.cast.probe' } else { 'com.navika.cast' }
$meta = [ordered]@{
    package      = $package
    flavor       = $Flavor
    version_code = [int]$props['navikaCastVersionCode']
    version_name = $props['navikaCastVersionName'] + $(if ($Flavor -eq 'probe') { '-probe' } else { '' })
    sha256       = (Get-FileHash $destApk -Algorithm SHA256).Hash.ToLowerInvariant()
    protocol     = $(if ($Flavor -eq 'probe') { 'probe' } else { 'NCP/1' })
    signing      = $(if ($debugSigned) { 'debug' } else { 'release' })
    built_at     = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
}
[IO.File]::WriteAllText((Join-Path $OutDir "$baseName.json"), ($meta | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))
Write-Host "Built $destApk ($($meta.version_name), sha256 $($meta.sha256.Substring(0, 12))...)" -ForegroundColor Green

# --- optional install ----------------------------------------------------------------------
if ($Install) {
    $adb = if ($env:NAVIKA_ADB_PATH) { $env:NAVIKA_ADB_PATH } else { Join-Path $SdkDir 'platform-tools\adb.exe' }
    & $adb install -r $destApk
    if ($LASTEXITCODE -ne 0) { Fail "adb install failed ($LASTEXITCODE). Is exactly one Quest connected and authorised?" }
    Write-Host "Installed $package" -ForegroundColor Green
}
