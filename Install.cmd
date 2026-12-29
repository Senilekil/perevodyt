@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
echo Perevodyt 0.1.0 / Windows x64
echo Setup uses WinGet for missing Python 3.12, Deno and Ollama.
echo Downloads local AI models. Allow about 25 GB of free disk space.
if exist ".venv\Scripts\python.exe" goto install
call :findpython
if defined PYCMD goto venv
where winget >nul 2>nul || goto nopython
winget install -e --id Python.Python.3.12 --source winget --scope user --architecture x64
call :findpython
if not defined PYCMD goto nopython
:venv
%PYCMD% -m venv .venv || goto failed
:install
".venv\Scripts\python.exe" -u launch.py install
if errorlevel 1 goto failed
echo.
echo Open chrome://extensions and load the unpacked extension folder.
echo Next time run Start.cmd
pause
exit /b 0
:findpython
set "PYCMD="
for %%V in (3.12 3.11) do (
    py -%%V -c "import sys; assert sys.maxsize>2**32" >nul 2>nul && (
        set "PYCMD=py -%%V"
        exit /b 0
    )
)
for %%V in (312 311) do (
    if exist "%LocalAppData%\Programs\Python\Python%%V\python.exe" (
        set PYCMD="%LocalAppData%\Programs\Python\Python%%V\python.exe"
        exit /b 0
    )
)
python -c "import sys; assert sys.version_info[:2] in [(3,11),(3,12)] and sys.maxsize>2**32" >nul 2>nul && set "PYCMD=python"
exit /b 0
:nopython
echo Install Python 3.12 x64 from python.org and run Install.cmd again.
:failed
echo Setup did not complete. Fix the problem above, then retry Install.cmd.
pause
exit /b 1
