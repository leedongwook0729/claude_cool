@echo off
rem Start the CoolMessenger dashboard server in the background (no window) and close this window.
rem If it is already running, it only opens the browser. Use stop_dashboard.bat to stop it.
cd /d "%~dp0.."
start "" pythonw -I "%~dp0..\app\server.py"
exit
