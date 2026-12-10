import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tools import asset_relation_review as ledger

class TestAssetRelationReview(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.patch=patch.object(ledger,"_PATH",Path(self.tmp.name)/"relations.json"); self.patch.start()
    def tearDown(self): self.patch.stop(); self.tmp.cleanup()
    def test_review_persists_human_decision_without_canonical_write(self):
        candidate={"relation_id":"abc123","asset_id":"a1","source_path":"mesh.gltf","target_path":"tex.png","relation_type":"explicit","confidence":1.0,"evidence":"explicit_gltf_uri_reference","review_required":True}
        result=ledger.review_relation(candidate,"approved_for_manual_use","checked")
        self.assertTrue(result["ok"]); self.assertFalse(result["canonical_metadata_updated"]); self.assertFalse(result["filesystem_changed"])
        self.assertEqual(ledger.list_reviews("a1")["records"][0]["review"]["decision"],"approved_for_manual_use")
        again=ledger.review_relation(candidate,"rejected")
        self.assertEqual(again["error"],"RELATION_ALREADY_REVIEWED")
    def test_relation_candidates_have_stable_ids_and_evidence(self):
        result={"asset_id":"a1","groups":[{"models":[{"path":"m.gltf","explicit_dependencies":[{"path":"t.png","confidence":1.0,"evidence":"explicit_gltf_uri_reference"}],"texture_candidates":[],"lod_family":[],"rig_candidates":[],"animation_candidates":[]}]}]}
        first=ledger.relation_candidates(result); second=ledger.relation_candidates(result)
        self.assertEqual(first[0]["relation_id"],second[0]["relation_id"]); self.assertEqual(first[0]["evidence"],"explicit_gltf_uri_reference")

if __name__=="__main__": unittest.main()
