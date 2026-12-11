"""Architecture, coupling, and component-flattening audit helpers."""

from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path

IGNORED_DIRS = {".venv", "_archive_legacy", "__pycache__", "Sorty.app", ".git", "skills", "vendor"}


def _iter_python_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for p in sorted(root.rglob("*.py")):
        if any(part in IGNORED_DIRS for part in p.parts):
            continue
        files.append(p)
    return files


def scan_python_dependencies(root: Path) -> dict[str, set[str]]:
    """Build an internal module dependency graph for Python files under root."""
    py_files = _iter_python_files(root)
    local_modules = {p.stem for p in py_files}
    graph: dict[str, set[str]] = {p.stem: set() for p in py_files}

    for path in py_files:
        mod_name = path.stem
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    target = alias.name.split(".")[0]
                    if target in local_modules and target != mod_name:
                        graph[mod_name].add(target)
            elif isinstance(node, ast.ImportFrom) and node.module:
                target = node.module.split(".")[0]
                if target in local_modules and target != mod_name:
                    graph[mod_name].add(target)
    return graph


def detect_import_cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    """Return unique strongly connected cycles (length >= 2) in the dependency graph."""
    visited: set[str] = set()
    stack: list[str] = []
    on_stack: set[str] = set()
    cycles: list[list[str]] = []
    seen_sets: set[frozenset[str]] = set()

    def dfs(node: str) -> None:
        visited.add(node)
        stack.append(node)
        on_stack.add(node)
        for nxt in sorted(graph.get(node, ())):
            if nxt not in visited:
                dfs(nxt)
            elif nxt in on_stack:
                idx = stack.index(nxt)
                cyc = stack[idx:]
                key = frozenset(cyc)
                if len(key) >= 2 and key not in seen_sets:
                    seen_sets.add(key)
                    cycles.append(cyc)
        stack.pop()
        on_stack.remove(node)

    for node in sorted(graph):
        if node not in visited:
            dfs(node)
    return cycles


def find_stub_or_duplicate_files(root: Path, stub_max_bytes: int = 512) -> dict[str, object]:
    """Identify tiny unimported stub scripts and duplicate filenames across subdirectories."""
    py_files = _iter_python_files(root)
    graph = scan_python_dependencies(root)
    imported_mods = {dep for deps in graph.values() for dep in deps}
    stubs = [
        p for p in py_files
        if p.stat().st_size <= stub_max_bytes and p.stem not in imported_mods
    ]
    by_name: dict[str, list[Path]] = defaultdict(list)
    for p in py_files:
        by_name[p.name].append(p)
    duplicates = {name: paths for name, paths in by_name.items() if len(paths) > 1}
    return {"stubs": stubs, "duplicates": duplicates}
