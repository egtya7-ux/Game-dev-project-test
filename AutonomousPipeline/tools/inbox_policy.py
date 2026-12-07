"""Fail-closed policy for inbox automation.

Automatic inbox processing is opt-in. Missing, malformed, or unavailable
configuration must never enable file-moving or deletion workflows.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config.json"

INBOX_MUTATING_SCRIPTS = frozenset({
    "fast_pipeline.py",
    "master_pipeline.py",
    "process_inbox_downloads.py",
})


def inbox_auto_processing_enabled(config: dict[str, Any] | None = None) -> bool:
    """Return True only when the config explicitly opts into automatic inbox processing."""
    if config is None:
        try:
            config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError):
            return False

    if not isinstance(config, dict):
        return False

    workflows = config.get("workflows", {})
    return isinstance(workflows, dict) and workflows.get("auto_run_inbox_on_new_items") is True
