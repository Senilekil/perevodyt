@echo off
setlocal
cd /d "%~dp0"
if not exist "data\setup\chrome-win64\chrome.exe" (
    echo Chrome for Testing is missing. See GUIDE.ru.md.
    pause
    exit /b 1
)
start "" "%~dp0data\setup\chrome-win64\chrome.exe" "--user-data-dir=%~dp0data\chrome-test-profile" "--load-extension=%~dp0extension" --no-first-run --no-default-browser-check "https://www.youtube.com/"
