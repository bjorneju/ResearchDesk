@echo off
setlocal EnableDelayedExpansion

:: ============================================================
::  ResearchDesk — Windows Launcher
::  Double-click this file to start the app.
:: ============================================================

set "SCRIPT_DIR=%~dp0"
set "APP_DIR=%SCRIPT_DIR%.."
set "VENV_DIR=%APP_DIR%\venv"
set "REQ_FILE=%APP_DIR%\requirements.txt"
set "PORT=8000"

:: ── 1. Check Python ─────────────────────────────────────────
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Install Python 3.11+ from https://python.org
    echo         Make sure to check "Add Python to PATH" during installation.
    pause
    exit /b 1
)
for /f "tokens=2 delims= " %%v in ('python --version 2^>^&1') do set "PY_VER=%%v"
echo [OK] Python %PY_VER% found.

:: ── 2. Create venv if missing ───────────────────────────────
if not exist "%VENV_DIR%\Scripts\activate.bat" (
    echo [SETUP] Creating virtual environment...
    python -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
    echo [OK] Virtual environment created.
)

:: ── 3. Activate venv ────────────────────────────────────────
call "%VENV_DIR%\Scripts\activate.bat"
echo [OK] Virtual environment activated.

:: ── 4. Install / update requirements ────────────────────────
:: Use a stamp file to avoid re-running pip on every launch.
set "STAMP=%VENV_DIR%\.req_installed"
set "NEEDS_INSTALL=0"

if not exist "%STAMP%" (
    set "NEEDS_INSTALL=1"
) else (
    :: Re-install if requirements.txt is newer than stamp
    for %%A in ("%REQ_FILE%") do set "REQ_DATE=%%~tA"
    for %%A in ("%STAMP%")   do set "STAMP_DATE=%%~tA"
    if "!REQ_DATE!" GTR "!STAMP_DATE!" set "NEEDS_INSTALL=1"
)

if "!NEEDS_INSTALL!"=="1" (
    echo [SETUP] Installing requirements (this may take a moment)...
    pip install -r "%REQ_FILE%" --quiet
    if errorlevel 1 (
        echo [ERROR] pip install failed. Check your internet connection and requirements.txt.
        pause
        exit /b 1
    )
    echo. > "%STAMP%"
    echo [OK] Requirements installed.
) else (
    echo [OK] Requirements up to date.
)

:: ── 5. Check .env exists ────────────────────────────────────
if not exist "%APP_DIR%\.env" (
    echo.
    echo [WARNING] No .env file found.
    echo           Run  scripts\first_time_setup.py  to create one, or copy
    echo           .env.example to .env and fill in your API keys.
    echo.
)

:: ── 6. Open browser after 2-second delay ────────────────────
echo [OK] Starting server on http://localhost:%PORT%
echo      Opening browser in 2 seconds...

:: Launch browser in background after delay
start "" cmd /c "timeout /t 2 /nobreak >nul && start http://localhost:%PORT%"

:: ── 7. Start FastAPI server ──────────────────────────────────
cd /d "%APP_DIR%"
uvicorn main:app --reload --port %PORT%

:: If uvicorn exits (e.g. Ctrl-C), keep the window open briefly
echo.
echo [INFO] Server stopped.
pause
endlocal
