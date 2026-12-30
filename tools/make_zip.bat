@echo off
rem Build a shareable zip (program files only, from the last git commit) on the Desktop.
rem Secrets and message data are never included: only files committed to git are packed.
cd /d "%~dp0.."
set "PATH=%PATH%;C:\Program Files\Git\cmd"
for /f "usebackq delims=" %%D in (`powershell -NoProfile -Command "[Environment]::GetFolderPath('Desktop')"`) do set "DESK=%%D"
git archive --format=zip --prefix=coolmessenger-dashboard/ -o "%DESK%\coolmessenger-dashboard.zip" HEAD
if errorlevel 1 (echo Failed. Is git installed? & pause & exit /b 1)
echo Created: %DESK%\coolmessenger-dashboard.zip
pause
