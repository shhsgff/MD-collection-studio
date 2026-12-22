import csv
import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image
from capture_store import CaptureStore
from auto_layout import locate


class Tests(unittest.TestCase):
    def test_name_creates_library(self):
        im = Image.new("RGB", (32, 32))
        with tempfile.TemporaryDirectory() as d:
            s = CaptureStore(d)
            s.add((0, 0), "Blue-Eyes White Dragon", (3, 0, 0), im, im, im, "raw", "OK")
            s.add((0, 1), "blue-eyes white dragon", (3, 0, 0), im, im, im, "raw", "OK")
            s.add((0, 2), "New Card", (0, 1, 0), im, im, im, "raw", "OK")
            s.add((0, 3), None, None, im, im, im, "raw", "REVIEW")
            s.add((0, 0), "duplicate", (1, 0, 0), im, im, im, "raw", "OK")
            self.assertEqual(s.summary(), 2)
            db = json.loads((Path(d) / "library.json").read_text(encoding="utf-8"))
            self.assertEqual(len(db["Blue-Eyes White Dragon"]["observations"]), 2)
            self.assertIn("New Card", db)
            with (Path(d) / "scans.csv").open(encoding="utf-8-sig") as f:
                self.assertEqual(len(list(csv.DictReader(f))), 4)
            with (Path(d) / "collection.csv").open(encoding="utf-8-sig") as f:
                summary = next(csv.DictReader(f))
            self.assertEqual(summary["review"], "YES")
            self.assertEqual(summary["total"], "3")

    def test_original_templates(self):
        root = Path(__file__).resolve().parent
        im = Image.new("RGB", (1600, 900), (32, 32, 32))
        im.paste(Image.open(root / "templates/header.PNG").convert("RGB"), (1120, 100))
        im.paste(Image.open(root / "templates/card_header.PNG").convert("RGB"), (15, 10))
        cfg = locate(im, root)
        self.assertEqual(cfg["cols"], 6)
        self.assertGreater(cfg["grid"][0], 1100)
        self.assertLess(cfg["detail"][0], 30)
        self.assertGreater(cfg["grid_score"], 0.9)

    def test_reject_blank(self):
        with self.assertRaises(RuntimeError):
            locate(Image.new("RGB", (1600, 900)), Path(__file__).resolve().parent)


if __name__ == "__main__":
    unittest.main()
