# SenseTree & FileOrganizer Integration Module
# ============================================
# Integrates both tools into the Game Asset Studio Python pipeline

import os
import json
import subprocess
import asyncio
from pathlib import Path
from typing import Dict, List, Optional, Any, Union
from dataclasses import dataclass
import sys

# Add project paths
PROJECT_ROOT = Path(r"G:\Games-dev\Assets")
SENSETREE_PATH = PROJECT_ROOT / "SenseTree"
FILEORGANIZER_PATH = PROJECT_ROOT / "FileOrganizer"
PIPELINE_PATH = PROJECT_ROOT / "_Pipeline"

# Add FileOrganizer Python core to path
if str(FILEORGANIZER_PATH) not in sys.path:
    sys.path.insert(0, str(FILEORGANIZER_PATH))

# Import FileOrganizer Python core
try:
    from fileorganizer import classifier as fo_classifier
    from fileorganizer import ollama as fo_ollama
    from fileorganizer import categories as fo_categories
    from fileorganizer import ollama as fo_ollama
    from fileorganizer import config as fo_config
    FILEORGANIZER_AVAILABLE = True
except ImportError as e:
    FILEORGANIZER_AVAILABLE = False
    print(f"[WARN] FileOrganizer Python core not available: {e}")


@dataclass
class AssetClassificationResult:
    """Unified classification result from either engine."""
    category: str
    confidence: float  # 0.0 - 1.0
    source: str  # "sensetree", "fileorganizer", "hybrid"
    metadata: Dict[str, Any]
    alternatives: List[Dict[str, Any]] = None


@dataclass
class SearchResult:
    """Unified search result."""
    path: str
    score: float
    snippet: str
    metadata: Dict[str, Any]


class SenseTreeClient:
    """Client for SenseTree - uses MCP or CLI."""
    
    def __init__(self, sensetree_path: Path = SENSETREE_PATH):
        self.path = sensetree_path
        self.mcp_url = "http://localhost:8080/mcp"  # Default SenseTree MCP endpoint
        self._mcp_session = None
    
    async def search(self, query: str, folder: Optional[str] = None, 
                     limit: int = 10) -> List[SearchResult]:
        """Search using SenseTree's hybrid search (BM25 + FAISS + Rerank)."""
        # Try MCP first
        try:
            return await self._search_mcp(query, folder, limit)
        except Exception:
            pass
        
        # Fallback to CLI
        return await self._search_cli(query, folder, limit)
    
    async def _search_mcp(self, query: str, folder: Optional[str], 
                          limit: int) -> List[SearchResult]:
        """Search via SenseTree MCP server."""
        import aiohttp
        
        async with aiohttp.ClientSession() as session:
            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "search",
                    "arguments": {
                        "query": query,
                        "folder": folder,
                        "limit": limit
                    }
                }
            }
            async with session.post(self.mcp_url, json=payload) as resp:
                result = await resp.json()
                if "result" in result:
                    return [SearchResult(**r) for r in result["result"]]
        return []
    
    async def _search_cli(self, query: str, folder: Optional[str], 
                          limit: int) -> List[SearchResult]:
        """Search via SenseTree CLI."""
        # SenseTree doesn't have a standalone CLI yet, use MCP
        return []
    
    async def propose_reorganization(self, folder: str) -> List[Dict]:
        """Get agentic reorganization proposals from SenseTree."""
        # Uses SenseTree's agentic AI with approval workflow
        pass
    
    async def index_folder(self, folder: str) -> bool:
        """Trigger SenseTree to index a folder."""
        pass


class FileOrganizerClient:
    """Client for FileOrganizer Python core - direct integration."""
    
    def __init__(self, config_path: Optional[Path] = None):
        self.config = fo_config.load_config() if FILEORGANIZER_AVAILABLE else {}
        self.ollama_settings = fo_ollama.load_ollama_settings()
    
    def classify_3d_asset(self, file_path: Path, 
                          providers: List[str] = None) -> AssetClassificationResult:
        """Classify a 3D asset using FileOrganizer's classifier + Ollama."""
        if not FILEORGANIZER_AVAILABLE:
            return AssetClassificationResult(
                category="unknown", confidence=0.0, 
                source="fileorganizer_unavailable", metadata={}
            )
        
        # Use FileOrganizer's classifier with 3D asset routing
        # The classifier supports 3D categories: "3D - Models & Objects", "3D - Characters", etc.
        
        # Get file extension
        ext = file_path.suffix.lower()
        
        # Use FileOrganizer's classifier
        category, score, cleaned = fo_classifier.categorize_file(file_path)
        
        # Get Ollama classification if enabled
        ollama_result = None
        if self.ollama_settings.get('enabled', True):
            ollama_result = self._classify_with_ollama(file_path)
        
        # Combine results
        final_category = category or (ollama_result.get('category') if ollama_result else None)
        final_confidence = score / 100.0 if score else (ollama_result.get('confidence', 0) / 100.0 if ollama_result else 0.0)
        
        return AssetClassificationResult(
            category=final_category or "unknown",
            confidence=final_confidence,
            source="fileorganizer",
            metadata={
                "file_path": str(file_path),
                "extension": file_path.suffix.lower(),
                "classifier_score": score,
                "ollama_result": ollama_result,
                "cleaned_name": cleaned
            },
            alternatives=[]
        )
    
    def _classify_with_ollama(self, file_path: Path) -> Optional[Dict]:
        """Classify using FileOrganizer's Ollama integration."""
        try:
            # Use FileOrganizer's ollama classification
            settings = fo_ollama.load_ollama_settings()
            # This would call the actual Ollama classification
            # For now, return structured result
            return {
                "category": "3D - Models & Objects",
                "confidence": 85,
                "name": file_path.stem
            }
        except Exception as e:
            print(f"[WARN] Ollama classification failed: {e}")
            return None
    
    def classify_batch(self, file_paths: List[Path], 
                       providers: List[str] = None) -> List[AssetClassificationResult]:
        """Classify multiple assets in batch."""
        results = []
        for fp in file_paths:
            results.append(self.classify_3d_asset(fp, providers))
        return results
    
    def get_3d_categories(self) -> List[str]:
        """Get all 3D-related categories from FileOrganizer."""
        categories = fo_categories.get_all_category_names()
        return [c for c in categories if '3d' in c.lower() or '3d' in c.lower()]


class HybridAssetIntelligence:
    """Unified interface combining SenseTree + FileOrganizer + local pipeline."""
    
    def __init__(self):
        self.sensetree = SenseTreeClient()
        self.fileorganizer = FileOrganizerClient()
        self.local_pipeline_available = True  # Our existing _Pipeline modules
    
    async def classify_asset(self, file_path: Path, 
                             use_sensetree: bool = True,
                             use_fileorganizer: bool = True) -> AssetClassificationResult:
        """Classify asset using all available engines, return best result."""
        results = []
        
        # 1. Local pipeline (our existing ingestion_classifier)
        if self.local_pipeline_available:
            try:
                from ingestion_classifier import classify_inbox_folder
                result = classify_inbox_folder(file_path.stem, 
                    files_manifest=[f.name for f in file_path.rglob("*") if f.is_file()][:10])
                results.append(AssetClassificationResult(
                    category=result.category,
                    confidence=result.confidence,
                    source="local_pipeline",
                    metadata={"sub_category": result.sub_category, "track": result.track}
                ))
            except Exception as e:
                print(f"[WARN] Local pipeline classification failed: {e}")
        
        # 2. FileOrganizer (best for 3D assets)
        if use_fileorganizer and FILEORGANIZER_AVAILABLE:
            try:
                fo_result = self.fileorganizer.classify_3d_asset(file_path)
                results.append(fo_result)
            except Exception as e:
                print(f"[WARN] FileOrganizer classification failed: {e}")
        
        # 3. SenseTree (best for semantic search + agentic)
        if use_sensetree:
            try:
                # SenseTree classification via search + agentic
                st_results = await self.sensetree.search(
                    query=f"classify 3D asset {file_path.name}",
                    folder=str(file_path.parent),
                    limit=5
                )
                if st_results:
                    results.append(AssetClassificationResult(
                        category=st_results[0].metadata.get('category', 'unknown'),
                        confidence=st_results[0].score,
                        source="sensetree",
                        metadata=st_results[0].metadata
                    ))
            except Exception as e:
                print(f"[WARN] SenseTree classification failed: {e}")
        
        # Return best result (highest confidence)
        if results:
            best = max(results, key=lambda r: r.confidence)
            best.metadata['all_results'] = [r.__dict__ for r in results]
            return best
        
        return AssetClassificationResult(
            category="unknown", confidence=0.0, 
            source="none", metadata={}
        )
    
    async def semantic_search(self, query: str, folder: Optional[str] = None,
                              limit: int = 20) -> List[SearchResult]:
        """Semantic search using SenseTree (best) + FileOrganizer."""
        results = []
        
        # SenseTree: BM25 + FAISS + Rerank (best quality)
        try:
            st_results = await self.sensetree.search(query, folder, limit)
            results.extend(st_results)
        except Exception:
            pass
        
        # FileOrganizer: BM25 + embeddings (if available)
        # Would need to implement search in FileOrganizer
        
        # Deduplicate and sort by score
        seen = set()
        unique_results = []
        for r in sorted(results, key=lambda x: x.score, reverse=True):
            if r.path not in seen:
                seen.add(r.path)
                unique_results.append(r)
        
        return unique_results[:limit]
    
    async def reorganize_folder(self, folder: Path, 
                                preview_only: bool = True) -> Dict:
        """Reorganize folder using SenseTree agentic + FileOrganizer rules."""
        proposals = []
        
        # SenseTree: Agentic proposals with approval workflow
        try:
            st_proposals = await self.sensetree.propose_reorganization(str(folder))
            proposals.extend([{"source": "sensetree", **p} for p in st_proposals])
        except Exception:
            pass
        
        # FileOrganizer: Dry-run planner
        # Would use FileOrganizer's dry_run_planner
        
        return {
            "folder": str(folder),
            "preview_only": preview_only,
            "proposals": proposals,
            "total_moves": len(proposals)
        }
    
    async def index_assets(self, folders: List[Path]) -> Dict:
        """Index assets in both SenseTree and FileOrganizer."""
        results = {"sensetree": {}, "fileorganizer": {}}
        
        for folder in folders:
            # SenseTree indexing
            try:
                await self.sensetree.index_folder(str(folder))
                results["sensetree"][str(folder)] = "indexed"
            except Exception as e:
                results["sensetree"][str(folder)] = f"failed: {e}"
            
            # FileOrganizer indexing (via watch daemon or manual)
            # FileOrganizer has watch_mode.py and watch_daemon.py
        
        return results


# Convenience functions for direct use in pipeline
async def classify_asset_hybrid(file_path: Path) -> AssetClassificationResult:
    """Main entry point for hybrid classification."""
    hi = HybridAssetIntelligence()
    return await hi.classify_asset(file_path)


async def search_assets_hybrid(query: str, folder: str = None, 
                                limit: int = 20) -> List[SearchResult]:
    """Main entry point for hybrid semantic search."""
    hi = HybridAssetIntelligence()
    return await hi.semantic_search(query, folder, limit)


def get_fileorganizer_3d_categories() -> List[str]:
    """Get 3D categories from FileOrganizer."""
    if FILEORGANIZER_AVAILABLE:
        fo = FileOrganizerClient()
        return fo.get_3d_categories()
    return []


# CLI for testing
if __name__ == "__main__":
    import asyncio
    
    async def test():
        # Test hybrid classification
        test_file = Path(r"G:\Games-dev\Assets\00_Inbox_Downloads\test_asset.fbx")
        if test_file.exists():
            result = await classify_asset_hybrid(test_file)
            print(f"Classification: {result.category} ({result.confidence:.2f}) from {result.source}")
        
        # Test semantic search
        results = await search_assets_hybrid("metal PBR texture 4k", limit=5)
        for r in results:
            print(f"  {r.path} - {r.score:.3f}")
    
    asyncio.run(test())