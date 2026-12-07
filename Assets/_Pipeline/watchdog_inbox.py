#!/usr/bin/env python3
"""
Watchdog Inbox Monitor - Live File System Monitoring
=====================================================
Monitors 00_Inbox_Downloads for new files/folders and triggers
immediate processing via process_inbox_downloads.py

Uses watchdog library for cross-platform file system events.
"""

import sys
import time
import subprocess
import threading
from pathlib import Path
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileCreatedEvent, DirCreatedEvent, FileMovedEvent

ROOT = Path(r"G:\Games-dev\Assets")
PROJECT_ROOT = ROOT.parent
AUTONOMOUS_PIPELINE = PROJECT_ROOT / "AutonomousPipeline"
if str(AUTONOMOUS_PIPELINE) not in sys.path:
    sys.path.insert(0, str(AUTONOMOUS_PIPELINE))

from tools.inbox_policy import inbox_auto_processing_enabled

INBOX = Path(r"G:\Games-dev\Assets\00_Inbox_Downloads")
PIPE = Path(r"G:\Games-dev\Assets\_Pipeline")
PYTHON = sys.executable

# Debounce to avoid multiple triggers for same operation
last_trigger = {}
DEBOUNCE_SECONDS = 5

class InboxEventHandler(FileSystemEventHandler):
    """Handles file system events in the inbox."""
    
    def __init__(self):
        self.processing_lock = threading.Lock()
        self.pending = set()
        self.process_timer = None
    
    def should_process(self, event_type: str, path: Path) -> bool:
        """Check if this event should trigger processing."""
        # Ignore temporary/hidden files
        name = path.name
        if name.startswith('.') or name.endswith('.crdownload'):
            return False
        if name in {'README_INBOX.txt', 'report.md', 'selection.json', 'Site-background-dark'}:
            return False
        
        # Only care about directories and archive files
        if path.is_dir():
            return True
        if path.suffix.lower() in ('.zip', '.rar', '.7z', '.gma', '.iso', '.fbx', '.obj', '.gltf', '.glb', '.blend'):
            return True
        return False
    
    def debounced_trigger(self, path: Path):
        """Debounce triggers to avoid multiple rapid calls."""
        now = time.time()
        key = str(path)
        
        if key in last_trigger and (now - last_trigger[key]) < DEBOUNCE_SECONDS:
            return
        
        last_trigger[key] = now
        self.schedule_processing()
    
    def schedule_processing(self):
        """Schedule processing after a short delay to batch events."""
        if self.process_timer:
            self.process_timer.cancel()
        self.process_timer = threading.Timer(3.0, self.run_processing)
        self.process_timer.start()
    
    def run_processing(self):
        """Run ingestion only after the shared policy explicitly enables it."""
        if not inbox_auto_processing_enabled():
            print(
                f"[{time.strftime('%H:%M:%S')}] [Watchdog] Automatic processing is disabled; "
                "inbox remains untouched (monitor-only mode).",
                flush=True,
            )
            return

        print(f"[{time.strftime('%H:%M:%S')}] [Watchdog] Triggering inbox processing...", flush=True)
        try:
            result = subprocess.run(
                [sys.executable, str(Path(r"G:\Games-dev\Assets\_Pipeline\process_inbox_downloads.py"))],
                cwd=r"G:\Games-dev\Assets\_Pipeline",
                capture_output=True,
                text=True,
                timeout=600,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            )
            if result.returncode == 0:
                print(f"[{time.strftime('%H:%M:%S')}] [Watchdog] Processing completed successfully", flush=True)
            else:
                print(f"[Watchdog] Processing failed: {result.stderr[:200]}", flush=True)
        except subprocess.TimeoutExpired:
            print("[Watchdog] Processing timed out", flush=True)
        except Exception as e:
            print(f"[Watchdog] Error: {e}", flush=True)
    
    def on_created(self, event):
        if event.is_directory:
            path = Path(event.src_path)
            if self.should_process("dir_created", path):
                print(f"[Watchdog] New directory detected: {event.src_path}", flush=True)
                self.debounced_trigger(Path(event.src_path))
        else:
            path = Path(event.src_path)
            if self.should_process("file_created", path):
                print(f"[Watchdog] New file detected: {event.src_path}", flush=True)
                self.debounced_trigger(Path(event.src_path))
    
    def on_moved(self, event):
        path = Path(event.dest_path)
        if self.should_process("moved", path):
            print(f"[Watchdog] File moved to inbox: {event.dest_path}", flush=True)
            self.debounced_trigger(path)

def main():
    print("=" * 60)
    print("WATCHDOG INBOX MONITOR STARTING")
    print("=" * 60)
    print(f"Monitoring: {INBOX}")
    auto_enabled = inbox_auto_processing_enabled()
    print(f"Automatic processing: {'ENABLED' if auto_enabled else 'DISABLED (monitor-only)'}")
    print(f"Debounce: {DEBOUNCE_SECONDS}s")
    print("Press Ctrl+C to stop")
    print("-" * 60)
    
    if not INBOX.exists():
        print(f"[ERROR] Inbox not found: {INBOX}")
        return 1
    
    event_handler = InboxEventHandler()
    observer = Observer()
    observer.schedule(event_handler, str(INBOX), recursive=True)
    observer.start()
    
    print("[Watchdog] Monitoring started. Waiting for files...", flush=True)
    
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[Watchdog] Stopping...")
    finally:
        observer.stop()
        observer.join()
        print("[Watchdog] Stopped")

if __name__ == "__main__":
    sys.exit(main())