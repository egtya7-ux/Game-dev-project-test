"""Shared, owner-scoped process identity registry for safe Windows shutdown.

The registry is shared by the master launcher and Control Center. A PID is never
considered proof of ownership without matching creation time, executable path,
and command line. Legacy per-launcher identity files are imported on first use.
"""
from __future__ import annotations

import contextlib
import json
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable


class ProcessOwnershipError(RuntimeError):
    """Raised when the ownership registry cannot be trusted or updated."""


_PATH_LOCK_GUARD = threading.Lock()
_PATH_LOCKS: dict[str, threading.RLock] = {}


def query_windows_process_identity(pid: int) -> dict[str, Any] | None:
    """Return stable Windows identity fields for PID, or None if unverifiable."""
    script = (
        f"$p = Get-CimInstance Win32_Process -Filter 'ProcessId = {int(pid)}'; "
        "if ($p) { $p | Select-Object ProcessId,CreationDate,ExecutablePath,CommandLine | "
        "ConvertTo-Json -Compress }"
    )
    try:
        raw = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", script],
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        ).strip()
        if not raw:
            return None
        item = json.loads(raw)
        if not isinstance(item, dict) or int(item.get("ProcessId", 0)) != int(pid):
            return None
        if not item.get("CreationDate") or not item.get("ExecutablePath") or not item.get("CommandLine"):
            return None
        return {
            "pid": int(pid),
            "creation_date": str(item["CreationDate"]),
            "executable_path": str(item["ExecutablePath"]).casefold(),
            "command_line": str(item["CommandLine"]),
        }
    except Exception:
        return None


def process_identity_matches(
    record: dict[str, Any] | None,
    current: dict[str, Any] | None,
    expected_pid: int | None = None,
) -> bool:
    """Strictly compare every identity field; missing data always fails closed."""
    if not isinstance(record, dict) or record.get("verified") is not True:
        return False
    if not isinstance(current, dict):
        return False
    try:
        recorded_pid = int(record["pid"])
        current_pid = int(current["pid"])
    except (KeyError, TypeError, ValueError):
        return False
    if recorded_pid != current_pid:
        return False
    if expected_pid is not None and recorded_pid != int(expected_pid):
        return False
    required = ("creation_date", "executable_path", "command_line")
    if any(not record.get(field) or not current.get(field) for field in required):
        return False
    return all(record.get(field) == current.get(field) for field in required)


class ProcessOwnershipRegistry:
    """Atomic, cross-process registry with independent owner namespaces."""

    VERSION = 1
    _IDENTITY_UNSET = object()
    LEGACY_FILES = {
        "launcher": "studio_owned_processes.json",
        "control_center": "control_center_owned_processes.json",
    }

    def __init__(self, project_root: Path | str, lock_timeout: float = 8.0) -> None:
        self.logs_dir = Path(project_root) / "logs"
        self.path = self.logs_dir / "process_ownership.json"
        self.lock_path = self.logs_dir / "process_ownership.lock"
        self.lock_timeout = max(0.1, float(lock_timeout))
        lock_key = str(self.path.resolve())
        with _PATH_LOCK_GUARD:
            self._thread_lock = _PATH_LOCKS.setdefault(lock_key, threading.RLock())

    @contextlib.contextmanager
    def _locked(self):
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        with self._thread_lock:
            handle = self.lock_path.open("a+b")
            try:
                handle.seek(0, os.SEEK_END)
                if handle.tell() == 0:
                    handle.write(b"\0")
                    handle.flush()
                deadline = time.monotonic() + self.lock_timeout
                if os.name == "nt":
                    import msvcrt
                    while True:
                        try:
                            handle.seek(0)
                            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                            break
                        except OSError:
                            if time.monotonic() >= deadline:
                                raise ProcessOwnershipError("Timed out acquiring process ownership registry lock")
                            time.sleep(0.05)
                    try:
                        yield
                    finally:
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    while True:
                        try:
                            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                            break
                        except BlockingIOError:
                            if time.monotonic() >= deadline:
                                raise ProcessOwnershipError("Timed out acquiring process ownership registry lock")
                            time.sleep(0.05)
                    try:
                        yield
                    finally:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            finally:
                handle.close()

    def _atomic_write(self, document: dict[str, Any]) -> None:
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            prefix="process_ownership.",
            suffix=".tmp",
            dir=str(self.logs_dir),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                json.dump(document, stream, ensure_ascii=False, indent=2, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, self.path)
        except Exception:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise

    def _empty_document(self) -> dict[str, Any]:
        return {"version": self.VERSION, "owners": {}}

    def _load_or_migrate_unlocked(self) -> tuple[dict[str, Any], bool]:
        if self.path.exists():
            try:
                document = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception as exc:
                raise ProcessOwnershipError(f"Cannot read process ownership registry: {exc}") from exc
            if (
                not isinstance(document, dict)
                or document.get("version") != self.VERSION
                or not isinstance(document.get("owners"), dict)
            ):
                raise ProcessOwnershipError("Process ownership registry has an unsupported or invalid schema")
            for owner, records in document["owners"].items():
                if not isinstance(owner, str) or not isinstance(records, dict):
                    raise ProcessOwnershipError("Process ownership registry contains an invalid owner namespace")
                if any(not isinstance(key, str) or not isinstance(value, dict) for key, value in records.items()):
                    raise ProcessOwnershipError("Process ownership registry contains an invalid process record")
            return document, False

        document = self._empty_document()
        migrated = False
        for owner, filename in self.LEGACY_FILES.items():
            legacy_path = self.logs_dir / filename
            if not legacy_path.is_file():
                continue
            try:
                legacy = json.loads(legacy_path.read_text(encoding="utf-8"))
            except Exception as exc:
                raise ProcessOwnershipError(f"Cannot migrate legacy ownership file {filename}: {exc}") from exc
            if not isinstance(legacy, dict):
                raise ProcessOwnershipError(f"Cannot migrate invalid legacy ownership file {filename}")
            records = {
                str(key): value
                for key, value in legacy.items()
                if isinstance(key, str) and isinstance(value, dict)
            }
            document["owners"][owner] = records
            migrated = True
        return document, True

    def _read_document_unlocked(self) -> dict[str, Any]:
        document, needs_write = self._load_or_migrate_unlocked()
        if needs_write:
            self._atomic_write(document)
        return document

    def read_owner(self, owner: str) -> dict[str, dict[str, Any]]:
        if not owner or not isinstance(owner, str):
            raise ValueError("owner must be a non-empty string")
        with self._locked():
            document = self._read_document_unlocked()
            records = document["owners"].get(owner, {})
            return {str(key): dict(value) for key, value in records.items()}

    def replace_owner(self, owner: str, records: dict[str, dict[str, Any]]) -> None:
        if not owner or not isinstance(owner, str):
            raise ValueError("owner must be a non-empty string")
        if not isinstance(records, dict) or any(
            not isinstance(key, str) or not isinstance(value, dict)
            for key, value in records.items()
        ):
            raise ValueError("records must map string keys to process-record objects")
        with self._locked():
            document = self._read_document_unlocked()
            document["owners"][owner] = {key: dict(value) for key, value in records.items()}
            self._atomic_write(document)

    def record_process(
        self,
        owner: str,
        key: str,
        pid: int,
        identity: dict[str, Any] | None | object = _IDENTITY_UNSET,
    ) -> bool:
        if not owner or not key:
            raise ValueError("owner and key must be non-empty strings")
        pid = int(pid)
        if pid <= 0:
            raise ValueError("pid must be a positive integer")
        if identity is self._IDENTITY_UNSET:
            identity = query_windows_process_identity(pid)
        identity_pid = 0
        if isinstance(identity, dict):
            try:
                identity_pid = int(identity.get("pid", 0))
            except (TypeError, ValueError):
                identity_pid = 0
        required_identity = ("creation_date", "executable_path", "command_line")
        complete_identity = (
            isinstance(identity, dict)
            and identity_pid == pid
            and all(identity.get(field) for field in required_identity)
        )
        if complete_identity:
            record = {"verified": True, **identity}
        else:
            record = {"verified": False, "pid": pid}
        with self._locked():
            document = self._read_document_unlocked()
            records = document["owners"].setdefault(owner, {})
            records[key] = record
            self._atomic_write(document)
        return record["verified"] is True

    def owns_current_process(
        self,
        owner: str,
        key: str,
        expected_pid: int | None = None,
        identity_provider: Callable[[int], dict[str, Any] | None] | None = None,
    ) -> tuple[bool, int | None]:
        try:
            record = self.read_owner(owner).get(key)
        except ProcessOwnershipError:
            return False, None
        if not isinstance(record, dict) or record.get("verified") is not True:
            return False, None
        try:
            pid = int(record["pid"])
        except (KeyError, TypeError, ValueError):
            return False, None
        if expected_pid is not None and pid != int(expected_pid):
            return False, pid
        current = (identity_provider or query_windows_process_identity)(pid)
        return process_identity_matches(record, current, expected_pid), pid

    def remove_process(self, owner: str, key: str, expected_pid: int | None = None) -> bool:
        if not owner or not key:
            return False
        with self._locked():
            document = self._read_document_unlocked()
            records = document["owners"].get(owner, {})
            record = records.get(key)
            if not isinstance(record, dict):
                return False
            if expected_pid is not None:
                try:
                    if int(record.get("pid", 0)) != int(expected_pid):
                        return False
                except (TypeError, ValueError):
                    return False
            records.pop(key, None)
            document["owners"][owner] = records
            self._atomic_write(document)
            return True
