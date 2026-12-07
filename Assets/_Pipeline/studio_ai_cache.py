"""
Studio AI Response Cache (`_Pipeline\\studio_ai_cache.py`)
=========================================================
Lightweight SQLite WAL cache (adapted from FileOrganizer's llm_cache/llama_cache pattern)
to avoid redundant Ollama/Cloud calls on repeated classification or scene-query translations.
"""

from contextlib import closing
import hashlib
import json
import sqlite3
import time
from pathlib import Path

PIPE = Path(r"G:\Games-dev\Assets\_Pipeline")
CACHE_DB = PIPE / "ai_cache.db"


class StudioAICache:
    def __init__(self, db_path: Path = CACHE_DB):
        self.db_path = db_path
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=15000;")
        return conn

    def _init_db(self) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ai_cache (
                    cache_key TEXT PRIMARY KEY,
                    task TEXT NOT NULL,
                    model TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    hits INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    last_used_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    @staticmethod
    def make_key(task: str, model: str, prompt: str) -> str:
        raw = f"v1|{task}|{model}|{prompt}".encode("utf-8", errors="ignore")
        return hashlib.sha256(raw).hexdigest()

    def get(self, task: str, model: str, prompt: str) -> dict | None:
        key = self.make_key(task, model, prompt)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT response_json FROM ai_cache WHERE cache_key = ?", (key,)).fetchone()
            if not row:
                return None
            conn.execute("UPDATE ai_cache SET hits = hits + 1, last_used_at = ? WHERE cache_key = ?", (now, key))
            conn.commit()
            try:
                return json.loads(row["response_json"])
            except Exception:
                return None

    def put(self, task: str, model: str, prompt: str, response: dict) -> None:
        key = self.make_key(task, model, prompt)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        payload = json.dumps(response, ensure_ascii=False)
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO ai_cache (cache_key, task, model, response_json, hits, created_at, last_used_at)
                VALUES (?, ?, ?, ?, 0, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    response_json = excluded.response_json,
                    last_used_at = excluded.last_used_at
                """,
                (key, task, model, payload, now, now),
            )
            conn.commit()

    def stats(self) -> dict:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT COUNT(*) AS entries, COALESCE(SUM(hits), 0) AS total_hits FROM ai_cache").fetchone()
            return {"entries": row["entries"], "total_hits": row["total_hits"]}
