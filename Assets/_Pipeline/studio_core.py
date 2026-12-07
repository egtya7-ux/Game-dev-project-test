r"""
Gate 1 Core Infrastructure (`_Pipeline\studio_core.py`)
======================================================
Single source of truth for:
1. SQLite WAL mode + busy_timeout (15,000 ms) + non-destructive schema migration
   (`license`, `vision_qa_status`, `relink_status` with explicit non-NULL defaults).
2. Unified Metrics (`get_unified_metrics`) shared identically by Daemon & Gallery Builder.
3. Safe PID-verified Lock Manager (`daemon.lock` & `gpu.lock`) with stale-lock recovery
   that NEVER touches an active process's lock.
4. Structured Audit & Error Trail (`studio_audit.jsonl`) preventing silent success.
5. Idempotency / Change Detection via deterministic DB fingerprint.
"""

import hashlib
import json
import os
import sqlite3
import subprocess
import time
from pathlib import Path

ROOT = Path(r"G:\Games-dev\Assets")
PIPE = ROOT / "_Pipeline"
DB_PATH = PIPE / "knowledge.db"
DAEMON_LOCK = PIPE / "daemon.lock"
GPU_LOCK = PIPE / "gpu.lock"
AUDIT_LOG = PIPE / "studio_audit.jsonl"
GALLERY_STATE_FILE = PIPE / "gallery_build_state.json"

NEW_SCHEMA_COLUMNS = {
    "license": ("TEXT NOT NULL DEFAULT 'UNKNOWN'", "UNKNOWN"),
    "vision_qa_status": ("TEXT NOT NULL DEFAULT 'UNCHECKED'", "UNCHECKED"),
    "relink_status": ("TEXT NOT NULL DEFAULT 'UNCHECKED'", "UNCHECKED"),
    "user_flagged": ("INTEGER NOT NULL DEFAULT 0", 0),
    "manual_user_locked": ("INTEGER NOT NULL DEFAULT 0", 0),
}


def get_db_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    """Open SQLite connection with WAL mode and 15s busy_timeout to avoid lock failures."""
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=15000;")
    return conn


def ensure_gate1_schema(conn: sqlite3.Connection | None = None) -> dict:
    """Safely add license, vision_qa_status, relink_status with explicit defaults."""
    own = conn is None
    if own:
        conn = get_db_connection()
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(assets)").fetchall()}
        added = []
        for col_name, (col_def, default_val) in NEW_SCHEMA_COLUMNS.items():
            if col_name not in cols:
                conn.execute(f"ALTER TABLE assets ADD COLUMN {col_name} {col_def}")
                added.append(col_name)
            # Ensure zero NULLs remain even if column existed previously
            if isinstance(default_val, int):
                conn.execute(
                    f"UPDATE assets SET {col_name} = ? WHERE {col_name} IS NULL",
                    (default_val,),
                )
            else:
                conn.execute(
                    f"UPDATE assets SET {col_name} = ? WHERE {col_name} IS NULL OR trim({col_name}) = ''",
                    (default_val,),
                )
        conn.commit()
        return {"added_columns": added, "total_columns": len(cols) + len(added)}
    finally:
        if own:
            conn.close()


def get_unified_metrics(conn: sqlite3.Connection | None = None) -> dict:
    """Single source of truth for all library & QA metrics."""
    own = conn is None
    if own:
        conn = get_db_connection()
    try:
        cur = conn.cursor()
        total = cur.execute("SELECT COUNT(*) FROM assets").fetchone()[0]
        ready_5 = cur.execute("SELECT COUNT(*) FROM assets WHERE score = 5").fetchone()[0]
        near_4 = cur.execute("SELECT COUNT(*) FROM assets WHERE score = 4").fetchone()[0]
        needs_work = cur.execute("SELECT COUNT(*) FROM assets WHERE score < 4").fetchone()[0]
        qa_cert_all = cur.execute("SELECT COUNT(*) FROM assets WHERE qa_verified = 1").fetchone()[0]
        qa_cert_3d = cur.execute(
            "SELECT COUNT(*) FROM assets WHERE qa_verified = 1 AND track IN ('3D_CHARACTER','3D_ASSET')"
        ).fetchone()[0]
        unqa_3d = cur.execute(
            "SELECT COUNT(*) FROM assets WHERE track IN ('3D_CHARACTER','3D_ASSET') AND (qa_verified IS NULL OR qa_verified = 0)"
        ).fetchone()[0]
        chars_3d = cur.execute("SELECT COUNT(*) FROM assets WHERE track = '3D_CHARACTER'").fetchone()[0]
        missing_previews = cur.execute(
            "SELECT COUNT(*) FROM assets WHERE has_preview = 0 OR preview_rel IS NULL OR preview_rel = ''"
        ).fetchone()[0]
        missing_arabic = cur.execute(
            """
            SELECT COUNT(*) FROM assets
            WHERE hermes_enriched = 0
               OR arabic_summary IS NULL OR length(trim(arabic_summary)) < 25
               OR tech_desc IS NULL OR length(trim(tech_desc)) < 20
            """
        ).fetchone()[0]
        hermes_enriched = cur.execute("SELECT COUNT(*) FROM assets WHERE hermes_enriched = 1").fetchone()[0]

        fp_row = cur.execute(
            """
            SELECT COUNT(*), COALESCE(MAX(rowid),0), COALESCE(SUM(score),0),
                   COALESCE(SUM(COALESCE(qa_verified,0)),0),
                   COALESCE(SUM(COALESCE(hermes_enriched,0)),0),
                   COALESCE(SUM(COALESCE(has_preview,0)),0),
                   COALESCE(SUM(length(COALESCE(arabic_summary,''))),0),
                   COALESCE(SUM(length(COALESCE(preview_rel,''))),0)
            FROM assets
            """
        ).fetchone()
        fingerprint = hashlib.sha256("|".join(str(x) for x in fp_row).encode("utf-8")).hexdigest()[:16]

        return {
            "total_assets": total,
            "ready_5": ready_5,
            "near_4": near_4,
            "needs_work": needs_work,
            "qa_cert_all": qa_cert_all,
            "qa_cert_3d": qa_cert_3d,
            "unqa_3d": unqa_3d,
            "chars_3d": chars_3d,
            "missing_previews": missing_previews,
            "missing_arabic": missing_arabic,
            "hermes_enriched": hermes_enriched,
            "db_fingerprint": fingerprint,
        }
    finally:
        if own:
            conn.close()


def _pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            text=True,
            timeout=5,
            stderr=subprocess.DEVNULL,
        )
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit() and int(parts[1]) == pid:
                return True
        return False
    except Exception:
        return False


def _read_lock_info(lock_path: Path) -> tuple[int, str]:
    raw = lock_path.read_text(encoding="utf-8", errors="ignore").strip()
    if not raw:
        return 0, "empty"
    if raw.isdigit():
        return int(raw), "legacy_pid"
    try:
        data = json.loads(raw)
        return int(data.get("pid", 0)), str(data.get("owner", "unknown"))
    except Exception:
        return 0, "unparseable"


def acquire_lock(lock_path: Path, owner: str) -> tuple[bool, str]:
    """
    Acquire a PID-tracked lockfile safely.
    - If lock exists and its PID is alive: refuse WITHOUT touching or removing the lockfile.
    - If lock exists and its PID is verified dead: clear stale lock and acquire cleanly.
    """
    if lock_path.exists():
        old_pid, old_owner = _read_lock_info(lock_path)
        if old_pid != os.getpid() and _pid_is_alive(old_pid):
            return False, f"ACTIVE_LOCK_HELD (pid={old_pid}, owner={old_owner})"
        # Verified dead -> stale lock recovery
        try:
            lock_path.unlink(missing_ok=True)
            stale_note = f"CLEARED_STALE_LOCK (dead_pid={old_pid}, old_owner={old_owner})"
        except Exception as e:
            return False, f"STALE_LOCK_CLEANUP_FAILED ({e})"
    else:
        stale_note = "FRESH_ACQUIRE"

    payload = {
        "pid": os.getpid(),
        "owner": owner,
        "acquired_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    lock_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return True, stale_note


def release_lock(lock_path: Path) -> bool:
    """Release lock ONLY if owned by the current process PID."""
    if not lock_path.exists():
        return False
    pid, _ = _read_lock_info(lock_path)
    if pid == os.getpid():
        lock_path.unlink(missing_ok=True)
        return True
    return False


def record_audit_event(
    step: str,
    started_at: str,
    status: str,
    reason: str = "",
    changed: bool = False,
    details: dict | None = None,
) -> dict:
    """Append a structured audit record to studio_audit.jsonl (prevents silent success)."""
    entry = {
        "step": step,
        "pid": os.getpid(),
        "started_at": started_at,
        "finished_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "status": status,  # OK | SKIPPED | FAILED
        "reason": reason,
        "changed": bool(changed),
        "details": details or {},
    }
    with open(AUDIT_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry
