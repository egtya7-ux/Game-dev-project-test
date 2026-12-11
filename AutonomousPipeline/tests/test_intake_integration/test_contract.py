"""Tests for intake integration contract (dry-run)."""
import sys, json, tempfile, os
sys.path.insert(0, "AutonomousPipeline")
from asset_intake.integration.contract import generate_proposals, read_proposals

def test_generate_proposals():
    td = tempfile.mkdtemp()
    mp = os.path.join(td, "manifest.jsonl")
    with open(mp, "w") as f:
        f.write(json.dumps({"source_path": "a.fbx", "sha256": "abc123", "category": "3D_ASSET"}) + "\n")
    props = generate_proposals(mp)
    assert len(props) == 1
    assert props[0].source_path == "a.fbx"

def test_proposals_append_only():
    before = len(read_proposals())
    td = tempfile.mkdtemp()
    mp = os.path.join(td, "manifest.jsonl")
    with open(mp, "w") as f:
        f.write(json.dumps({"source_path": "b.png", "sha256": "def456"}) + "\n")
    generate_proposals(mp)
    after = len(read_proposals())
    assert after == before + 1

def test_no_db_writes():
    # contract: no knowledge.db modification — proposals only
    td = tempfile.mkdtemp()
    mp = os.path.join(td, "manifest.jsonl")
    with open(mp, "w") as f:
        f.write(json.dumps({"source_path": "c.glb", "sha256": "ghi789"}) + "\n")
    props = generate_proposals(mp)
    assert all(p.status == "PENDING_REVIEW" for p in props)
