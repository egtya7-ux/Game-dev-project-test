"""Unified QA result contract for all engines."""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Dict, List

class Engine(str, Enum):
    UNITY = "unity"
    GODOT = "godot"
    UNREAL = "unreal"

class QAStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    SKIP = "SKIP"       # engine not available
    BLOCKED = "BLOCKED"

@dataclass
class QAResult:
    engine: Engine
    asset_id: str
    status: QAStatus
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    duration_s: float = 0.0
    build_artifact: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)
    def to_dict(self): 
        d=asdict(self); d["engine"]=self.engine.value; d["status"]=self.status.value; return d
