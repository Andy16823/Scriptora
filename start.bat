@echo off
setlocal
cd /d "%~dp0" || goto error

if not exist ".venv\Scripts\python.exe" (
    if exist ".venv\skriptora-ready" del ".venv\skriptora-ready"
    if errorlevel 1 goto error
    echo Creating Python environment ...
    python -m venv .venv
    if errorlevel 1 goto error
)

if not exist ".venv\skriptora-ready" (
    echo Installing Skriptora and its dependencies ...
    ".venv\Scripts\python.exe" -m pip install -e .
    if errorlevel 1 goto error
    echo ready > ".venv\skriptora-ready"
    if errorlevel 1 goto error
)

".venv\Scripts\python.exe" -m skriptora
if errorlevel 1 goto error
exit /b 0

:error
echo.
echo Skriptora could not start. Please check the error message above.
pause
exit /b 1
