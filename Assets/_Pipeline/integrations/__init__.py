# Game Asset Studio - AI Integrations Package
# ============================================
# Unified interface for all AI engines

from typing import List, Dict

from .unified_ai import (
    GameAssetIntelligence,
    EngineType,
    UnifiedClassificationResult,
    UnifiedSearchResult,
    classify_asset,
    search_assets,
    reorganize_assets,
    index_assets,
)

from .fileorganizer_3d import (
    classify_3d_asset,
    classify_batch,
    get_3d_categories,
    extract_3d_metadata,
    FO3DClassificationResult,
    FILEORGANIZER_AVAILABLE,
)

from .sensetree_cli import (
    SenseTreeSync,
    SenseTreeCLI,
    SenseTreeSearchResult,
    SenseTreeProposal,
    SENSETREE_AVAILABLE,
)

from .ai_intelligence import (
    HybridAssetIntelligence,
    AssetClassificationResult,
    SearchResult,
)

__all__ = [
    # Unified AI
    "GameAssetIntelligence",
    "EngineType",
    "UnifiedClassificationResult",
    "UnifiedSearchResult",
    "classify_asset",
    "search_assets",
    "reorganize_assets",
    "index_assets",
    
    # FileOrganizer 3D
    "classify_3d_asset",
    "classify_batch",
    "get_3d_categories",
    "extract_3d_metadata",
    "FO3DClassificationResult",
    "FILEORGANIZER_AVAILABLE",
    
    # SenseTree
    "SenseTreeSync",
    "SenseTreeCLI",
    "SenseTreeSearchResult",
    "SenseTreeProposal",
    "SENSETREE_AVAILABLE",
    
    # Legacy
    "HybridAssetIntelligence",
    "AssetClassificationResult",
    "SearchResult",
]

# Engine availability status
ENGINES_STATUS = {
    "local_pipeline": True,  # Always available (our code)
    "fileorganizer": FILEORGANIZER_AVAILABLE,
    "sensetree": SENSETREE_AVAILABLE,
}

def get_available_engines() -> List[str]:
    """Get list of available engine names."""
    return [name for name, available in ENGINES_STATUS.items() if available]

def get_engine_capabilities() -> Dict[str, Dict]:
    """Get capabilities of each engine."""
    return {
        "local_pipeline": {
            "available": True,
            "classification": True,
            "deduplication": True,  # perceptual_dedup
            "rollback": True,        # undo_ledger
            "learning": True,        # ingestion_learnings
            "search": False,         # Limited
            "reorganization": False,
        },
        "fileorganizer": {
            "available": FILEORGANIZER_AVAILABLE,
            "classification": True,
            "3d_specialized": True,
            "ai_providers": ["ollama", "deepseek", "github_models"],
            "3d_metadata_routing": True,
            "deduplication": True,
            "cleanup_scanners": 6,
            "ollama_integration": True,
            "vision_ai": True,  # llama.cpp Qwen2.5-VL
            "perceptual_dedup": True,
            "cleanup_scanners": True,
        },
        "sensetree": {
            "available": SENSETREE_AVAILABLE,
            "semantic_search": True,
            "hybrid_search": True,  # BM25 + FAISS + Rerank
            "agentic_reorganization": True,
            "approval_workflow": True,
            "onnx_embeddings": True,  # multilingual-e5-small + bge-reranker
            "vision_ai": True,  # CLIP, image captioning
            "mcp_server": True,
            "content_extraction": True,  # PDF, DOCX, images, audio, video
            "image_search": True,  # CLIP embeddings
            "folder_audit": True,
        },
    }