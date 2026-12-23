"""Reproduce the source-folder startup and check the two packaged layouts."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from runtime_paths import ENGINE, MODEL, find_tess, resource_dir, missing_component


class LaunchTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "中文 下载目录"
        self.root.mkdir()

    def make_engine(self, root):
        engine = root / ENGINE
        engine.parent.mkdir(parents=True, exist_ok=True)
        engine.touch()
        (engine.parent / MODEL).parent.mkdir(exist_ok=True)
        (engine.parent / MODEL).touch()
        return engine

    @patch.dict(os.environ, {}, clear=True)
    @patch("runtime_paths.shutil.which", return_value=None)
    def test_source_without_tesseract(self, _which):
        (self.root / "ocr_engine.py").touch()
        path = find_tess(self.root, frozen=False)
        self.assertFalse(path)
        self.assertIn("源码版", missing_component(path, frozen=False))

    def test_single_exe_uses_embedded_only(self):
        internal = self.root / "_MEI000"
        expected = self.make_engine(internal / "embedded")
        self.make_engine(self.root)
        resources = resource_dir(self.root, internal)
        path = find_tess(resources, frozen=True)
        self.assertEqual(path, str(expected))
        self.assertEqual(missing_component(path, frozen=True), "")
        self.assertNotEqual(resources, self.root)

    def test_zip_uses_sibling_components(self):
        internal = self.root / "_internal"
        internal.mkdir()
        expected = self.make_engine(self.root)
        path = find_tess(resource_dir(self.root, internal), frozen=True)
        self.assertEqual(path, str(expected))
        self.assertFalse(missing_component(path))

    def test_missing_engine_and_missing_model_are_distinct(self):
        engine = self.make_engine(self.root)
        (engine.parent / MODEL).unlink()
        self.assertIn("eng.traineddata", missing_component(engine))
        engine.unlink()
        with patch("runtime_paths.shutil.which", side_effect=AssertionError):
            path = find_tess(self.root, frozen=True)
        self.assertIn("缺少 tesseract.exe", missing_component(path, frozen=True))

    def test_source_prefers_complete_engine(self):
        incomplete = self.make_engine(self.root)
        (incomplete.parent / MODEL).unlink()
        full = self.make_engine(self.root / "local")
        with patch.dict(os.environ, {"TESSERACT_CMD": str(full)}):
            self.assertEqual(find_tess(self.root, frozen=False), str(full))

    def test_isolated_windows_environment(self):
        from smoke_ocr import isolated_environment

        for name in ("SYSTEMROOT", "WINDIR"):
            with patch.dict(os.environ, {name: "Windows", "PATH": "external-engine"}, clear=True):
                env = isolated_environment(self.root)
                self.assertEqual(
                    env["PATH"].split(os.pathsep), [str(Path("Windows") / "System32"), "Windows"]
                )
                self.assertFalse(Path(env["TESSERACT_CMD"]).is_file())
                self.assertEqual(os.environ["PATH"], "external-engine")
