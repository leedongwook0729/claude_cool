@echo off
rem CoolMessenger dashboard installer. Double-click to run (no admin rights needed).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install.ps1"
echo.
pause
