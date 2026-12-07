#!/usr/bin/env python3
"""
Game Asset Studio - Auto Runner
================================
Simple launcher for full automation. Run this before leaving for work.
It will:
1. Start the autonomous daemon (10-min cycles)
2. Start watchdog for live inbox monitoring
3. Keep running until manually stopped

Usage: python auto_run.py
Stop: Ctrl+C
"""

import sys
import subprocess
import time
import signal
import os
from pathlib import Path

ROOT = Path(r"G:\Games-dev\Assets")
PIPE = ROOT / "_Pipeline"

# Ensure we use the correct Python
PYTHON = sys.executable

processes = []

def log(msg: str):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

def start_daemon():
    """Start the unified AutonomousPipeline Supervisor (google-antigravity SDK 0.1.24)."""
    log("Starting AutonomousPipeline Supervisor (SDK 0.1.24)...")
    venv_py = Path(r"G:\Games-dev\AutonomousPipeline\.venv\Scripts\python.exe")
    sup_py = Path(r"G:\Games-dev\AutonomousPipeline\supervisor.py")
    exe = str(venv_py if venv_py.exists() else sys.executable)
    proc = subprocess.Popen(
        [exe, str(sup_py), "--daemon"],
        cwd=str(sup_py.parent),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        encoding='utf-8'
    )
    return proc

def start_watchdog():
    """Start watchdog for live inbox monitoring."""
    log("Starting Watchdog (live inbox monitoring)...")
    # Watchdog will be a simple Python script that monitors the inbox
    proc = subprocess.Popen(
        [sys.executable, str(PIPE / "watchdog_inbox.py")],
        cwd=str(PIPE),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        encoding='utf-8'
    )
    return proc

def stream_output(proc, prefix):
    """Stream subprocess output with prefix."""
    for line in proc.stdout:
        print(f"[{prefix}] {line.rstrip()}")

def signal_handler(sig, frame):
    log("Shutting down...")
    for proc in processes:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
    sys.exit(0)

def main():
    import time
    import threading
    
    log("=" * 60)
    log("GAME ASSET STUDIO - FULL AUTOMATION STARTING")
    log("=" * 60)
    log(f"Root: {ROOT}")
    log(f"Python: {sys.executable}")
    log("Press Ctrl+C to stop all processes")
    log("-" * 60)
    
    # Start daemon
    daemon_proc = start_daemon()
    processes.append(("Daemon", daemon_proc))
    time.sleep(2)
    
    # Check if daemon started successfully
    if daemon_proc.poll() is not None:
        log(f"[ERROR] Daemon failed to start! Exit code: {daemon_proc.returncode}")
        return 1
    
    log("[OK] Autonomous Daemon started (10-min cycles)")
    
    # Start watchdog
    try:
        watchdog_proc = start_watchdog()
        processes.append(("Watchdog", watchdog_proc))
        log("[OK] Watchdog started (live inbox monitoring)")
    except Exception as e:
        log(f"[WARN] Watchdog failed to start: {e}")
    
    log("-" * 60)
    log("AUTOMATION RUNNING - System will:")
    log("  • Process inbox every 10 minutes (daemon)")
    log("  • Monitor inbox LIVE for new files (watchdog)")
    log("  • Classify with Hybrid AI (Local + FileOrganizer + SenseTree)")
    log("  • Extract AI metadata from images")
    log("  • Perceptual dedup before ingestion")
    log("  • Auto-tag, categorize, and index to knowledge.db")
    log("  • Rebuild GALLERY.html when needed")
    log("  • Rollback capability via undo_ledger")
    log("-" * 60)
    log("System ready. You can go to work. Press Ctrl+C to stop.")
    log("-" * 60)
    
    # Stream daemon output
    def stream_daemon():
        for line in processes[0][1].stdout:
            if line.strip():
                print(f"[Daemon] {line.rstrip()}")
    
    daemon_thread = threading.Thread(target=stream_daemon, daemon=True)
    daemon_thread.start()
    
    # Keep main thread alive
    try:
        while True:
            time.sleep(10)
            # Check if processes are still alive
            for name, proc in processes:
                if proc.poll() is not None:
                    log(f"[WARN] {name} exited with code {proc.returncode}")
                    # Restart if needed
                    if name == "Daemon":
                        log("[RESTART] Restarting AutonomousPipeline Supervisor...")
                        new_proc = start_daemon()
                        processes[0] = ("Daemon", new_proc)
    except KeyboardInterrupt:
        log("\n[STOP] Shutdown requested...")
    finally:
        for name, proc in processes:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                log(f"[STOP] {name} terminated")

if __name__ == "__main__":
    import time
    main()