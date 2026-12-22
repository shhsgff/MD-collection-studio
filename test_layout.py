"""Layout replays built only from upstream anchors and generated texture."""

import tempfile
import threading
import unittest
from unittest.mock import patch
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from auto_layout import locate, header_present, manual_layout, count_marker
from scanner import Scanner, gray, LayoutChanged
from motion import same_view_after_resize
from test_scanner import Replay, pattern

ROOT = Path(__file__).resolve().parent


def screen(w=1600, h=900, bars=(0, 0), seed=51):
    im = Image.new("RGB", (1600, 900), (24, 34, 44))
    for file, x, y in [
        ("header.PNG", 1120, 100),
        ("card_header.PNG", 15, 45),
        ("count_header.png", 274, 284),
    ]:
        with Image.open(ROOT / "templates" / file) as t:
            im.paste(t.convert("RGB"), (x, y))
    rng = np.random.default_rng(seed)
    tiles = Image.fromarray(rng.integers(0, 255, (140, 96), dtype=np.uint8)).resize((435, 619))
    im.paste(tiles, (1129, 231))
    return ImageOps.expand(im.resize((w, h)), bars, fill="black")


class PixelTests(unittest.TestCase):
    def test_original_gui_sizes_and_extra_modes(self):
        for w, h in [
            (1280, 720),
            (1366, 768),
            (1440, 810),
            (1600, 900),
            (1920, 1080),
            (2560, 1440),
            (3840, 2160),
            (1280, 800),
            (1280, 720),
        ]:
            with self.subTest(size=(w, h)):
                image = screen(w, h)
                cfg = locate(image, ROOT)
                self.assertTrue(header_present(image, cfg, ROOT))
                self.assertEqual(cfg["size"], [w, h])
                self.assertAlmostEqual(cfg["origin"][0], 1165.25 * w / 1600, delta=3)
                self.assertAlmostEqual(cfg["origin"][1], 292.9 * h / 900, delta=4)
                self.assertAlmostEqual(cfg["title"][0], 22 * w / 1600, delta=3)
                self.assertAlmostEqual(cfg["attribute"][0], 314 * w / 1600, delta=4)
                self.assertIsNotNone(count_marker(image.crop(cfg["detail"]), ROOT))

    def test_black_bars_and_legacy_layout(self):
        base = locate(screen(), ROOT)
        for x, y in [(240, 0), (0, 90)]:
            image = screen(1600, 900, (x, y))
            cfg = locate(image, ROOT)
            self.assertEqual(cfg["viewport"], [x, y, x + 1600, y + 900])
            for name in ("first", "last", "second", "grid", "header", "title", "attribute", "qty"):
                self.assertEqual(
                    cfg[name], [v + (x if i % 2 == 0 else y) for i, v in enumerate(base[name])]
                )
            self.assertEqual(manual_layout(base, image)["grid"], cfg["grid"])

    def test_new_pixels_preserve_offset_only_on_same_content(self):
        before = screen()
        cfg = locate(before, ROOT)
        resized = screen(1280, 720)
        with tempfile.TemporaryDirectory() as folder:
            s = Scanner(None, cfg, folder, lambda m: None, 0, threading.Event())
            s.offset = 1.5 * s.py
            s.reference = gray(before.crop(cfg["grid"]))
            old_slots = [p[0] for p in s.slots()]
            with (
                patch("scanner.time.sleep"),
                patch("scanner.game", return_value=None),
                patch("scanner.client", return_value=(12, 37, 1280, 720)),
                patch("scanner.screenshot", return_value=resized),
            ):
                s.reflow()
            self.assertEqual(s.pos, (12, 37))
            self.assertAlmostEqual(s.offset / s.py, 1.5)
            self.assertEqual(old_slots, [p[0] for p in s.slots()])
            self.assertFalse(
                same_view_after_resize(s.reference, gray(screen(1280, 720, seed=17).crop(s.g)))
            )
            with (
                patch("scanner.time.sleep"),
                patch("scanner.game", return_value=None),
                patch("scanner.client", return_value=(12, 37, 1280, 720)),
                patch("scanner.screenshot", return_value=screen(1280, 720, seed=18)),
            ):
                with self.assertRaises(InterruptedError):
                    s.reflow()

    def test_resize_does_not_skip_interrupted_slot(self):
        with tempfile.TemporaryDirectory() as folder:
            s = Replay(folder, [pattern()])

            def read(i):
                if i == 3:
                    raise LayoutChanged()
                return ("X", (1, 0, 0))

            s.reader = read
            with patch.object(s, "reflow") as reflow:
                self.assertEqual(s.run(), "REVIEW_REQUIRED")
                reflow.assert_called_once()
            self.assertEqual(s.result["scanned_slots"], 8)
            self.assertEqual(s.clicks[2], s.clicks[3])

    def test_continuous_resize_stops(self):
        with tempfile.TemporaryDirectory() as folder:
            s = Replay(folder, [pattern()])
            with patch.object(s, "reflow"), patch.object(s, "select", side_effect=LayoutChanged):
                self.assertEqual(s.run(), "PARTIAL")
                self.assertIn("持续变化", s.result["reason"])

    def test_anchor_lost_refuse_click(self):
        im = screen()
        cfg = locate(im, ROOT)
        self.assertFalse(header_present(Image.new("RGB", im.size), cfg, ROOT))
