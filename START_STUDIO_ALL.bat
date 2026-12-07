@echo off
chcp 65001 >nul
title Games-dev Studio — Unified Launcher
cd /d "G:\Games-dev\AutonomousPipeline"

echo ============================================================
echo   GAMES-DEV STUDIO - UNIFIED SINGLE ENTRY LAUNCHER
echo ============================================================
echo   Usage:
echo     START_STUDIO_ALL.bat              (Core Studio + Open Dashboard)
echo     START_STUDIO_ALL.bat --with-comfyui (Also start ComfyUI 8188)
echo     START_STUDIO_ALL.bat --stop-owned   (Safe shutdown of owned services)
echo ============================================================

"G:\Games-dev\AutonomousPipeline\.venv\Scripts\python.exe" "G:\Games-dev\AutonomousPipeline\start_all_services.py" %*
if errorlevel 1 (
    echo [ERROR] Studio launcher failed. Check G:\Games-dev\AutonomousPipeline\logs\boot_launcher.log
    pause
    exit /b 1
)

if /I "%~1"=="--stop-owned" (
    echo [OK] Owned studio services stopped safely.
    exit /b 0
)

echo [OK] Unified Studio is ready at http://127.0.0.1:8787/
start "" "http://127.0.0.1:8787/"
