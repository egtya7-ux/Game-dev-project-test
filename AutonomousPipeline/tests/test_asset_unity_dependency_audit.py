import tempfile, unittest
from pathlib import Path
from tools.asset_unity_dependency_audit import audit_unity_guids

class TestUnityGuidAudit(unittest.TestCase):
 def test_resolves_and_reports_missing_and_duplicate_guids(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); (root/"a.fbx").write_text("mesh"); (root/"a.fbx.meta").write_text("fileFormatVersion: 2\nguid: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n")
   (root/"b.prefab").write_text("m_Script: {fileID: 11500000, guid: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa, type: 3}\nmissing: {fileID: 1, guid: bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb, type: 3}\n")
   r=audit_unity_guids(root); self.assertEqual(r["resolved_unique_guid_count"],1); self.assertEqual(r["unresolved_guid_count"],1); self.assertEqual(r["resolved_reference_edge_count"],1); self.assertEqual(r["resolved_edges"][0]["target_asset_path"],"a.fbx")
   (root/"copy.meta").write_text("fileFormatVersion: 2\nguid: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n")
   r=audit_unity_guids(root); self.assertEqual(r["duplicate_guid_count"],1); self.assertEqual(r["ambiguous_guid_reference_count"],1)
 def test_builtin_guid_is_not_reported_missing(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); (root/"x.mat").write_text("guid: 0000000000000000f000000000000000")
   self.assertEqual(audit_unity_guids(root)["unresolved_guid_count"],0)
   (root/"y.prefab").write_text("guid: 0000000000000000e000000000000000")
   r=audit_unity_guids(root); self.assertEqual(r["unresolved_guid_count"],0); self.assertEqual(r["builtin_or_external_guid_count"],1)
if __name__=="__main__": unittest.main()
