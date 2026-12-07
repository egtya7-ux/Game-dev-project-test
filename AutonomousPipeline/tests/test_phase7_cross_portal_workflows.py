"""Phase 7 Targeted Test Matrix — Active Cross-Portal Workflows (Compile, Unity Import, Combined, Visual QA Contract).

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools import cross_portal_workflows, tool_capability_registry  # noqa: E402

_VALID_PREFAB_YAML = """%YAML 1.1
%TAG !u! tag:unity3d.com,2011:
--- !u!1 &100000
GameObject:
  m_Name: TestProp
--- !u!4 &400000
Transform:
  m_LocalScale: {x: 1, y: 1, z: 1}
--- !u!23 &2300000
MeshRenderer:
  m_Materials:
  - {fileID: 2100000, guid: 0123456789abcdef0123456789abcdef, type: 2}
"""

_MISSING_MAT_PREFAB_YAML = """%YAML 1.1
%TAG !u! tag:unity3d.com,2011:
--- !u!1 &100000
GameObject:
  m_Name: MissingMatProp
--- !u!4 &400000
Transform:
  m_LocalScale: {x: 1, y: 1, z: 1}
--- !u!23 &2300000
MeshRenderer:
  m_Materials:
  - {fileID: 0}
"""


def _write_temp_csproj(tmp_dir: Path, cs_code: str) -> tuple[Path, Path]:
    csproj = tmp_dir / "TempFixture.csproj"
    cs_file = tmp_dir / "Sample.cs"
    csproj.write_text(
        "<Project Sdk=\"Microsoft.NET.Sdk\">\n"
        "  <PropertyGroup>\n"
        "    <TargetFramework>net11.0</TargetFramework>\n"
        "    <ImplicitUsings>enable</ImplicitUsings>\n"
        "    <Nullable>enable</Nullable>\n"
        "  </PropertyGroup>\n"
        "</Project>\n",
        encoding="utf-8",
    )
    cs_file.write_text(cs_code, encoding="utf-8")
    return csproj, cs_file


class TestPhase7CrossPortalWorkflows(unittest.TestCase):
    def test_01_live_csharp_compile_success_and_invalid_source_with_real_dotnet_sdk(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            src_dir = Path(td) / "src_ok"
            src_dir.mkdir()
            stage_dir = Path(td) / "stage_ok"
            csproj, cs_file = _write_temp_csproj(src_dir, "public class SmokeFixture { public int Add(int a, int b) => a + b; }\n")
            orig_bytes = cs_file.read_bytes()

            res_ok = cross_portal_workflows.run_unity_csharp_compile_diagnose(
                csproj, staging_output_dir=stage_dir, prefer_tool="dotnet_sdk", timeout_sec=60.0
            )
            self.assertTrue(res_ok["ok"], res_ok)
            self.assertEqual(res_ok["status"], "completed")
            self.assertEqual(res_ok["invocation_status"], "invoked")
            self.assertEqual(res_ok["exit_code"], 0)
            self.assertEqual(res_ok["errors"], [])
            self.assertEqual(cs_file.read_bytes(), orig_bytes)  # original source preserved!

            # Invalid C# source -> structured CS0103 error, failure_kind='source_code_error'
            bad_dir = Path(td) / "src_bad"
            bad_dir.mkdir()
            stage_bad = Path(td) / "stage_bad"
            bad_proj, _ = _write_temp_csproj(bad_dir, "public class Broken { public int F() => undeclaredSymbol + 1; }\n")
            res_bad = cross_portal_workflows.run_unity_csharp_compile_diagnose(
                bad_proj, staging_output_dir=stage_bad, prefer_tool="dotnet_sdk", timeout_sec=60.0
            )
            self.assertFalse(res_bad["ok"])
            self.assertEqual(res_bad["status"], "failed")
            self.assertEqual(res_bad["failure_kind"], "source_code_error")
            self.assertTrue(any(e["code"] == "CS0103" for e in res_bad["errors"]), res_bad["errors"])

    def test_02_compile_missing_tool_missing_sdk_and_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            csproj, _ = _write_temp_csproj(Path(td), "public class A {}\n")

            # Missing MSBuild/.NET capability -> blocked_by_dependency
            res_missing = cross_portal_workflows.run_unity_csharp_compile_diagnose(
                csproj,
                capability_resolver=lambda *a, **kw: {"ok": False, "blocked_reason": "NO_MSBUILD_OR_DOTNET"},
            )
            self.assertEqual(res_missing["status"], "blocked_by_dependency")
            self.assertEqual(res_missing["failure_kind"], "infrastructure_failure")
            self.assertEqual(res_missing["invocation_status"], "not_invoked")

            # Missing SDK error code (MSB4236) -> infrastructure_failure, NOT source_code_error
            res_sdk = cross_portal_workflows.run_unity_csharp_compile_diagnose(
                csproj,
                runner_fn=lambda cmd, to: (1, "error MSB4236: The SDK 'Microsoft.NET.Sdk' specified could not be found.", ""),
            )
            self.assertEqual(res_sdk["status"], "blocked_by_dependency")
            self.assertEqual(res_sdk["failure_kind"], "infrastructure_failure")

            # Timeout -> invocation_status='timeout', infrastructure_failure
            def raise_timeout(cmd, to):
                raise subprocess.TimeoutExpired(cmd=cmd, timeout=to)

            res_to = cross_portal_workflows.run_unity_csharp_compile_diagnose(csproj, runner_fn=raise_timeout, timeout_sec=1.0)
            self.assertEqual(res_to["invocation_status"], "timeout")
            self.assertEqual(res_to["failure_kind"], "infrastructure_failure")

    def test_03_unity_import_workflow_all_states_and_real_prefab_inspection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            u_root = Path(td) / "UnityProj"
            (u_root / "Assets" / "StudioPrefabs").mkdir(parents=True)
            glb = Path(td) / "crate.glb"
            glb.write_bytes(b"glTF" + b"\x00" * 64)

            # 1) Missing source
            r_miss = cross_portal_workflows.run_unity_asset_import_verify(Path(td) / "nope.glb", unity_project_root=u_root, probe_live=False)
            self.assertEqual(r_miss["status"], "failed")
            self.assertFalse(r_miss["stages"]["source_exists"])

            # 2) Unsupported format (.max) -> deferred
            max_f = Path(td) / "old.max"
            max_f.write_bytes(b"MAXDATA")
            r_unsup = cross_portal_workflows.run_unity_asset_import_verify(max_f, unity_project_root=u_root, probe_live=False)
            self.assertEqual(r_unsup["status"], "deferred")
            self.assertEqual(r_unsup["defer_reason"], "unsupported_format")

            # 3) Missing Unity Editor connection
            with mock.patch.object(tool_capability_registry, "discover_unity_portal", return_value={"editor_port_7800_up": False}):
                r_conn = cross_portal_workflows.run_unity_asset_import_verify(
                    glb, unity_project_root=u_root, probe_live=True,
                    capability_resolver=lambda *a, **kw: {"ok": True, "selected_tool_id": "unity_gltfast_prefab_importer"},
                )
            self.assertEqual(r_conn["status"], "blocked_by_dependency")

            # 4) Import failure
            r_impf = cross_portal_workflows.run_unity_asset_import_verify(
                glb, unity_project_root=u_root, import_fn=lambda s, u: {"ok": False, "error": "GLTF_IMPORT_ERR"}
            )
            self.assertEqual(r_impf["status"], "failed")
            self.assertFalse(r_impf["stages"]["import_completed"])

            # 5) Missing generated prefab even though import returned ok
            r_nopref = cross_portal_workflows.run_unity_asset_import_verify(
                glb, unity_project_root=u_root, import_fn=lambda s, u: {"ok": True, "prefab_path": str(u / "Assets" / "StudioPrefabs" / "missing.prefab")}
            )
            self.assertEqual(r_nopref["status"], "failed")
            self.assertTrue(r_nopref["stages"]["import_completed"])
            self.assertFalse(r_nopref["stages"]["prefab_generated"])

            # 6) Missing material references -> needs_manual_review, game_ready=False
            bad_mat_p = u_root / "Assets" / "StudioPrefabs" / "badmat.prefab"
            bad_mat_p.write_text(_MISSING_MAT_PREFAB_YAML, encoding="utf-8")
            r_bm = cross_portal_workflows.run_unity_asset_import_verify(
                glb, unity_project_root=u_root, import_fn=lambda s, u: {"ok": True, "prefab_path": str(bad_mat_p)}
            )
            self.assertEqual(r_bm["status"], "needs_manual_review")
            self.assertTrue(r_bm["stages"]["prefab_structure_valid"])
            self.assertFalse(r_bm["stages"]["materials_linked"])
            self.assertFalse(r_bm["stages"]["game_ready"])

            # 7) Successful prefab verification -> all 6 stages True, completed
            good_p = u_root / "Assets" / "StudioPrefabs" / "crate.prefab"
            good_p.write_text(_VALID_PREFAB_YAML, encoding="utf-8")
            r_ok = cross_portal_workflows.run_unity_asset_import_verify(
                glb, unity_project_root=u_root, import_fn=lambda s, u: {"ok": True, "prefab_path": str(good_p)}
            )
            self.assertTrue(r_ok["ok"])
            self.assertEqual(r_ok["status"], "completed")
            self.assertTrue(all(r_ok["stages"].values()))

            # 8) Real read-only inspection of existing StudioPrefabs/magnum 44_obj.prefab
            real_prefab = tool_capability_registry.UNITY_PROJECT_ROOT / "Assets" / "StudioPrefabs" / "magnum 44_obj.prefab"
            if real_prefab.is_file():
                info = cross_portal_workflows.inspect_unity_prefab_yaml(real_prefab)
                self.assertTrue(info["exists"])
                self.assertTrue(info["structure_valid"])

    def test_04_combined_workflow_gating_visual_qa_contract_and_portal_visibility(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            csproj, _ = _write_temp_csproj(Path(td), "public class Ok {}\n")
            glb = Path(td) / "prop.glb"
            glb.write_bytes(b"glTF" + b"\x00" * 64)
            good_p = Path(td) / "prop.prefab"
            good_p.write_text(_VALID_PREFAB_YAML, encoding="utf-8")

            # 1) Compile failure blocks Unity stage and does NOT retry deterministic source error
            unity_called = []
            r_c_fail = cross_portal_workflows.run_unity_development_validation(
                csproj,
                glb,
                max_infra_retries=2,
                compile_runner_fn=lambda cmd, to: (1, "Sample.cs(1,1): error CS1002: ; expected", ""),
                unity_import_fn=lambda s, u: (unity_called.append(s), {"ok": True})[1],
            )
            self.assertFalse(r_c_fail["ok"])
            self.assertEqual(r_c_fail["compile_attempts"], 1)  # no retry on deterministic source error
            self.assertEqual(unity_called, [])
            self.assertEqual(r_c_fail["unity_stage"]["status"], "skipped_due_to_compile_failure")

            # 2) Compile succeeds + Unity fails -> preserves successful compile diagnostics
            r_u_fail = cross_portal_workflows.run_unity_development_validation(
                csproj,
                glb,
                compile_runner_fn=lambda cmd, to: (0, "Build succeeded.", ""),
                unity_import_fn=lambda s, u: {"ok": False, "error": "PREFAB_FAIL"},
            )
            self.assertFalse(r_u_fail["ok"])
            self.assertTrue(r_u_fail["compile_stage"]["ok"])
            self.assertFalse(r_u_fail["unity_stage"]["ok"])

            # 3) Compile succeeds + Unity succeeds + valid Visual QA attachment -> completed
            vis_pass = {
                "visual_status": "PASS", "observed_defects": [], "missing_surfaces": False,
                "texture_observations": "ok", "material_observations": "ok", "silhouette_observations": "ok",
                "confidence": 0.93, "requires_human_review": False, "evidence_summary": "Clean.",
            }
            r_both = cross_portal_workflows.run_unity_development_validation(
                csproj,
                glb,
                compile_runner_fn=lambda cmd, to: (0, "Build succeeded.", ""),
                unity_import_fn=lambda s, u: {"ok": True, "prefab_path": str(good_p)},
                vision_attachment=vis_pass,
            )
            self.assertTrue(r_both["ok"])
            self.assertEqual(r_both["status"], "completed")
            self.assertEqual(r_both["unity_stage"]["visual_qa"]["status"], "PASS")

            # 4) Visual QA NEEDS_REVIEW downgrades completed to needs_manual_review (never auto-ready)
            vis_rev = dict(vis_pass, visual_status="NEEDS_REVIEW", requires_human_review=True)
            r_rev = cross_portal_workflows.run_unity_development_validation(
                csproj,
                glb,
                compile_runner_fn=lambda cmd, to: (0, "Build succeeded.", ""),
                unity_import_fn=lambda s, u: {"ok": True, "prefab_path": str(good_p)},
                vision_attachment=vis_rev,
            )
            self.assertFalse(r_rev["ok"])
            self.assertEqual(r_rev["status"], "needs_manual_review")

            # 5) Portal workflow status exposes all 3 workflows + recent runs
            st = cross_portal_workflows.get_workflows_status(probe_live=False)
            self.assertEqual(len(st["workflows"]), 3)
            self.assertTrue(all(w["workflow_ready"] for w in st["workflows"].values()))
            self.assertGreaterEqual(len(st["recent_runs"]), 1)


if __name__ == "__main__":
    unittest.main()
