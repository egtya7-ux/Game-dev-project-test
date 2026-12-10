@echo off
chcp 65001 >nul
title Game Asset Studio - AutonomousPipeline (google-antigravity SDK)
cd /d "G:\Games-dev\AutonomousPipeline"

echo ============================================================
echo GAME ASSET STUDIO - AUTONOMOUS PIPELINE (v2 - Antigravity SDK)
echo ============================================================
echo.
echo Starting:
echo   1. AutonomousPipeline Supervisor (google-antigravity 0.1.24 + .venv)
echo   2. Silent 24/7 Runner (pythonw.exe) -> logs\autonomous_pipeline.log
echo   3. Legacy Watchdog bridge (if needed via supervisor tools)
echo ============================================================
echo.

start "" "G:\Games-dev\AutonomousPipeline\.venv\Scripts\pythonw.exe" "G:\Games-dev\AutonomousPipeline\run_silent.pyw"
echo [OK] AutonomousPipeline launched silently in background.
echo Logs: G:\Games-dev\AutonomousPipeline\logs\autonomous_pipeline.log
pause
