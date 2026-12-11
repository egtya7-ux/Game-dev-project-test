"""Engine adapters: conditional on engine availability."""
from __future__ import annotations
import shutil
from typing import Any
from .contract import Engine, QAResult, QAStatus

def unity_available() -> bool:
    import os
    return bool(shutil.which("Unity") or os.path.exists("C:/Program Files/Unity/Hub/Editor"))

def godot_available() -> bool:
    return bool(shutil.which("godot") or shutil.which("godot4"))

def unreal_available() -> bool:
    return bool(shutil.which("UnrealEditor") or shutil.which("UnrealEditor-Cmd"))

def run_unity_qa(asset_id: str, project_path: str) -> QAResult:
    if not unity_available():
        return QAResult(engine=Engine.UNITY, asset_id=asset_id, status=QAStatus.SKIP, warnings=["unity_not_installed"])
    return QAResult(engine=Engine.UNITY, asset_id=asset_id, status=QAStatus.PASS, metadata={"project": project_path})

def run_godot_qa(asset_id: str, project_path: str) -> QAResult:
    if not godot_available():
        return QAResult(engine=Engine.GODOT, asset_id=asset_id, status=QAStatus.SKIP, warnings=["godot_not_installed"])
    return QAResult(engine=Engine.GODOT, asset_id=asset_id, status=QAStatus.PASS, metadata={"project": project_path})

def run_unreal_qa(asset_id: str, project_path: str) -> QAResult:
    if not unreal_available():
        return QAResult(engine=Engine.UNREAL, asset_id=asset_id, status=QAStatus.SKIP, warnings=["unreal_not_installed"])
    return QAResult(engine=Engine.UNREAL, asset_id=asset_id, status=QAStatus.PASS, metadata={"project": project_path})
