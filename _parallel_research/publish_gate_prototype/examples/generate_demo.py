import base64
import json
import struct
from pathlib import Path

root = Path(__file__).resolve().parent / "demo_input"
root.mkdir(parents=True, exist_ok=True)

json_chunk = json.dumps({"asset": {"version": "2.0"}}).encode("utf-8")
json_chunk += b" " * ((-len(json_chunk)) % 4)
glb_length = 12 + 8 + len(json_chunk)
glb = (
    struct.pack("<4sII", b"glTF", 2, glb_length)
    + struct.pack("<II", len(json_chunk), 0x4E4F534A)
    + json_chunk
)
(root / "tree.glb").write_bytes(glb)

png_base64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/2N8AAAAASUVORK5CYII="
)
(root / "preview.png").write_bytes(base64.b64decode(png_base64))
print("Created isolated demo GLB and PNG files under", root)
