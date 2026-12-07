#!/usr/bin/env python3
"""
Ingestion Learnings Profile — Passive Learning from Corrections
================================================================
Records human corrections to classification, adjusts deterministic
fallback weights, and improves future predictions.
"""

import json
import time
from pathlib import Path
from collections import defaultdict
from threading import Lock

LEARNINGS_FILE = Path(r"G:\Games-dev\Assets\_Pipeline\ingestion_learnings.json")

class IngestionLearnings:
    """Passive learning system for ingestion classification."""
    
    def __init__(self, path: Path = LEARNINGS_FILE):
        self.path = path
        self._lock = Lock()
        self.data = self._load()
    
    def _load(self) -> dict:
        if self.path.exists():
            try:
                with open(self.path, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception:
                pass
        return {
            "corrections": [],           # List of {name, old_cat, new_cat, timestamp, user}
            "keyword_weights": {},       # {category: {keyword: weight}}
            "category_priors": {},       # {category: count}
            "version": 1,
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S")
        }
    
    def _save(self):
        with self._lock:
            self.data["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            tmp = self.path.with_suffix(".tmp")
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
            tmp.replace(self.path)
    
    def record_correction(self, pack_name: str, old_category: str, new_category: str, 
                          user: str = "human", files_sample: list = None):
        """Record a human correction to classification."""
        correction = {
            "pack_name": pack_name,
            "old_category": old_category,
            "new_category": new_category,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "user": user,
            "files_sample": files_sample[:5] if files_sample else []
        }
        self.data["corrections"].append(correction)
        
        # Update category priors
        self.data["category_priors"][new_category] = self.data["category_priors"].get(new_category, 0) + 1
        
        # Extract keywords from pack_name and boost for new_category
        keywords = self._extract_keywords(pack_name)
        if files_sample:
            for f in files_sample:
                keywords.update(self._extract_keywords(f))
        
        cat_weights = self.data["keyword_weights"].setdefault(new_category, {})
        for kw in keywords:
            cat_weights[kw] = cat_weights.get(kw, 0) + 1
        
        # Reduce weight for old category (if it was wrong)
        if old_category in self.data["keyword_weights"]:
            for kw in keywords:
                if kw in self.data["keyword_weights"][old_category]:
                    self.data["keyword_weights"][old_category][kw] = max(
                        0, self.data["keyword_weights"][old_category][kw] - 1
                    )
        
        self._save()
    
    def _extract_keywords(self, text: str) -> set:
        """Extract meaningful keywords from text."""
        import re
        # Split on non-alphanumeric, keep Arabic + English
        words = re.findall(r'[\u0600-\u06FF\w]+', text.lower())
        # Filter stop words (basic)
        stop = {"the", "and", "or", "of", "in", "for", "to", "a", "an", "pack", "model", "3d", "asset"}
        return {w for w in words if len(w) >= 3 and w not in stop}
    
    def get_keyword_weights(self, category: str) -> dict:
        """Get learned keyword weights for a category."""
        return self.data["keyword_weights"].get(category, {})
    
    def get_category_prior(self, category: str) -> float:
        """Get prior probability for category based on corrections."""
        total = sum(self.data["category_priors"].values())
        if total == 0:
            return 0.0
        return self.data["category_priors"].get(category, 0) / total
    
    def adjust_fallback_score(self, base_scores: dict, pack_name: str, files_sample: list = None) -> dict:
        """Adjust deterministic fallback scores using learned weights."""
        adjusted = base_scores.copy()
        keywords = self._extract_keywords(pack_name)
        if files_sample:
            for f in files_sample:
                keywords.update(self._extract_keywords(f))
        
        for cat, weights in self.data["keyword_weights"].items():
            if cat not in adjusted:
                adjusted[cat] = 0.0
            boost = sum(weights.get(kw, 0) for kw in keywords)
            adjusted[cat] += boost * 0.1  # Scale factor
        
        # Normalize
        total = sum(adjusted.values())
        if total > 0:
            adjusted = {k: v/total for k, v in adjusted.items()}
        
        return adjusted
    
    def get_stats(self) -> dict:
        """Get learning statistics."""
        return {
            "total_corrections": len(self.data["corrections"]),
            "categories_learned": len(self.data["keyword_weights"]),
            "total_keywords": sum(len(w) for w in self.data["keyword_weights"].values()),
            "category_priors": self.data["category_priors"],
            "recent_corrections": self.data["corrections"][-5:] if self.data["corrections"] else []
        }

# Global instance
_learnings = None

def get_learnings() -> IngestionLearnings:
    global _learnings
    if _learnings is None:
        _learnings = IngestionLearnings()
    return _learnings

if __name__ == "__main__":
    l = get_learnings()
    print(json.dumps(l.get_stats(), ensure_ascii=False, indent=2))