"""Test the packaged windowed EXE, templates, OCR and results in a Unicode path."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import sys


def main():
    dist = Path(__file__).resolve().parent / "dist" / "MDCollectionStudio"
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d) / "游戏王 便携版"
        if len(sys.argv) > 1:
            shutil.unpack_archive(sys.argv[1], folder)
        else:
            shutil.copytree(dist, folder)
        assert (folder / "dependencies/tesseract/tessdata/eng.traineddata").is_file()
        exe = folder / "MDCollectionStudio.exe"
        env = os.environ.copy()
        env["TESSDATA_PREFIX"] = "intentionally-missing"
        proc = subprocess.run([str(exe), "--self-test"], env=env, cwd=d, timeout=90)
        if (folder / "self-test-error.txt").exists():
            raise RuntimeError((folder / "self-test-error.txt").read_text(encoding="utf-8"))
        proc.check_returncode()
        assert (folder / "verified.txt").read_text(encoding="utf-8") == "OK"
    print("Portable EXE / Unicode path / OCR / UI result / Excel smoke test passed.")


if __name__ == "__main__":
    main()
