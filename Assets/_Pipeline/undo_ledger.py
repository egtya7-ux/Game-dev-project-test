#!/usr/bin/env python3
"""
Undo Ledger — Rollback for Ingestion Operations
================================================
Records every file operation during ingestion with full rollback capability.
"""

import json
import shutil
import sqlite3
import time
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import List, Optional
from threading import Lock

LEDGER_FILE = Path(r"G:\Games-dev\Assets\_Pipeline\undo_ledger.json")
DB_PATH = Path(r"G:\Games-dev\Assets\_Pipeline\knowledge.db")

@dataclass
class LedgerEntry:
    operation_id: str
    timestamp: str
    operation_type: str  # "move", "copy", "delete", "extract", "db_insert", "db_update"
    source: str
    destination: Optional[str] = None
    details: dict = None
    rolled_back: bool = False
    rollback_timestamp: Optional[str] = None

class UndoLedger:
    """Transaction log with full rollback support."""
    
    def __init__(self, path: Path = LEDGER_FILE):
        self.path = path
        self._lock = Lock()
        self.entries: List[LedgerEntry] = self._load()
    
    def _load(self) -> List[LedgerEntry]:
        if self.path.exists():
            try:
                with open(self.path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    return [LedgerEntry(**e) for e in data]
            except Exception:
                pass
        return []
    
    def _save(self):
        with self._lock:
            tmp = self.path.with_suffix(".tmp")
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump([asdict(e) for e in self.entries], f, ensure_ascii=False, indent=2)
            tmp.replace(self.path)
    
    def record(self, op_type: str, source: str, destination: str = None, 
               details: dict = None) -> str:
        """Record an operation and return operation_id."""
        op_id = f"op_{int(time.time() * 1000)}_{len(self.entries)}"
        entry = LedgerEntry(
            operation_id=op_id,
            timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
            operation_type=op_type,
            source=source,
            destination=destination,
            details=details or {}
        )
        self.entries.append(entry)
        self._save()
        return op_id
    
    def rollback_last(self, count: int = 1) -> dict:
        """Rollback last N operations in reverse order."""
        rolled_back = []
        failed = []
        
        for entry in reversed(self.entries[-count:]):
            if entry.rolled_back:
                continue
            try:
                self._rollback_entry(entry)
                entry.rolled_back = True
                entry.rollback_timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
                rolled_back.append(entry.operation_id)
            except Exception as e:
                failed.append({"op_id": entry.operation_id, "error": str(e)})
        
        self._save()
        return {"rolled_back": rolled_back, "failed": failed}
    
    def rollback_by_id(self, op_id: str) -> bool:
        """Rollback specific operation by ID."""
        for entry in self.entries:
            if entry.operation_id == op_id and not entry.rolled_back:
                try:
                    self._rollback_entry(entry)
                    entry.rolled_back = True
                    entry.rollback_timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
                    self._save()
                    return True
                except Exception:
                    return False
        return False
    
    def _rollback_entry(self, entry: LedgerEntry):
        """Execute rollback for a single entry."""
        op = entry.operation_type
        src = Path(entry.source)
        dst = Path(entry.destination) if entry.destination else None
        details = entry.details or {}
        
        if op == "move":
            # Move back: destination -> source
            if dst and dst.exists():
                if src.exists():
                    # Source exists, need to handle conflict
                    backup = src.with_suffix(src.suffix + ".rollback_bak")
                    shutil.move(str(src), str(backup))
                shutil.move(str(dst), str(src))
        
        elif op == "copy":
            # Delete copied file
            if dst and dst.exists():
                if dst.is_dir():
                    shutil.rmtree(dst)
                else:
                    dst.unlink()
        
        elif op == "delete":
            # Restore from backup if tracked
            backup_path = details.get("backup_path")
            if backup_path and Path(backup_path).exists():
                if src.exists():
                    shutil.rmtree(src) if src.is_dir() else src.unlink()
                shutil.move(backup_path, str(src))
        
        elif op == "extract":
            # Remove extracted directory
            if dst and dst.exists():
                shutil.rmtree(dst)
        
        elif op in ("db_insert", "db_update"):
            # Revert DB changes
            asset_id = details.get("asset_id")
            if asset_id:
                with sqlite3.connect(DB_PATH) as conn:
                    if op == "db_insert":
                        conn.execute("DELETE FROM assets WHERE asset_id=?", (asset_id,))
                    elif op == "db_update":
                        # Restore previous state from backup
                        backup = details.get("previous_state")
                        if backup:
                            cols = ", ".join(f"{k}=?" for k in backup.keys())
                            vals = list(backup.values()) + [asset_id]
                            conn.execute(f"UPDATE assets SET {cols} WHERE asset_id=?", vals)
                    conn.commit()
        
        else:
            raise ValueError(f"Unknown operation type: {op}")
    
    def get_history(self, limit: int = 50) -> List[dict]:
        """Get recent operations history."""
        return [asdict(e) for e in self.entries[-limit:]]

# Global instance
_ledger = None

def get_ledger() -> UndoLedger:
    global _ledger
    if _ledger is None:
        _ledger = UndoLedger()
    return _ledger

if __name__ == "__main__":
    l = get_ledger()
    print(json.dumps(l.get_history(10), ensure_ascii=False, indent=2))