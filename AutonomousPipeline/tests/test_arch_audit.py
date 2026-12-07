"""TDD test suite for AutonomousPipeline & Assets/_Pipeline architecture."""

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PIPELINE_DIR = Path(r"G:\Games-dev\Assets\_Pipeline")
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.arch_audit import (
    detect_import_cycles,
    find_stub_or_duplicate_files,
    scan_python_dependencies,
)


class TestArchitectureAudit(unittest.TestCase):
    def test_legacy_pipeline_has_zero_import_cycles(self):
        graph = scan_python_dependencies(PIPELINE_DIR)
        cycles = detect_import_cycles(graph)
        self.assertEqual(cycles, [], f"Expected zero cycles in _Pipeline, got: {cycles}")

    def test_autonomous_pipeline_has_no_internal_cycles(self):
        graph = scan_python_dependencies(PROJECT_ROOT)
        cycles = detect_import_cycles(graph)
        self.assertEqual(cycles, [], f"AutonomousPipeline should have zero cycles, got: {cycles}")

    def test_legacy_pipeline_has_no_stubs_or_duplicates(self):
        findings = find_stub_or_duplicate_files(PIPELINE_DIR)
        stub_names = [p.name for p in findings["stubs"]]
        dup_names = list(findings["duplicates"].keys())
        self.assertEqual(stub_names, [], f"Stub files should be archived: {stub_names}")
        self.assertEqual(dup_names, [], f"Duplicate files should be archived: {dup_names}")

    def test_studio_tools_does_not_import_legacy_daemon(self):
        studio_tools_src = (PROJECT_ROOT / "tools" / "studio_tools.py").read_text(encoding="utf-8")
        self.assertNotIn(
            "import autonomous_studio_daemon",
            studio_tools_src,
            "studio_tools.py must not intrusively import autonomous_studio_daemon",
        )


if __name__ == "__main__":
    unittest.main()
