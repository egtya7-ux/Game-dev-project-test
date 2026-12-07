# FileOrganizer 3D Asset Classifier Wrapper
# ===========================================
# Direct integration with FileOrganizer Python core for 3D asset classification

import sys
from pathlib import Path
from dataclasses import dataclass
from typing import Dict, Any, Optional, List

FILEORGANIZER_PATH = Path(r"G:\Games-dev\Assets\FileOrganizer")
if str(FILEORGANIZER_PATH) not in sys.path:
    sys.path.insert(0, str(FILEORGANIZER_PATH))

try:
    from fileorganizer import classifier as fo_classifier
    from fileorganizer import ollama as fo_ollama
    from fileorganizer import categories as fo_categories
    from fileorganizer import config as fo_config
    from fileorganizer import metadata as fo_metadata
    FILEORGANIZER_AVAILABLE = True
except ImportError as e:
    FILEORGANIZER_AVAILABLE = False
    print(f"[WARN] FileOrganizer not available: {e}")


@dataclass
class FO3DClassificationResult:
    """Classification result from FileOrganizer for 3D assets."""
    category: str
    subcategory: str
    confidence: float  # 0.0 - 1.0
    cleaned_name: str
    metadata: Dict[str, Any]
    ollama_result: Optional[Dict] = None
    source: str = "fileorganizer"


def get_3d_categories() -> List[str]:
    """Get all 3D-related categories from FileOrganizer."""
    if not FILEORGANIZER_AVAILABLE:
        return []
    from fileorganizer.categories import get_all_category_names
    all_cats = fo_categories.get_all_category_names()
    return [c for c in all_cats if '3d' in c.lower() or '3d' in c.lower()]


def classify_3d_asset(file_path: Path, 
                      use_ollama: bool = True,
                      ollama_providers: List[str] = None) -> FO3DClassificationResult:
    """
    Classify a 3D asset file using FileOrganizer's classifier + Ollama.
    
    Args:
        file_path: Path to the 3D asset file or folder
        use_ollama: Whether to use Ollama for AI classification
        ollama_providers: List of providers ['ollama', 'deepseek', 'github_models']
    
    Returns:
        FO3DClassificationResult with category, confidence, and metadata
    """
    if not FILEORGANIZER_AVAILABLE:
        return FO3DClassificationResult(
            category="unknown", subcategory="", confidence=0.0,
            cleaned_name=file_path.stem, metadata={}, 
            source="fileorganizer_unavailable"
        )
    
    # Get file info
    is_folder = file_path.is_dir()
    files = list(file_path.rglob("*")) if is_folder else [file_path]
    sample_files = [f for f in files if f.is_file()][:10]
    
    # Step 1: FileOrganizer's built-in tiered classifier (fingerprint/rules/metadata/fuzzy/context)
    tiered = fo_classifier.tiered_classify(
        file_path.name if is_folder else file_path.stem,
        folder_path=str(file_path) if is_folder else None,
    )
    category = tiered.get("category")
    score = tiered.get("confidence", 0)
    cleaned = tiered.get("cleaned_name", file_path.name)
    method = tiered.get("method", "tiered")
    detail = tiered.get("detail", "")
    
    # Step 2: Ollama AI classification if enabled
    ollama_result = None
    if use_ollama:
        ollama_result = _classify_with_ollama(file_path, sample_files)
    
    # Determine final category
    final_category = category
    if ollama_result and ollama_result.get('confidence', 0) > (score or 0):
        final_category = ollama_result.get('category', category)
        method = "ollama"
    
    # Determine 3D subcategory
    subcategory = _extract_3d_subcategory(final_category, file_path, sample_files)
    
    # Confidence: normalize to 0-1
    confidence = max(score or 0, ollama_result.get('confidence', 0) if ollama_result else 0) / 100.0
    
    # Extract metadata
    metadata = {
        "file_path": str(file_path),
        "is_folder": is_folder,
        "file_count": len(sample_files),
        "sample_files": [f.name for f in sample_files],
        "extension": file_path.suffix.lower(),
        "classifier_score": score,
        "method": method,
        "detail": detail,
        "tiered_metadata": tiered.get("metadata", {}),
        "ollama_result": ollama_result,
        "cleaned_name": cleaned
    }
    
    # Add 3D metadata if available
    if is_folder:
        try:
            metadata_3d = extract_3d_metadata(file_path)
            metadata["metadata_3d"] = metadata_3d
        except Exception:
            pass
    
    return FO3DClassificationResult(
        category=final_category or "unknown",
        subcategory=subcategory,
        confidence=confidence,
        cleaned_name=cleaned,
        metadata=metadata,
        ollama_result=ollama_result,
        source="fileorganizer"
    )


def _classify_with_ollama(folder_path: Path, sample_files: List[Path]) -> Optional[Dict]:
    """Classify using FileOrganizer's Ollama integration while respecting gpu.lock."""
    try:
        import studio_core
        if studio_core.GPU_LOCK.exists():
            pid, _ = studio_core._read_lock_info(studio_core.GPU_LOCK)
            if pid and studio_core._pid_is_alive(pid):
                return None
    except Exception:
        pass
    try:
        from fileorganizer.ollama import classify_folder
        # FileOrganizer's ollama.classify_folder expects a folder path
        result = classify_folder(folder_path)
        if result:
            return {
                "category": result.get("category", ""),
                "confidence": result.get("confidence", 0),
                "name": result.get("name", ""),
                "alternatives": result.get("alternatives", [])
            }
    except Exception as e:
        print(f"[WARN] Ollama classification failed: {e}")
    return None


def _extract_3d_subcategory(category: str, folder_path: Path, 
                            sample_files: List[Path]) -> str:
    """Extract 3D-specific subcategory from category and file analysis."""
    category_lower = (category or "").lower()
    
    if 'character' in category_lower or 'model' in category_lower:
        # Check for rigged/animated
        for f in sample_files:
            if f.suffix.lower() in ('.fbx', '.gltf', '.glb'):
                return "Character"
    elif 'prop' in category_lower or 'object' in category_lower:
        return "Prop"
    elif 'environment' in category_lower or 'scene' in category_lower:
        return "Environment"
    elif 'vehicle' in category_lower:
        return "Vehicle"
    elif 'weapon' in category_lower:
        return "Weapon"
    
    return "General"


def extract_3d_metadata(folder_path: Path) -> Dict[str, Any]:
    """Extract 3D-specific metadata from asset folder."""
    metadata = {
        "formats": [],
        "has_textures": False,
        "has_rig": False,
        "has_animations": False,
        "estimated_polycount": None,
        "texture_resolutions": []
    }
    
    files = list(folder_path.rglob("*"))
    
    for f in files:
        if not f.is_file():
            continue
        ext = f.suffix.lower()
        
        # 3D formats
        if ext in ('.fbx', '.obj', '.gltf', '.glb', '.usd', '.usda', '.usdc', '.usdz', 
                   '.blend', '.c4d', '.max', '.ma', '.mb', '.3ds', '.dae', '.stl'):
            metadata["formats"].append(ext)
        
        # Texture maps
        if ext in ('.png', '.jpg', '.jpeg', '.exr', '.tga', '.tif', '.tiff', '.hdr'):
            metadata["has_textures"] = True
            # Check for PBR maps
            name_lower = f.name.lower()
            if any(k in name_lower for k in ('_color', '_diff', '_albedo', '_basecolor')):
                metadata.setdefault("pbr_maps", []).append("albedo")
            if any(k in name_lower for k in ('_normal', '_nrm', '_nor')):
                metadata.setdefault("pbr_maps", []).append("normal")
            if any(k in name_lower for k in ('_rough', '_roughness')):
                metadata.setdefault("pbr_maps", []).append("roughness")
            if any(k in name_lower for k in ('_metal', '_metalness')):
                metadata.setdefault("pbr_maps", []).append("metalness")
            if any(k in name_lower for k in ('_disp', '_height', '_bump')):
                metadata.setdefault("pbr_maps", []).append("displacement")
            if any(k in name_lower for k in ('_ao', '_ambient', '_occlusion')):
                metadata.setdefault("pbr_maps", []).append("ao")
            
            # Try to get resolution from filename
            import re
            res_match = re.search(r'(\d+)k|(\d+)x(\d+)', f.name, re.IGNORECASE)
            if res_match:
                metadata["texture_resolutions"].append(f.name)
    
    return metadata


def classify_batch(file_paths: List[Path], 
                   use_ollama: bool = True) -> List[FO3DClassificationResult]:
    """Classify multiple 3D assets in batch."""
    results = []
    for fp in file_paths:
        try:
            result = classify_3d_asset(fp, use_ollama=use_ollama)
            results.append(result)
        except Exception as e:
            print(f"[WARN] Batch classification failed for {fp}: {e}")
            results.append(FO3DClassificationResult(
                category="error", subcategory="", confidence=0.0,
                cleaned_name=fp.stem, metadata={"error": str(e)},
                source="fileorganizer_error"
            ))
    return results


# CLI for testing
if __name__ == "__main__":
    import asyncio
    
    # Test on a sample folder
    test_folders = [
        Path(r"G:\Games-dev\Assets\02_3D_Assets\01_Characters"),
        Path(r"G:\Games-dev\Assets\00_Inbox_Downloads")
    ]
    
    for folder in test_folders:
        if folder.exists():
            print(f"\n=== Scanning: {folder} ===")
            for item in folder.iterdir():
                if item.is_dir():
                    result = classify_3d_asset(item, use_ollama=False)
                    print(f"  {item.name}: {result.category} ({result.confidence:.2f}) - {result.subcategory}")
                    if result.metadata.get("metadata_3d"):
                        print(f"    3D Meta: formats={result.metadata['metadata_3d'].get('formats')}, "
                              f"textures={result.metadata['metadata_3d'].get('has_textures')}")