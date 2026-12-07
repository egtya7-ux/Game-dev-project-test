@echo off
chcp 65001 >nul
cd /d "G:\Games-dev\AutonomousPipeline"
start "" "G:\Games-dev\AutonomousPipeline\.venv\Scripts\pythonw.exe" "G:\Games-dev\AutonomousPipeline\control_center.py"
echo Studio Control Center started at http://127.0.0.1:8787/
start "" "http://127.0.0.1:8787/"
