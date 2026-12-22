"""Deterministic replay. No OS mouse, network, game account or private pictures."""

import csv
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import numpy as np
from PIL import Image
import scanner
import ocr_engine as ocr
from motion import PageGuard, shift_pixels, stable


def pattern(seed=41, height=200):
    return np.random.default_rng(seed).integers(12, 230, (height, 160), dtype=np.uint8)


class Replay(scanner.Scanner):
    """Drive the production navigation, slot picking, recording and finish code."""

    def __init__(self, path, frames, result=None):
        self.frames, self.index, self.clicks = frames, 0, []
        self.messages = []
        self.reader = result or (lambda i: ("Sample Card", (3, 0, 0)))
        cfg = dict(
            first=[4, 2, 76, 48],
            last=[84, 2, 156, 48],
            second=[4, 52, 76, 98],
            grid=[0, 0, 160, 200],
            title=[0, 0, 60, 20],
            qty=[0, 20, 60, 35],
            attribute=[60, 0, 70, 15],
            full_panel=[0, 0, 80, 150],
            cols=2,
        )
        super().__init__(
            None, cfg, path, self.messages.append, 0, threading.Event(), self.messages.append
        )

    def guard(self):
        if self.stop.is_set():
            raise InterruptedError("用户停止")
        return (0, 0)

    def snap(self):
        self.guard()
        return Image.fromarray(self.frames[self.index])

    def move(self, *args):
        self.guard()

    def wheel(self, amount):
        assert amount == -1
        self.index = min(self.index + 1, len(self.frames) - 1)

    def select(self, x, y, confirm=False):
        self.clicks.append((x, y, confirm))
        n, q = self.reader(len(self.clicks))
        return n, q, self.snap(), "OK" if n and q else "REVIEW", "triple", None, ()

    def run(self, trial=False):
        with patch.object(scanner, "mouse", Mock(scroll=self.wheel)), patch("scanner.time.sleep"):
            return super().run(trial)


class ScanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)

    def output(self, name):
        return json.loads((self.out / name).read_text(encoding="utf-8"))

    def test_lighting_change_repeated_rows(self):
        a = np.tile(pattern(height=50), (4, 1))
        self.assertTrue(stable(a, a + 6))
        self.assertEqual(shift_pixels(a, a + 6, 50), 0)
        s = Replay(self.out, [a, a + 6, a])
        self.assertEqual(s.run(), "REVIEW_REQUIRED")
        self.assertEqual(len(s.clicks), 8 + 3)
        self.assertEqual(s.clicks[-3:], [(120.0, 175.0, True)] * 3)
        self.assertEqual(len(self.output("library.json")["Sample Card"]["observations"]), 8)
        self.assertTrue(any("已扫 1 个卡位" in x for x in s.messages))

    def test_partial_rows_no_stall_on_ten_identical_names(self):
        all_rows = pattern(height=350)
        steps = [0, 30, 60, 90, 120, 150]
        s = Replay(self.out, [all_rows[y : y + 200] for y in steps])
        self.assertEqual(s.run(), "REVIEW_REQUIRED", s.result)
        self.assertEqual(s.offset, 150)
        self.assertEqual(len(s.store.slots), 14)
        self.assertEqual(len(s.clicks), 17)
        self.assertEqual(self.output("report.json")["unique_names"], 1)

    def test_nonadjacent_page_cycle(self):
        # Model a two-row repeating sequence via known valid displacements.
        s = Replay(self.out, [pattern(1), pattern(2), pattern(1)])
        with patch("scanner.shift_pixels", return_value=50):
            self.assertEqual(s.run(), "PARTIAL")
        self.assertIn("已经扫描", s.result["reason"])
        self.assertEqual(len(s.clicks), 10)

    def test_unconfirmed_last_slot_does_not_use_previous_card(self):
        s = Replay(
            self.out, [pattern()], lambda i: (None, None) if i == 8 else ("A" + str(i), (1, 0, 0))
        )
        self.assertEqual(s.run(), "PARTIAL")
        self.assertEqual(len(s.clicks), 8)
        self.assertEqual(s.result["scanned_slots"], 8)
        self.assertTrue((self.out / "cards/00004-02-detail.png").is_file())

    def test_empty_last_slot_uses_last_real_tile(self):
        a = pattern()
        a[150:, 80:] = 0
        s = Replay(self.out, [a], lambda i: ("Card " + str(min(i, 7)), (1, 0, 0)))
        self.assertEqual(s.run(), "COMPLETE")
        self.assertEqual(s.clicks[-3:], [(40.0, 175.0, True)] * 3)
        self.assertEqual(s.result["scanned_slots"], 7)

    def test_bottom_disagreement_preserves_file(self):
        s = Replay(self.out, [pattern()], lambda i: ("A" if i != 10 else "B", (1, 0, 0)))
        self.assertEqual(s.run(), "PARTIAL")
        self.assertEqual(len(s.clicks), 11)
        self.assertEqual(len((self.out / "scans.jsonl").read_text().splitlines()), 8)

    def test_ten_failures_have_ten_saved_rows(self):
        raw = pattern(height=300)
        s = Replay(self.out, [raw[:200], raw[50:250], raw[100:]], lambda i: (None, None))
        self.assertEqual(s.run(), "PARTIAL")
        self.assertIn("10 个", s.result["reason"])
        self.assertEqual(len(s.clicks), 10)
        with (self.out / "scans.csv").open(encoding="utf-8-sig") as f:
            self.assertEqual(len(list(csv.DictReader(f))), 10)
        self.assertEqual(self.output("library.json"), {})

    def test_name_creates_entry_without_quantity(self):
        s = Replay(self.out, [pattern()], lambda i: ("New Name", None))
        self.assertEqual(s.run(trial=True), "PREVIEW")
        self.assertIn("New Name", self.output("library.json"))
        self.assertEqual(next(s.store.aggregate())["total"], "")
        self.assertEqual(len(s.clicks), 1)

    def test_cancel_reveals_earlier_results(self):
        s = Replay(self.out, [pattern()])

        def read(i):
            if i == 3:
                s.stop.set()
            return "Card", (1, 0, 0)

        s.reader = read
        self.assertEqual(s.run(), "PARTIAL")
        self.assertEqual(self.output("report.json")["scanned_slots"], 2)
        self.assertEqual(len(self.output("library.json")["Card"]["observations"]), 2)

    def test_no_progress_and_uncertain_motion(self):
        guard = PageGuard()
        for _ in range(4):
            guard.progress(0)
        with self.assertRaises(RuntimeError):
            guard.progress(0)
        s = Replay(self.out, [pattern(1), pattern(2)])
        self.assertEqual(s.run(), "PARTIAL")
        self.assertEqual(len(s.clicks), 8)

    def test_scroll_name_join_is_bounded(self):
        self.assertEqual(ocr.join_title(["A Long Magical", "Magical Title"]), "A Long Magical Title")
        self.assertIsNone(ocr.join_title(["A Long Magical", "Different Card"]))
        self.assertIsNone(ocr.join_title(["Same Name", "Same Name"]))
        self.assertIsNone(ocr.parse_quantity("3000/2500"))
        self.assertEqual(ocr.parse_quantity("3 / 0 / 0"), (3, 0, 0))

    def test_empty_grid_no_click(self):
        s = Replay(self.out, [np.zeros((200, 160), np.uint8)])
        self.assertEqual(s.run(), "PARTIAL")
        self.assertEqual(s.clicks, [])
        self.assertTrue(self.output("report.json")["reason"])


if __name__ == "__main__":
    unittest.main()
