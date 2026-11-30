@echo off
REM Double-click this file to roll out the offline-STT fix on this
REM workstation. See apply_stt_fix.ps1 in this same folder for what it
REM actually does; this just makes double-click work reliably (many
REM Windows machines open .ps1 files in Notepad instead of running them).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0apply_stt_fix.ps1"
echo.
pause
