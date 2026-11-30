@echo off
REM Double-click this after copying the NAVIKA folder onto a new PC.
REM It rebuilds the machine-specific parts (.venv, node_modules) that cannot
REM travel with a folder copy, then verifies the result.
REM %~dp0 is this file's own folder, so the project can live anywhere.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Tools\Setup-NavikaEnvironment.ps1" %*
echo.
pause
