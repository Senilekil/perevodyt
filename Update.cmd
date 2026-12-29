@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" (
    echo Run Install.cmd first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -u launch.py update
if errorlevel 1 (
    pause
    exit /b 1
)
pause
