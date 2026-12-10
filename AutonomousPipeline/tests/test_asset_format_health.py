import json, struct, tempfile, unittest
from pathlib import Path
from tools.asset_format_health import inspect_3d_file, scan_3d_assets

class TestAssetFormatHealth(unittest.TestCase):
 def test_glb_valid_and_corrupt_length(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/"x.glb"; payload=json.dumps({"asset":{"version":"2.0"},"meshes":[{}]}).encode(); payload+=b" "*((4-len(payload)%4)%4); chunk=struct.pack("<II",len(payload),0x4e4f534a)+payload; p.write_bytes(struct.pack("<4sII",b"glTF",2,12+len(chunk))+chunk)
   self.assertEqual(inspect_3d_file(p)["status"],"valid_structure")
   p.write_bytes(p.read_bytes()[:-1]); self.assertEqual(inspect_3d_file(p)["status"],"corrupt")
 def test_gltf_missing_and_embedded_resources(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/"x.gltf"; p.write_text(json.dumps({"asset":{"version":"2.0"},"buffers":[{"uri":"missing.bin"},{"uri":"data:application/octet-stream;base64,AA=="}]}))
   r=inspect_3d_file(p); self.assertEqual(r["status"],"needs_review"); self.assertIn("missing",[x["status"] for x in r["references"]]); self.assertIn("embedded",[x["status"] for x in r["references"]])
 def test_gltf_cross_table_invalid_indices(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/"bad.gltf"; p.write_text(json.dumps({"asset":{"version":"2.0"},"nodes":[{"mesh":7,"children":[9]}],"meshes":[{"primitives":[{"indices":4,"material":3,"attributes":{"POSITION":8}}]}],"animations":[{"samplers":[{"input":0,"output":5}],"channels":[{"sampler":4,"target":{"node":7}}]}]}))
   r=inspect_3d_file(p); self.assertEqual(r["status"],"needs_review"); self.assertTrue(any("invalid_reference" in x for x in r["issues"]))
 def test_gltf_valid_reference_graph(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/"ok.gltf"; p.write_text(json.dumps({"asset":{"version":"2.0"},"buffers":[{"byteLength":12}],"bufferViews":[{"buffer":0,"byteLength":12}],"accessors":[{"bufferView":0,"componentType":5126,"count":1,"type":"VEC3"}],"meshes":[{"primitives":[{"attributes":{"POSITION":0}}]}],"nodes":[{"mesh":0}],"scenes":[{"nodes":[0]}],"scene":0}))
   r=inspect_3d_file(p); self.assertEqual(r["status"],"valid_structure"); self.assertEqual(r["table_counts"]["accessors"],1)
 def test_obj_missing_material_library(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/"x.obj"; p.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\nmtllib missing.mtl\n")
   r=inspect_3d_file(p); self.assertEqual(r["status"],"needs_review"); self.assertEqual(r["faces"],1)
 def test_obj_rejects_out_of_range_positive_and_negative_indices(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/"bad.obj"; p.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nvt 0 0\nf 1/1 2/9 3/-8\n")
   r=inspect_3d_file(p); self.assertEqual(r["status"],"needs_review"); self.assertTrue(any("out_of_range" in x for x in r["issues"]))
 def test_mtl_texture_references_and_options(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); (root/"mesh.mtl").write_text("newmtl Mat\nmap_Kd -clamp on diffuse.png\nmap_Bump -bm 0.5 missing_normal.png\n")
   (root/"diffuse.png").write_bytes(b"x"); (root/"mesh.obj").write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nmtllib mesh.mtl\nusemtl Mat\nf 1 2 3\n")
   r=inspect_3d_file(root/"mesh.obj"); self.assertEqual(r["status"],"needs_review"); self.assertTrue(any("missing_normal.png" in x for x in r["issues"]))
 def test_dae_external_image_and_accessor_bounds(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/"bad.dae"
   xml='<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1"><library_images><image id="i"><init_from>absent.png</init_from></image></library_images><library_geometries><geometry id="g"><mesh><source id="s"><float_array id="a" count="3">0 0 0</float_array><technique_common><accessor source="#a" count="2" stride="3"/></technique_common></source></mesh></geometry></library_geometries></COLLADA>'
   p.write_text(xml); r=inspect_3d_file(p); self.assertEqual(r["status"],"needs_review"); self.assertTrue(any("accessor_exceeds_array" in x for x in r["issues"]))
 def test_fbx_header_is_not_claimed_as_full_parse(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/"x.fbx"; p.write_bytes(b"Kaydara FBX Binary  "+bytes([0,26,0])+struct.pack("<I",7400))
   r=inspect_3d_file(p); self.assertEqual(r["status"],"recognized_binary"); self.assertEqual(r["parser_support"],"header_only")
 def test_bounded_read_only_scan(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td); (root/"a.obj").write_text("v 0 0 0\nf 1 1 1\n"); (root/"b.obj").write_text("v 0 0 0\nf 1 1 1\n")
   r=scan_3d_assets(root,max_files=1); self.assertEqual(r["scanned_files"],1); self.assertTrue(r["scan_truncated"]); self.assertTrue(r["read_only"])
if __name__=="__main__":unittest.main()
