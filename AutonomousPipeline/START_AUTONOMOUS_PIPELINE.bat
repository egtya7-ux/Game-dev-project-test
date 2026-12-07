@echo off
chcp 65001 >nul
cd /d "G:\Games-dev\AutonomousPipeline"
start "" "G:\Games-dev\AutonomousPipeline\.venv\Scripts\pythonw.exe" "G:\Games-dev\AutonomousPipeline\run_silent.pyw"
echo AutonomousPipeline started silently in background. Check logs\autonomous_pipeline.log
