"""Test the actual artifacts after moving them to an isolated, Unicode folder."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import sys


def isolated_environment(folder):
    # Windows normalizes os.environ keys to uppercase. Its plain dict copy
    # no longer supports the case-insensitive lookup on os.environ itself.
    env = os.environ.copy()
    system = env.get("SYSTEMROOT") or env.get("WINDIR")
    if not system:
        raise RuntimeError("Windows system directory not found")
    env["TESSDATA_PREFIX"] = "intentionally-missing"
    env["TESSERACT_CMD"] = str(folder / "missing" / "tesseract.exe")
    env["PATH"] = os.pathsep.join([str(Path(system) / "System32"), system])
    return env


def verify(artifact):
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d) / "游戏王 便携版"
        single = artifact.suffix.lower() == ".exe"
        if single:
            folder.mkdir()
            exe = folder / artifact.name
            shutil.copyfile(artifact, exe)
            assert list(folder.iterdir()) == [exe]
        else:
            if artifact.is_dir():
                shutil.copytree(artifact, folder)
            else:
                shutil.unpack_archive(artifact, folder)
            assert (folder / "dependencies/tesseract/tessdata/eng.traineddata").is_file()
            exe = folder / "MDCollectionStudio.exe"
        env = isolated_environment(folder)
        proc = subprocess.run([str(exe), "--self-test"], env=env, cwd=d, timeout=150)
        if (folder / "self-test-error.txt").exists():
            raise RuntimeError((folder / "self-test-error.txt").read_text(encoding="utf-8"))
        proc.check_returncode()
        assert (folder / "verified.txt").read_text(encoding="utf-8") == "OK"
        assert not (folder / "exports").exists(), "OCR preflight must not create empty scan folders"
        if single:
            assert not (folder / "dependencies").exists()
            assert not (folder / "templates").exists()
    print(f"{artifact.name}: isolated Windows GUI, OCR, dependency preflight and result export passed.")


if __name__ == "__main__":
    for arg in sys.argv[1:] or ["dist/MDCollectionStudio"]:
        verify(Path(arg).resolve())
