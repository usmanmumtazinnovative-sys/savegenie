@echo off
setlocal
title Update SaveGenie Local Engine (yt-dlp)
cd /d "%~dp0"

echo.
echo   Updating yt-dlp to the latest version...
echo.

where uv >nul 2>nul
if %errorlevel%==0 (
    uv sync --upgrade-package yt-dlp
    goto :done
)

if exist ".venv\Scripts\pip.exe" (
    .venv\Scripts\pip.exe install -U yt-dlp
    goto :done
)

echo   Run start.bat first to initialize the environment.

:done
echo.
echo   Done! You can now run start.bat.
pause
