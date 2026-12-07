# Unified AI Intelligence Integration for Game Asset Studio
# =========================================================
# Combines: Local Pipeline + FileOrganizer + SenseTree + Custom modules

import asyncio
import sys
from pathlib import Path
from typing import Dict, List, Optional, Any, Union
from dataclasses import dataclass, field
from enum import Enum

# Add integrations to path
INTEGRATIONS_PATH = Path(__file__).parent
if str(INTEGRATIONS_PATH) not in sys.path:
    sys.path.insert(0, str(INTEGRATIONS_PATH))

# Import integration modules
try:
    from integrations.fileorganizer_3d import (
        classify_3d_asset, classify_batch, get_3d_categories,
        extract_3d_metadata, FO3DClassificationResult,
        FILEORGANIZER_AVAILABLE
    )
except ImportError as e:
    FILEORGANIZER_AVAILABLE = False
    print(f"[WARN] FileOrganizer integration not available: {e}")

try:
    from integrations.sensetree_cli import SenseTreeSync, SenseTreeCLI, SENSETREE_AVAILABLE
except ImportError as e:
    SENSETREE_AVAILABLE = False
    print(f"[WARN] SenseTree integration not available: {e}")

# Import local pipeline modules
try:
    import ingestion_classifier as local_classifier
    LOCAL_PIPELINE_AVAILABLE = True
except ImportError:
    LOCAL_PIPELINE_AVAILABLE = False


class EngineType(Enum):
    LOCAL = "local_pipeline"
    FILEORGANIZER = "fileorganizer"
    SENSETREE = "sensetree"
    HYBRID = "hybrid"


@dataclass
class UnifiedClassificationResult:
    """Unified result from all classification engines."""
    category: str
    subcategory: str = ""
    confidence: float = 0.0  # 0.0 - 1.0
    engine: EngineType = EngineType.HYBRID
    metadata: Dict[str, Any] = field(default_factory=dict)
    all_results: List[Dict] = field(default_factory=list)


@dataclass
class UnifiedSearchResult:
    path: str
    score: float
    engine: EngineType
    snippet: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)


class GameAssetIntelligence:
    """
    Unified intelligence engine for Game Asset Studio.
    
    Combines:
    - Local Pipeline (ingestion_classifier, perceptual_dedup, undo_ledger, ingestion_learnings)
    - FileOrganizer (3D asset classification, Ollama AI, 3D metadata routing)
    - SenseTree (Semantic search, Agentic reorganization, ONNX embeddings)
    """
    
    def __init__(self, config: Dict = None):
        self.config = config or {}
        self.use_local = self.config.get("use_local", True)
        self.use_fileorganizer = self.config.get("use_fileorganizer", FILEORGANIZER_AVAILABLE)
        self.use_sensetree = self.config.get("use_sensetree", SENSETREE_AVAILABLE)
        
        # Initialize engines
        self.sensetree = SenseTreeSync() if SENSETREE_AVAILABLE else None
        self.fileorganizer_available = FILEORGANIZER_AVAILABLE
        
        # Engine priority for classification (highest first)
        self.engine_priority = [
            EngineType.FILEORGANIZER,  # Best for 3D assets
            EngineType.LOCAL,          # Good general purpose
            EngineType.SENSETREE,      # Best for semantic understanding
        ]
    
    async def classify_asset(self, file_path: Path, 
                             engines: List[EngineType] = None) -> UnifiedClassificationResult:
        """
        Classify an asset using all available engines.
        
        Args:
            file_path: Path to asset file or folder
            engines: List of engines to use (default: all available)
        
        Returns:
            UnifiedClassificationResult with best result and all engine results
        """
        engines = engines or [e for e in self.engine_priority if self._is_engine_available(e)]
        all_results = []
        
        # Run all engines in parallel
        tasks = []
        
        if EngineType.FILEORGANIZER in engines and self.fileorganizer_available:
            tasks.append(self._classify_fileorganizer(file_path))
        
        if EngineType.LOCAL in engines and LOCAL_PIPELINE_AVAILABLE:
            tasks.append(self._classify_local(file_path))
        
        if EngineType.SENSETREE in engines and SENSETREE_AVAILABLE:
            tasks.append(self._classify_sensetree(file_path))
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                print(f"[WARN] Engine {engines[i].value} failed: {result}")
            elif result:
                all_results.append(result)
        
        # Select best result (highest confidence)
        if all_results:
            best = max(all_results, key=lambda r: r.confidence)
            return UnifiedClassificationResult(
                category=best.category,
                subcategory=best.subcategory,
                confidence=best.confidence,
                engine=best.engine,
                metadata=best.metadata,
                all_results=[r.__dict__ for r in all_results]
            )
        
        return UnifiedClassificationResult(
            category="unknown", confidence=0.0, engine=EngineType.HYBRID,
            metadata={"error": "All engines failed"}
        )
    
    async def _classify_fileorganizer(self, file_path: Path):
        """Classify using FileOrganizer."""
        from integrations.fileorganizer_3d import classify_3d_asset, FO3DClassificationResult
        
        result = classify_3d_asset(file_path, use_ollama=True)
        return FO3DClassificationResult(
            category=result.category,
            subcategory=result.subcategory,
            confidence=result.confidence,
            engine=EngineType.FILEORGANIZER,
            metadata=result.metadata
        )
    
    async def _classify_local(self, file_path: Path):
        """Classify using local pipeline."""
        from ingestion_classifier import classify_inbox_folder
        
        files_sample = [f.name for f in file_path.rglob("*") if f.is_file()][:10]
        result = local_classifier.classify_inbox_folder(
            name=file_path.stem,
            files_manifest=files_sample
        )
        
        return UnifiedClassificationResult(
            category=result.category,
            subcategory=result.sub_category,
            confidence=result.confidence,
            engine=EngineType.LOCAL,
            metadata={
                "sub_category": result.sub_category,
                "track": result.track,
                "route_used": result.route_used,
                "model_used": result.model_used
            }
        )
    
    async def _classify_sensetree(self, file_path: Path):
        """Classify using SenseTree semantic search + agentic."""
        sensetree = SenseTreeSync()
        
        # Use SenseTree search to understand the asset
        query = f"3D asset {file_path.stem} classification"
        results = sensetree.search(
            query=query,
            folder=str(file_path.parent),
            limit=5
        )
        
        if results:
            best = results[0]
            return UnifiedClassificationResult(
                category=best.get('category', 'unknown'),
                confidence=best.get('score', 0.0),
                engine=EngineType.SENSETREE,
                metadata=best.get('metadata', {})
            )
        
        return None
    
    async def semantic_search(self, query: str, folder: str = None,
                              limit: int = 20) -> List[Dict]:
        """Hybrid semantic search across all engines."""
        all_results = []
        
        # SenseTree: Best for semantic search (BM25 + FAISS + Rerank)
        if SENSETREE_AVAILABLE:
            try:
                sensetree = SenseTreeSync()
                results = self.sensetree.search(query, folder, limit)
                for r in results:
                    all_results.append(UnifiedSearchResult(
                        path=r['path'],
                        score=r['score'],
                        engine=EngineType.SENSETREE,
                        snippet=r.get('snippet', ''),
                        metadata=r.get('metadata', {})
                    ))
            except Exception as e:
                print(f"[WARN] SenseTree search failed: {e}")
        
        # FileOrganizer search (if implemented)
        # Would need to add search to FileOrganizer integration
        
        # Local pipeline search (via gallery or DB)
        # Could query knowledge.db directly
        
        # Deduplicate and sort
        seen = set()
        unique = []
        for r in sorted(all_results, key=lambda x: x.score, reverse=True):
            if x.path not in seen:
                seen.add(x.path)
                unique.append(x.__dict__)
        
        return unique[:limit]
    
    async def reorganize_folder(self, folder: Path, 
                                preview_only: bool = True) -> Dict:
        """Reorganize folder using all engines."""
        proposals = []
        
        # SenseTree: Agentic proposals with approval workflow
        if SENSETREE_AVAILABLE:
            try:
                sensetree = SenseTreeSync()
                st_props = sensetree.propose_reorganization(str(folder))
                for p in st_props:
                    p['engine'] = 'sensetree'
                    proposals.append(p)
            except Exception as e:
                print(f"[WARN] SenseTree reorganization failed: {e}")
        
        # FileOrganizer: Dry-run planner
        # Would use FileOrganizer's dry_run_planner
        
        return {
            "folder": str(folder),
            "preview_only": preview_only,
            "proposals": proposals,
            "total_moves": len(proposals)
        }
    
    async def index_all(self, folders: List[Path]) -> Dict:
        """Index folders in all engines."""
        results = {"sensetree": {}, "fileorganizer": {}, "local": {}}
        
        for folder in folders:
            # SenseTree indexing
            if SENSETREE_AVAILABLE:
                try:
                    sensetree = SenseTreeSync()
                    success = sensetree.index_folder(str(folder))
                    results["sensetree"][str(folder)] = "indexed" if success else "failed"
                except Exception as e:
                    results["sensetree"][str(folder)] = f"failed: {e}"
            
            # FileOrganizer indexing (via watch daemon)
            if FILEORGANIZER_AVAILABLE:
                # FileOrganizer has watch_daemon.py
                results["fileorganizer"][str(folder)] = "watch_daemon_configured"
            
            # Local pipeline indexing (via process_inbox_downloads)
            results["local"][str(folder)] = "process_inbox_downloads"
        
        return results
    
    def audit_and_dedup(self, folder: Path, scanner: str = "broken_files", dedup_mode: str = "files") -> Dict:
        """Run FileOrganizer read-only cleanup & dedup scans before AI classification."""
        from integrations import fileorganizer_tools as ft
        return {
            "cleanup": ft.run_cleanup_scan(scanner=scanner, target_root=folder),
            "dedup": ft.run_dedup_scan(mode=dedup_mode, target_root=folder),
        }

    def index_visual_clip(self, image_root: Path, rebuild: bool = False) -> Dict:
        """Build/update local CLIP ViT-L-14 visual index via sqlite-vec."""
        from integrations import fileorganizer_tools as ft
        return ft.run_clip_index(image_root=image_root, rebuild=rebuild)

    def search_similar_visual(self, query_image: Path, limit: int = 10) -> Dict:
        """Find nearest visual matches in the library using CLIP."""
        from integrations import fileorganizer_tools as ft
        return ft.run_clip_index(query_image=query_image, limit=limit)

    def scan_audio_metadata(self, audio_root: Path, apply: bool = False) -> Dict:
        """Inspect/tag audio files via FileOrganizer music_run.py."""
        from integrations import fileorganizer_tools as ft
        return ft.run_music_scan(audio_root=audio_root, apply=apply)

    def get_engine_status(self) -> Dict:
        """Get status of all engines."""
        return {
            "local_pipeline": {
                "available": LOCAL_PIPELINE_AVAILABLE,
                "modules": ["ingestion_classifier", "perceptual_dedup", "undo_ledger", "ingestion_learnings"]
            },
            "fileorganizer": {
                "available": FILEORGANIZER_AVAILABLE,
                "features": ["3d_classification", "ollama_ai", "metadata_routing", "dedup", "cleanup_scanners"]
            },
            "sensetree": {
                "available": SENSETREE_AVAILABLE,
                "features": ["semantic_search", "agentic_reorg", "onnx_embeddings", "mcp_server", "vision_ai"]
            }
        }


# Convenience functions
async def classify_asset(file_path: Path, 
                         engines: List[EngineType] = None) -> UnifiedClassificationResult:
    """Main entry point for asset classification."""
    intelligence = GameAssetIntelligence()
    return await intelligence.classify_asset(file_path, engines)


async def search_assets(query: str, folder: str = None, 
                        limit: int = 20) -> List[Dict]:
    """Main entry point for semantic search."""
    intelligence = GameAssetIntelligence()
    return await intelligence.semantic_search(query, folder, limit)


async def reorganize_assets(folder: Path, preview: bool = True) -> Dict:
    """Main entry point for folder reorganization."""
    intelligence = GameAssetIntelligence()
    return await intelligence.reorganize_folder(folder, preview)


async def index_assets(folders: List[Path]) -> Dict:
    """Main entry point for indexing."""
    intelligence = GameAssetIntelligence()
    return await intelligence.index_all(folders)


# CLI for testing
if __name__ == "__main__":
    import sys
    
    async def main():
        if len(sys.argv) < 2:
            print("Usage: python -m integrations.unified_ai [classify|search|reorganize|index] [args...]")
            return
        
        cmd = sys.argv[1]
        intelligence = GameAssetIntelligence()
        
        if cmd == "classify":
            if len(sys.argv) < 3:
                print("Usage: classify <file_path>")
                return
            path = Path(sys.argv[2])
            result = await intelligence.classify_asset(path)
            print(f"Category: {result.category}")
            print(f"Subcategory: {result.subcategory}")
            print(f"Confidence: {result.confidence:.2f}")
            print(f"Engine: {result.engine.value}")
            print(f"All results: {len(result.all_results)}")
        
        elif cmd == "search":
            if len(sys.argv) < 3:
                print("Usage: search <query> [folder]")
                return
            query = sys.argv[2]
            folder = sys.argv[3] if len(sys.argv) > 3 else None
            results = await search_assets(query, folder)
            for r in results[:10]:
                print(f"  {r['path']} - {r['score']:.3f} ({r['engine']})")
        
        elif cmd == "reorganize":
            if len(sys.argv) < 3:
                print("Usage: reorganize <folder> [--apply]")
                return
            folder = Path(sys.argv[2])
            preview = "--apply" not in sys.argv
            result = await intelligence.reorganize_folder(folder, preview)
            print(f"Proposals: {len(result['proposals'])}")
            for p in result['proposals'][:5]:
                print(f"  {p}")
        
        elif cmd == "index":
            folders = [Path(f) for f in sys.argv[2:]]
            if not folders:
                folders = [Path(r"G:\Games-dev\Assets\00_Inbox_Downloads")]
            result = await intelligence.index_all(folders)
            print(f"Indexing results: {result}")
        
        elif cmd == "status":
            intelligence = GameAssetIntelligence()
            status = intelligence.get_engine_status()
            print(json.dumps(status, indent=2))
        
        else:
            print(f"Unknown command: {cmd}")
    
    asyncio.run(main())