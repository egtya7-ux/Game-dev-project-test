"""Primary classification by file extension for asset intake."""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class ClassificationResult:
    """Result of classifying a file."""
    category: str
    subcategory: Optional[str] = None
    confidence: float = 1.0
    is_supported: bool = True
    notes: str = ""


# Extension to category mapping (primary classification)
EXTENSION_CATEGORIES = {
    # 3D Models
    '.fbx': '3D Model',
    '.obj': '3D Model',
    '.blend': '3D Model',
    '.gltf': '3D Model',
    '.glb': '3D Model',
    '.dae': '3D Model',
    '.3ds': '3D Model',
    '.stl': '3D Model',
    '.ply': '3D Model',
    '.ma': '3D Model',
    '.mb': '3D Model',
    '.max': '3D Model',
    '.c4d': '3D Model',
    '.lwo': '3D Model',
    '.lws': '3D Model',
    '.xsi': '3D Model',
    '.vdb': '3D Model',

    # Unity/Unreal Assets
    '.unitypackage': 'Unity Asset',
    '.uasset': 'Unreal Asset',
    '.umap': 'Unreal Asset',
    '.upk': 'Unreal Asset',
    '.uc': 'Unreal Asset',

    # Images
    '.png': 'Image',
    '.jpg': 'Image',
    '.jpeg': 'Image',
    '.tga': 'Image',
    '.bmp': 'Image',
    '.tif': 'Image',
    '.tiff': 'Image',
    '.exr': 'Image',
    '.hdr': 'Image',
    '.psd': 'Image',
    '.psb': 'Image',
    '.webp': 'Image',
    '.avif': 'Image',
    '.heic': 'Image',
    '.heif': 'Image',
    '.dds': 'Image',
    '.ktx': 'Image',
    '.pvr': 'Image',
    '.astc': 'Image',

    # Textures
    '.mat': 'Texture',
    '.material': 'Texture',
    '.shader': 'Texture',
    '.cginc': 'Texture',
    '.hlsl': 'Texture',
    '.glsl': 'Texture',
    '.usf': 'Texture',
    '.ush': 'Texture',

    # Audio
    '.wav': 'Audio',
    '.mp3': 'Audio',
    '.ogg': 'Audio',
    '.flac': 'Audio',
    '.aiff': 'Audio',
    '.aif': 'Audio',
    '.m4a': 'Audio',
    '.opus': 'Audio',
    '.wma': 'Audio',
    '.mid': 'Audio',
    '.midi': 'Audio',

    # Video
    '.mp4': 'Video',
    '.mov': 'Video',
    '.avi': 'Video',
    '.mkv': 'Video',
    '.webm': 'Video',
    '.flv': 'Video',
    '.wmv': 'Video',
    '.mpg': 'Video',
    '.mpeg': 'Video',
    '.m4v': 'Video',
    '.3gp': 'Video',
    '.ogv': 'Video',

    # Archives
    '.zip': 'Archive',
    '.tar': 'Archive',
    '.gz': 'Archive',
    '.tgz': 'Archive',
    '.tar.gz': 'Archive',
    '.rar': 'Archive',
    '.7z': 'Archive',

    # Documents
    '.pdf': 'Document',
    '.txt': 'Document',
    '.md': 'Document',
    '.doc': 'Document',
    '.docx': 'Document',
    '.rtf': 'Document',
    '.odt': 'Document',

    # Scripts/Code
    '.py': 'Script',
    '.cs': 'Script',
    '.js': 'Script',
    '.ts': 'Script',
    '.jsx': 'Script',
    '.tsx': 'Script',
    '.sh': 'Script',
    '.bat': 'Script',
    '.cmd': 'Script',
    '.ps1': 'Script',
    '.lua': 'Script',
    '.json': 'Data',
    '.xml': 'Data',
    '.yaml': 'Data',
    '.yml': 'Data',
    '.ini': 'Data',
    '.cfg': 'Data',
    '.toml': 'Data',

    # Fonts
    '.ttf': 'Font',
    '.otf': 'Font',
    '.woff': 'Font',
    '.woff2': 'Font',
    '.eot': 'Font',

    # Data/Scene formats
    '.scene': 'Scene',
    '.prefab': 'Scene',
    '.asset': 'Data',
    '.mat': 'Material',
    '.anim': 'Animation',
    '.controller': 'Animation',
    '.avatar': 'Animation',

    # CAD/Engineering
    '.step': 'CAD',
    '.stp': 'CAD',
    '.iges': 'CAD',
    '.igs': 'CAD',
    '.sat': 'CAD',
    '.sab': 'CAD',
    '.dwg': 'CAD',
    '.dxf': 'CAD',
}

# Subcategory mapping for more specific classification
EXTENSION_SUBCATEGORIES = {
    # 3D Model subcategories
    '.fbx': 'FBX',
    '.obj': 'OBJ',
    '.blend': 'Blender',
    '.gltf': 'glTF',
    '.glb': 'GLB',
    '.dae': 'Collada',
    '.3ds': '3DS',
    '.stl': 'STL',
    '.ply': 'PLY',
    '.ma': 'Maya ASCII',
    '.mb': 'Maya Binary',
    '.max': '3ds Max',
    '.c4d': 'Cinema 4D',
    '.lwo': 'LightWave',
    '.lws': 'LightWave Scene',
    '.xsi': 'Softimage',
    '.vdb': 'OpenVDB',

    # Image subcategories
    '.png': 'PNG',
    '.jpg': 'JPEG',
    '.jpeg': 'JPEG',
    '.tga': 'TGA',
    '.bmp': 'BMP',
    '.tif': 'TIFF',
    '.tiff': 'TIFF',
    '.exr': 'OpenEXR',
    '.hdr': 'HDR',
    '.psd': 'Photoshop',
    '.psb': 'Photoshop Large',
    '.webp': 'WebP',
    '.avif': 'AVIF',
    '.heic': 'HEIC',
    '.heif': 'HEIF',
    '.dds': 'DDS',
    '.ktx': 'KTX',
    '.pvr': 'PVR',
    '.astc': 'ASTC',

    # Audio subcategories
    '.wav': 'WAV',
    '.mp3': 'MP3',
    '.ogg': 'OGG',
    '.flac': 'FLAC',
    '.aiff': 'AIFF',
    '.aif': 'AIFF',
    '.m4a': 'M4A',
    '.opus': 'Opus',
    '.wma': 'WMA',
    '.mid': 'MIDI',
    '.midi': 'MIDI',

    # Video subcategories
    '.mp4': 'MP4',
    '.mov': 'QuickTime',
    '.avi': 'AVI',
    '.mkv': 'Matroska',
    '.webm': 'WebM',
    '.flv': 'FLV',
    '.wmv': 'WMV',
    '.mpg': 'MPEG',
    '.mpeg': 'MPEG',
    '.m4v': 'M4V',
    '.3gp': '3GP',
    '.ogv': 'OGV',

    # Archive subcategories
    '.zip': 'ZIP',
    '.tar': 'TAR',
    '.gz': 'GZIP',
    '.tgz': 'TGZ',
    '.tar.gz': 'TAR.GZ',
    '.rar': 'RAR',
    '.7z': '7-Zip',
}


class FileClassifier:
    """Classifies files by extension."""

    def __init__(self):
        self.extension_categories = EXTENSION_CATEGORIES
        self.extension_subcategories = EXTENSION_SUBCATEGORIES

    def classify(self, file_path: Path) -> ClassificationResult:
        """Classify a file by its extension."""
        extension = file_path.suffix.lower()

        # Handle compound extensions like .tar.gz
        if (
            extension == '.gz'
            and len(file_path.suffixes) > 1
            and file_path.suffixes[-2] == '.tar'
        ):
            extension = '.tar.gz'

        category = self.extension_categories.get(extension)
        if category is None:
            return ClassificationResult(
                category="Unknown",
                subcategory=None,
                confidence=0.0,
                is_supported=False,
                notes=f"Unsupported extension: {extension}",
            )

        subcategory = self.extension_subcategories.get(extension)
        return ClassificationResult(
            category=category,
            subcategory=subcategory,
            confidence=1.0,
            is_supported=True,
        )

    def is_supported_extension(self, file_path: Path) -> bool:
        """Check if a file extension is supported."""
        extension = file_path.suffix.lower()
        if extension == '.gz' and len(file_path.suffixes) > 1 and file_path.suffixes[-2] == '.tar':
            extension = '.tar.gz'
        return extension in self.extension_categories

    def get_category_for_extension(self, extension: str) -> Optional[str]:
        """Get category for a given extension."""
        return self.extension_categories.get(extension.lower())


def classify_file(file_path: Path) -> ClassificationResult:
    """Convenience function to classify a single file."""
    classifier = FileClassifier()
    return classifier.classify(file_path)