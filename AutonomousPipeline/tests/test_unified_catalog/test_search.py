"""Tests for unified catalog search."""
import sys
sys.path.insert(0, "AutonomousPipeline")
from tools.unified_catalog.search import unified_search

def test_search_returns_results():
    r = unified_search("sword", limit=5)
    assert r["ok"] is True
    assert r["count"] >= 0
    assert r["download_policy"] == "not_downloaded_requires_asset_intake_review"

def test_search_side_effects():
    r = unified_search("tree", limit=3)
    assert r["side_effects"]["downloaded"] is False
    assert r["side_effects"]["files_written"] is False
    assert r["side_effects"]["knowledge_db_modified"] is False

def test_search_dedup():
    r = unified_search("sword", limit=10)
    keys = [f"{x['name']}::{x.get('source_url') or x.get('id')}" for x in r["results"]]
    assert len(keys) == len(set(keys)), "duplicates found"

def test_search_license_normalized():
    r = unified_search("sword", limit=5)
    for x in r["results"]:
        assert x["license"] == "CC0"
        assert x["attribution_required"] is False

def test_search_provenance():
    r = unified_search("sword", limit=5)
    for x in r["results"]:
        assert "provider" in x
        assert "source_url" in x
