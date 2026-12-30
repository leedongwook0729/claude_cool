@echo off
rem Build a shareable zip (program files only, from the last git commit) on the Desktop.
rem Only files committed to git are packed, plus google_client.json (the Google app key, NOT your login)
rem so colleagues can log in without setting it up. Give this zip only to people you know.
cd /d "%~dp0.."
set "PATH=%PATH%;C:\Program Files\Git\cmd"
for /f "usebackq delims=" %%D in (`powershell -NoProfile -Command "[Environment]::GetFolderPath('Desktop')"`) do set "DESK=%%D"
set "KEY="
if exist google_client.json set "KEY=--add-file=google_client.json"
git archive --format=zip --prefix=coolmessenger-dashboard/ %KEY% -o "%DESK%\coolmessenger-dashboard.zip" HEAD
if errorlevel 1 (echo Failed. Is git installed? & pause & exit /b 1)
echo Created: %DESK%\coolmessenger-dashboard.zip
if defined KEY (echo Google key included. Add each colleague's Gmail as a test user first.) else (echo Google key NOT included: google_client.json not found.)
pause
