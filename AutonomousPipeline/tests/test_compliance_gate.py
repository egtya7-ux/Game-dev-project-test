"""TDD test suite for the Mandatory Agent & Pipeline Admission Gate."""

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.compliance_gate import (
    IRON_LAW_TEXT,
    audit_all_agents_and_quarantine,
)


class TestComplianceGate(unittest.TestCase):
    def test_all_active_agents_pass_admission_gate(self):
        report = audit_all_agents_and_quarantine(PROJECT_ROOT)
        self.assertTrue(
            report["passed"],
            f"Admission Gate failed! Violations: {report['violations']}",
        )

    def test_compliance_gate_enforces_role_scoped_mcp_policy(self):
        gate_src = (PROJECT_ROOT / "tools" / "compliance_gate.py").read_text(encoding="utf-8")
        self.assertIn("from tools.mcp_access_policy import audit_mcp_access_policy", gate_src)
        self.assertIn("violations.extend(audit_mcp_access_policy(cfg))", gate_src)

    def test_supervisor_and_subagents_embed_verbatim_iron_law(self):
        sup_src = (PROJECT_ROOT / "supervisor.py").read_text(encoding="utf-8")
        sub_src = (PROJECT_ROOT / "agents" / "subagents.py").read_text(encoding="utf-8")
        self.assertIn(IRON_LAW_TEXT, sup_src)
        self.assertIn(IRON_LAW_TEXT, sub_src)

    def test_noncompliant_legacy_agents_are_quarantined(self):
        pipe_dir = Path(r"G:\Games-dev\Assets\_Pipeline")
        for forbidden in ("autonomous_studio_daemon.py", "studio_5h_worker.py"):
            self.assertFalse(
                (pipe_dir / forbidden).exists(),
                f"Non-compliant legacy agent still in active _Pipeline root: {forbidden}",
            )

    def test_no_active_pipeline_scripts_reference_quarantined_daemon(self):
        pipe_dir = Path(r"G:\Games-dev\Assets\_Pipeline")
        offenders = []
        for p in sorted(pipe_dir.glob("*.py")):
            if "autonomous_studio_daemon" in p.read_text(encoding="utf-8", errors="replace"):
                offenders.append(p.name)
        self.assertEqual(offenders, [], f"Active scripts still reference quarantined daemon: {offenders}")


if __name__ == "__main__":
    unittest.main()
