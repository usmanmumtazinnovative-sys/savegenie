@echo off
setlocal
title SaveGenie Local - http://127.0.0.1:8000
cd /d "%~dp0"

echo.
echo   ==============================================
echo    Starting SaveGenie Local...
echo    Browser will open at http://127.0.0.1:8000
echo    Press Ctrl+C in this window to stop.
echo   ==============================================
echo.

where uv >nul 2>nul
if %errorlevel%==0 (
    uv run app.py --open
    goto :done
)

where python >nul 2>nul
if %errorlevel%==0 (
    if not exist ".venv\Scripts\python.exe" (
        echo   Setting up local virtual environment (first run only)...
        python -m venv .venv
        .venv\Scripts\pip.exe install -r requirements.txt
    )
    .venv\Scripts\python.exe app.py --open
    goto :done
)

where py >nul 2>nul
if %errorlevel%==0 (
    if not exist ".venv\Scripts\python.exe" (
        echo   Setting up local virtual environment (first run only)...
        py -3 -m venv .venv
        .venv\Scripts\pip.exe install -r requirements.txt
    )
    .venv\Scripts\python.exe app.py --open
    goto :done
)

echo   [ERROR] Neither 'uv' nor 'python' was found on this PC.
echo   Quick 1-command install (PowerShell):
echo       winget install astral-sh.uv
echo   Then double-click start.bat again!
pause
exit /b 1

:done
if errorlevel 1 (
    echo.
    echo   [ERROR] SaveGenie Local exited unexpectedly.
    pause
)
