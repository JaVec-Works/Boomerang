@echo off
title Boomerang - Install
cd /d "%~dp0"

echo.
echo === Boomerang Save System - Setup ===
echo.

REM Create venv
if not exist ".venv" (
    echo Creating virtual environment...
    python -m venv .venv
)

REM Install dependencies
echo Installing dependencies...
.venv\Scripts\pip install -q -r requirements.txt

echo.
echo === Done. Run "boomerang.bat" to start. ===
echo.
pause   