@echo off
rem Stop the CoolMessenger dashboard server running in the background.
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' OR Name='python.exe'\" | Where-Object { $_.CommandLine -match 'CoolMessenger\\bot\\(.*\\)?server\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
exit
