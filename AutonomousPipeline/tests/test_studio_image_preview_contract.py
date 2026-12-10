"""Safety tests for shared image-preview validation and near-duplicate grouping."""
from __future__ import annotations
import sys, tempfile, unittest, random
from pathlib import Path
from unittest import mock
from PIL import Image, ImageDraw
PIPE = Path(r"G:\Games-dev\Assets\_Pipeline")
if str(PIPE) not in sys.path: sys.path.insert(0, str(PIPE))
import studio_image_agent as agent

class TestStudioImagePreviewContract(unittest.TestCase):
    def _image(self, path: Path, size=(256, 192), variant=0):
        rng = random.Random(17)
        raw = bytes(rng.randrange(256) for _ in range(size[0] * size[1] * 3))
        im = Image.frombytes("RGB", size, raw)
        d = ImageDraw.Draw(im); d.rectangle((30+variant, 30, min(180,size[0]-1), min(160,size[1]-1)), fill=(220, 80, 35)); d.line((0, 0, size[0]-1, size[1]-1), fill=(30, 210, 100), width=5)
        im.save(path, format="PNG")
        return path

    def test_valid_image_passes_shared_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); p=self._image(root/"hero.png")
            with mock.patch.object(agent, "fast_precheck", return_value=("OK", "PRECHECK_PASS")):
                result=agent._validate_preview_candidate(p, "3D_ASSET", "hero.png", root)
            self.assertEqual(result, ("OK", "PRECHECK_PASS", 256, 192))

    def test_tiny_and_promo_images_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); tiny=root/"tiny.png"; Image.new("RGB",(1,1)).save(tiny)
            promo=self._image(root/"coupon_banner.png")
            self.assertEqual(agent._validate_preview_candidate(tiny,"2D_ASSET","tiny.png",root)[1], "BLANK_OR_TINY")
            self.assertEqual(agent._validate_preview_candidate(promo,"2D_ASSET","coupon_banner.png",root)[1], "PROMO_OR_BANNER")

    def test_oversized_image_and_outside_root_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as other:
            root=Path(tmp); huge=Image.new("RGB",(7000,7000),(80,90,100)); p=root/"huge.png"; huge.save(p); huge.close()
            outside=self._image(Path(other)/"outside.png")
            self.assertEqual(agent._validate_preview_candidate(p,"2D_ASSET","huge.png",root)[1], "OVERSIZED_IMAGE")
            self.assertEqual(agent._validate_preview_candidate(outside,"2D_ASSET","outside.png",root)[1], "CORRUPT_OR_UNSAFE_IMAGE")

    def test_near_duplicates_are_reported_not_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); a=self._image(root/"a.png",variant=0); b=self._image(root/"b.png",variant=1)
            items=[{"name":x.name,"rel":x.name,"role":"presentation_candidate"} for x in (a,b)]
            groups=agent._find_near_duplicate_image_groups(items,root,max_distance=8)
            self.assertTrue(groups)
            self.assertTrue(all(x["near_duplicate_group"] for x in items))
            self.assertTrue(all(Path(root/x["rel"]).is_file() for x in items))
            self.assertEqual(groups[0]["action"], "review_only_no_files_changed")

if __name__ == "__main__": unittest.main()

