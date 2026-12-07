#!/usr/bin/env python3
"""
Game Asset Studio - Master Pipeline Orchestrator
================================================
Complete automated pipeline from inbox to gallery:
1. Watchdog: Live inbox monitoring
2. Archive Extraction: ZIP/RAR/7Z/GMA
3. Inbox Processing: Classification, dedup, organization
4. XPS/MESH Expansion: Packs → Individual characters
6. Preview Generation: F3D render, AI images, placeholders
7. Database Update & Gallery Rebuild
8. Continuous Learning & Rollback

Usage: python master_pipeline.py [--once] [--watch] [--process-inbox] [--expand-xps] [--generate-previews] [--full-cycle]
"""

import os
import sys
import json
import argparse
import subprocess
import time
import signal
import threading
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = Path(r"G:\Games-dev\Assets")
INBOX = ROOT / "00_Inbox_Downloads"
PIPE = ROOT / "_Pipeline"
DB_PATH = PIPE / "knowledge.db"

PYTHON = sys.executable

# Scripts
SCRIPTS = {
    "process_inbox": PIPE / "process_inbox_downloads.py",
    "expand_xps": PIPE / "expand_xps_packs_to_characters.py",
    "generate_previews": PIPE / "character_preview_generator.py",
    "pbr_ingest": PIPE / "ingest_pbr_mega_library.py",
    "gallery_rebuild": PIPE / "layer3_build_studio_gallery.py",
    "thumbnail_factory": PIPE / "master_studio_thumbnail_factory.py",
    "arabic_enricher": PIPE / "local_arabic_enricher.py",
    "vision_qa": PIPE / "studio_image_agent.py",
}

LOG_FILE = PIPE / "master_pipeline.log"


@dataclass
class PipelineStep:
    name: str
    script: Path
    args: List[str] = field(default_factory=list)
    timeout: int = 600
    required: bool = True
    description: str = ""


@dataclass
class PipelineResult:
    step: str
    success: bool
    duration: float
    output: str = ""
    error: str = ""


class PipelineLogger:
    """Thread-safe logger for pipeline."""
    
    def __init__(self, log_file: Path):
        self.log_file = log_file
        self.lock = threading.Lock()
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
    
    def log(self, level: str, message: str):
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{timestamp}] [{level}] {message}"
        with self.lock:
            print(line)
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(line + "\n")
    
    def info(self, msg): self.log("INFO", msg)
    def warn(self, msg): self.log("WARN", msg)
    def error(self, msg): self.log("ERROR", msg)
    def debug(self, msg): self.log("DEBUG", msg)


class MasterPipeline:
    """Master pipeline orchestrator for Game Asset Studio."""
    
    def __init__(self, config: Dict = None):
        self.config = config or {}
        self.logger = PipelineLogger(LOG_FILE)
        self.running = False
        self.watchdog_proc = None
        self.daemon_proc = None
        
        # Pipeline steps in order
        self.full_cycle_steps = [
            PipelineStep(
                name="inbox_extract",
                script=SCRIPTS["process_inbox"],
                args=[],
                timeout=300,
                description="Extract archives, classify, deduplicate, organize inbox"
            ),
            PipelineStep(
                name="expand_xps",
                script=SCRIPTS["expand_xps"],
                args=[],
                timeout=900,  # 15 minutes for full expansion
                description="Expand XPS/MESH packs into individual characters"
            ),
            PipelineStep(
                name="generate_previews",
                script=SCRIPTS["generate_previews"],
                args=[],
                timeout=600,
                description="Generate previews for characters without images"
            ),
            PipelineStep(
                name="pbr_ingest",
                script=SCRIPTS["pbr_ingest"],
                args=[],
                timeout=300,
                description="Ingest PBR texture library"
            ),
            PipelineStep(
                name="thumbnail_factory",
                script=SCRIPTS["thumbnail_factory"],
                args=[],
                timeout=600,
                description="Generate thumbnails and studio cards"
            ),
            PipelineStep(
                name="arabic_enricher",
                script=SCRIPTS["arabic_enricher"],
                args=[],
                timeout=300,
                description="Arabic metadata enrichment"
            ),
            PipelineStep(
                name="gallery_rebuild",
                script=SCRIPTS["gallery_rebuild"],
                args=[],
                timeout=120,
                description="Rebuild GALLERY.html"
            ),
        ]
    
    def run_step(self, step: PipelineStep) -> PipelineResult:
        """Execute a single pipeline step."""
        start_time = time.time()
        self.logger.info(f"Starting: {step.name} - {step.description}")
        
        cmd = [sys.executable, str(step.script)] + step.args
        
        try:
            result = subprocess.run(
                cmd,
                cwd=str(PIPE),
                capture_output=True,
                text=True,
                timeout=step.timeout,
                encoding='utf-8'
            )
            duration = time.time() - start_time
            
            if result.returncode == 0:
                self.logger.info(f"✅ Completed: {step.name} ({duration:.1f}s)")
                return PipelineResult(step.name, True, duration, result.stdout[:2000])
            else:
                self.logger.error(f"❌ Failed: {step.name} ({duration:.1f}s) - {result.stderr[:500]}")
                return PipelineResult(step.name, False, duration, result.stdout[:2000], result.stderr[:2000])
                
        except subprocess.TimeoutExpired:
            duration = time.time() - start_time
            self.logger.error(f"⏱️ Timeout: {step.name} ({duration:.1f}s)")
            return PipelineResult(step.name, False, duration, "", "Timeout")
        except Exception as e:
            duration = time.time() - start_time
            self.logger.error(f"💥 Error: {step.name} ({duration:.1f}s) - {e}")
            return PipelineResult(step.name, False, duration, "", str(e))
    
    def run_full_cycle(self) -> Dict:
        """Run complete pipeline cycle."""
        self.logger.info("=" * 60)
        self.logger.info("MASTER PIPELINE - FULL CYCLE STARTED")
        self.logger.info("=" * 60)
        
        results = []
        start_time = time.time()
        
        for step in self.full_cycle_steps:
            if not self.running:
                break
            result = self.run_step(step)
            results.append(result)
            
            # Brief pause between steps
            if self.running:
                time.sleep(2)
        
        total_time = time.time() - start_time
        successful = sum(1 for r in results if r.success)
        failed = len(results) - successful
        
        self.logger.info("=" * 60)
        self.logger.info(f"CYCLE COMPLETE: {successful} success, {failed} failed ({total_time:.1f}s)")
        self.logger.info("=" * 60)
        
        return {
            "total_time": total_time,
            "successful": successful,
            "failed": failed,
            "results": [r.__dict__ for r in results]
        }
    
    def run_single_step(self, step_name: str) -> PipelineResult:
        """Run a single pipeline step by name."""
        step = next((s for s in self.full_cycle_steps if s.name == step_name), None)
        if not step:
            self.logger.error(f"Unknown step: {step_name}")
            return PipelineResult(step_name, False, 0, "", "Unknown step")
        return self.run_step(step)
    
    def start_watchdog(self):
        """Start watchdog for live inbox monitoring."""
        self.logger.info("Starting Watchdog...")
        watchdog_script = PIPE / "watchdog_inbox.py"
        if watchdog_script.exists():
            self.watchdog_proc = subprocess.Popen(
                [sys.executable, str(watchdog_script)],
                cwd=str(PIPE),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                encoding='utf-8'
            )
            self.logger.info("Watchdog started")
        else:
            self.logger.error("Watchdog script not found")
    
    def start_daemon(self):
        """Start unified AutonomousPipeline Supervisor (SDK 0.1.24)."""
        self.logger.info("Starting AutonomousPipeline Supervisor...")
        venv_py = Path(r"G:\Games-dev\AutonomousPipeline\.venv\Scripts\python.exe")
        sup_script = Path(r"G:\Games-dev\AutonomousPipeline\supervisor.py")
        if sup_script.exists():
            exe = str(venv_py if venv_py.exists() else sys.executable)
            self.daemon_proc = subprocess.Popen(
                [exe, str(sup_script), "--daemon"],
                cwd=str(sup_script.parent),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                encoding='utf-8'
            )
            self.logger.info("AutonomousPipeline Supervisor started")
        else:
            self.logger.error("AutonomousPipeline supervisor.py not found")
    
    def stop_all(self):
        """Stop all background processes."""
        self.running = False
        
        for name, proc in [("Watchdog", self.watchdog_proc), ("Daemon", self.daemon_proc)]:
            if proc and proc.poll() is None:
                self.logger.info(f"Stopping {name}...")
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    self.logger.warn(f"{name} force killed")
        
        self.logger.info("All processes stopped")


def setup_signal_handlers(pipeline: MasterPipeline):
    """Setup graceful shutdown handlers."""
    def signal_handler(sig, frame):
        pipeline.logger.info("Shutdown signal received...")
        pipeline.stop_all()
        sys.exit(0)
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)


def main():
    parser = argparse.ArgumentParser(description="Game Asset Studio - Master Pipeline")
    parser.add_argument("--once", action="store_true", help="Run one full cycle and exit")
    parser.add_argument("--watch", action="store_true", help="Start watchdog and daemon, keep running")
    parser.add_argument("--step", type=str, help="Run single step (inbox_extract, expand_xps, generate_previews, etc.)")
    parser.add_argument("--full-cycle", action="store_true", help="Run full pipeline cycle once")
    parser.add_argument("--list-steps", action="store_true", help="List available pipeline steps")
    parser.add_argument("--daemon", action="store_true", help="Run as background daemon")
    args = parser.parse_args()
    
    pipeline = MasterPipeline()
    pipeline.running = True
    setup_signal_handlers(pipeline)
    
    if args.list_steps:
        print("Available pipeline steps:")
        for step in pipeline.full_cycle_steps:
            print(f"  {step.name:20s} - {step.description}")
        return
    
    if args.step:
        result = pipeline.run_single_step(args.step)
        sys.exit(0 if result.success else 1)
    
    if args.full_cycle or args.once:
        pipeline.logger.info("Running single full cycle...")
        result = pipeline.run_full_cycle()
        sys.exit(0 if result["failed"] == 0 else 1)
    
    if args.watch or args.daemon:
        pipeline.logger.info("Starting continuous automation mode...")
        pipeline.start_daemon()
        time.sleep(3)
        pipeline.start_watchdog()
        
        pipeline.logger.info("Automation running. Press Ctrl+C to stop.")
        try:
            while pipeline.running:
                time.sleep(10)
        except KeyboardInterrupt:
            pass
        finally:
            pipeline.stop_all()
        return
    
    # Default: show help
    parser.print_help()


if __name__ == "__main__":
    main()