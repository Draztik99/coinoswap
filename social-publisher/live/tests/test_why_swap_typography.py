"""No-post checks for the bold full-name artwork that the queue can publish."""
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

from PIL import Image, ImageDraw

LIVE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIVE))
from build_why_swap_v2 import ASSETS, HEADLINE_BOX, ROOT, OUT, SIZE, assert_headline_spacing


class WhySwapTypographyTests(unittest.TestCase):
    def test_fused_letters_fail(self):
        image = Image.new("RGB", SIZE)
        draw = ImageDraw.Draw(image)
        x, y, _, _ = HEADLINE_BOX
        # Two glyphs bridged by orange ink in a single horizontal span.
        draw.rectangle((x, y, x + 35, y + 30), fill=(255, 139, 0))
        with self.assertRaisesRegex(ValueError, "Fused"):
            assert_headline_spacing(image, "YT")

    def test_unpublished_full_names_have_separate_glyphs_and_pinned_bytes(self):
        registry = json.loads((ROOT / "approved-artwork.json").read_text(encoding="utf-8"))
        for key, name, _, _ in ASSETS:
            if (ROOT.parent / "facebook-publications" / (key + ".json")).exists():
                continue  # Historical bytes and receipts are immutable.
            with self.subTest(key=key):
                raw = (OUT / (key + ".png")).read_bytes()
                entry = registry["artwork"][key]
                self.assertEqual(hashlib.sha256(raw).hexdigest(), entry["sha256"])
                self.assertEqual(entry["name"], name)
                with Image.open(io.BytesIO(raw)) as image:
                    self.assertEqual(image.size, SIZE)
                    assert_headline_spacing(image, name)


if __name__ == "__main__":
    unittest.main()
