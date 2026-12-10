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
import threading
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


def _create_exclusive_lockfile(lock_path: Path, payload: dict) -> tuple[bool, str]:
    """Create and fully write a lockfile using the OS-level exclusive-create primitive."""
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    try:
        fd = os.open(str(lock_path), flags, 0o600)
    except FileExistsError:
        return False, "ALREADY_EXISTS"
    except OSError as exc:
        return False, f"CREATE_FAILED ({exc})"

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False))
            handle.flush()
            os.fsync(handle.fileno())
        return True, "CREATED"
    except Exception as exc:
        # Only this process created this path; clean up its incomplete record.
        try:
            lock_path.unlink(missing_ok=True)
        except Exception:
            pass
        return False, f"WRITE_FAILED ({exc})"


def _lock_payload(owner: str) -> dict:
    return {
        "pid": os.getpid(),
        "owner": owner,
        "acquired_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def _release_recovery_guard(guard_path: Path, expected_owner: str) -> None:
    """Remove this thread's guard, retrying transient Windows reader locks."""
    try:
        data = json.loads(guard_path.read_text(encoding="utf-8"))
        if (int(data.get("pid", 0)) != os.getpid()
                or data.get("owner") != expected_owner):
            return
        deadline = time.monotonic() + 1.0
        while True:
            try:
                guard_path.unlink(missing_ok=True)
                return
            except PermissionError as exc:
                if getattr(exc, "winerror", None) != 32 or time.monotonic() >= deadline:
                    return
                time.sleep(0.01)
    except Exception:
        pass


def _unlink_stale_lock(lock_path: Path) -> None:
    """Retry transient Windows sharing violations while lock readers close."""
    deadline = time.monotonic() + 1.0
    while True:
        try:
            lock_path.unlink()
            return
        except PermissionError as exc:
            if getattr(exc, "winerror", None) != 32 or time.monotonic() >= deadline:
                raise
            time.sleep(0.01)


def acquire_lock(lock_path: Path, owner: str) -> tuple[bool, str]:
    """
    Acquire a PID-tracked lock with atomic exclusive creation.

    Fresh acquisitions use O_CREAT|O_EXCL, so concurrent processes cannot both
    create the same lock. Stale-lock cleanup is serialized by an exclusive
    recovery sidecar and re-reads the target lock while holding that sidecar.
    Unparseable locks and abandoned recovery sidecars fail closed for manual
    inspection; an unverifiable lock is never deleted automatically.
    """
    lock_path = Path(lock_path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)

    created, create_note = _create_exclusive_lockfile(lock_path, _lock_payload(owner))
    if created:
        return True, "FRESH_ACQUIRE_ATOMIC"

    if create_note != "ALREADY_EXISTS":
        return False, create_note

    try:
        old_pid, old_owner = _read_lock_info(lock_path)
    except FileNotFoundError:
        # The previous owner may have released between our exclusive-create
        # attempt and inspection. Retry exclusive creation rather than failing.
        created, retry_note = _create_exclusive_lockfile(lock_path, _lock_payload(owner))
        if created:
            return True, "ACQUIRED_AFTER_RELEASE_RACE"
        return False, f"LOCK_ACQUIRE_RACE_LOST ({retry_note})"
    except OSError as exc:
        return False, f"LOCK_READ_FAILED ({exc}); manual inspection required"
    if old_pid <= 0:
        return False, f"LOCK_OWNER_UNVERIFIABLE (owner={old_owner}); manual inspection required"
    if old_pid == os.getpid():
        return False, f"LOCK_ALREADY_OWNED_BY_THIS_PROCESS (pid={old_pid}, owner={old_owner})"
    if _pid_is_alive(old_pid):
        return False, f"ACTIVE_LOCK_HELD (pid={old_pid}, owner={old_owner})"

    # Serialize stale recovery. A crashed recovery process leaves this marker
    # behind and intentionally blocks automatic cleanup rather than risking
    # deletion of a newly acquired live GPU lock.
    guard_path = lock_path.with_name(lock_path.name + ".recovery")
    guard_owner = f"recovery:{owner}:{threading.get_ident()}:{time.monotonic_ns()}"
    guard_payload = _lock_payload(guard_owner)
    guard_created, guard_note = _create_exclusive_lockfile(guard_path, guard_payload)
    if not guard_created:
        if guard_note == "ALREADY_EXISTS":
            guard_pid, guard_owner = _read_lock_info(guard_path)
            return False, (
                f"LOCK_RECOVERY_IN_PROGRESS_OR_STALE "
                f"(pid={guard_pid}, owner={guard_owner}); manual inspection required"
            )
        return False, f"LOCK_RECOVERY_GUARD_FAILED ({guard_note})"

    try:
        # Re-read after taking the recovery guard: another process may have
        # replaced the stale lock between our first read and guard creation.
        if not lock_path.exists():
            recovered_pid, recovered_owner = 0, "missing"
        else:
            try:
                recovered_pid, recovered_owner = _read_lock_info(lock_path)
            except FileNotFoundError:
                # A concurrent release removed the stale lock after exists().
                recovered_pid, recovered_owner = 0, "released_during_recovery"
            except OSError as exc:
                return False, f"LOCK_READ_FAILED_DURING_RECOVERY ({exc})"

        if recovered_pid > 0 and recovered_pid != os.getpid() and _pid_is_alive(recovered_pid):
            return False, f"ACTIVE_LOCK_HELD (pid={recovered_pid}, owner={recovered_owner})"
        if recovered_pid == os.getpid():
            return False, f"LOCK_ALREADY_OWNED_BY_THIS_PROCESS (pid={recovered_pid}, owner={recovered_owner})"
        if lock_path.exists() and recovered_pid <= 0:
            return False, (
                f"LOCK_OWNER_UNVERIFIABLE_DURING_RECOVERY (owner={recovered_owner}); "
                "manual inspection required"
            )

        stale_note = f"CLEARED_STALE_LOCK (dead_pid={recovered_pid}, old_owner={recovered_owner})"
        try:
            if lock_path.exists():
                _unlink_stale_lock(lock_path)
        except Exception as exc:
            return False, f"STALE_LOCK_CLEANUP_FAILED ({exc})"

        # The recovery guard prevents competing stale cleanup, while O_EXCL
        # still arbitrates against fresh acquirers that raced after unlink.
        created, final_note = _create_exclusive_lockfile(lock_path, _lock_payload(owner))
        if not created:
            return False, f"LOCK_ACQUIRE_RACE_LOST ({final_note})"
        return True, stale_note
    finally:
        _release_recovery_guard(guard_path, guard_owner)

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
