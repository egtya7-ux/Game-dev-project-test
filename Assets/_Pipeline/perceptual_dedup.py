#!/usr/bin/env python3
"""
Perceptual Hash Deduplication for Assets
==========================================
Computes perceptual hashes (pHash, dHash, aHash) for images
to detect duplicate/near-duplicate assets before ingestion.
"""

import imagehash
from PIL import Image
from pathlib import Path
import json
import sqlite3

def compute_hashes(img_path: Path, hash_size: int = 16) -> dict:
    """Compute multiple perceptual hashes for an image."""
    try:
        with Image.open(img_path) as im:
            # Convert to RGB if needed
            if im.mode not in ('RGB', 'L'):
                im = im.convert('RGB')
            
            return {
                "phash": str(imagehash.phash(im, hash_size=hash_size)),
                "dhash": str(imagehash.dhash(im, hash_size=hash_size)),
                "ahash": str(imagehash.average_hash(im, hash_size=hash_size)),
                "whash": str(imagehash.whash(im, hash_size=hash_size)),
            }
    except Exception as e:
        return {"_error": str(e)}

def hamming_distance(hash1: str, hash2: str) -> int:
    """Compute Hamming distance between two hex hash strings."""
    if len(hash1) != len(hash2):
        return -1
    return bin(int(hash1, 16) ^ int(hash2, 16)).count('1')

def is_duplicate(hashes1: dict, hashes2: dict, threshold: int = 5) -> bool:
    """Check if two images are near-duplicates based on perceptual hashes."""
    for key in ("phash", "dhash", "ahash", "whash"):
        if key in hashes1 and key in hashes2:
            dist = hamming_distance(hashes1[key], hashes2[key])
            if dist <= threshold:
                return True
    return False

class PerceptualDedupIndex:
    """SQLite-backed index of perceptual hashes for fast deduplication."""
    
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._init_db()
    
    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS perceptual_hashes (
                    asset_id TEXT PRIMARY KEY,
                    file_path TEXT NOT NULL,
                    phash TEXT,
                    dhash TEXT,
                    ahash TEXT,
                    whash TEXT,
                    computed_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_phash ON perceptual_hashes(phash)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_dhash ON perceptual_hashes(dhash)")
    
    def add(self, asset_id: str, file_path: Path, hashes: dict):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO perceptual_hashes 
                (asset_id, file_path, phash, dhash, ahash, whash)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                asset_id, str(file_path),
                hashes.get("phash"), hashes.get("dhash"),
                hashes.get("ahash"), hashes.get("whash")
            ))
    
    def find_duplicates(self, hashes: dict, threshold: int = 5, limit: int = 10) -> list:
        """Find potential duplicates in index."""
        results = []
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("SELECT asset_id, file_path, phash, dhash, ahash, whash FROM perceptual_hashes")
            for row in cursor:
                existing = {"phash": row[2], "dhash": row[3], "ahash": row[4], "whash": row[5]}
                if is_duplicate(hashes, existing, threshold):
                    results.append({"asset_id": row[0], "file_path": row[1], "hashes": existing})
                    if len(results) >= limit:
                        break
        return results
    
    def check_before_ingest(self, img_path: Path, threshold: int = 5) -> list:
        """Quick check: compute hashes and search index."""
        hashes = compute_hashes(img_path)
        if "_error" in hashes:
            return []
        return self.find_duplicates(hashes, threshold)

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        for arg in sys.argv[1:]:
            p = Path(arg)
            if p.exists():
                hashes = compute_hashes(p)
                print(json.dumps(hashes, indent=2))
            else:
                print(f"File not found: {arg}")