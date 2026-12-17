"""Smoke test the actual bundled OCR binary and language model."""
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image, ImageDraw, ImageFont

root = Path(__file__).resolve().parent
ocr = root / "dist" / "MDCollectionStudio" / "dependencies" / "tesseract"
exe = ocr / "tesseract.exe"
assert (ocr / "tessdata" / "eng.traineddata").is_file()
assert (root / "dist" / "MDCollectionStudio" / "MDCollectionStudio.exe").is_file()
env = os.environ.copy()
env["TESSDATA_PREFIX"] = str(ocr / "tessdata")
with TemporaryDirectory() as d:
    p = Path(d) / "test.png"
    im = Image.new("RGB", (640, 120), "white")
    ImageDraw.Draw(im).text((20, 25), "Dark Magician",
        font=ImageFont.truetype("arial.ttf", 48), fill="black")
    im.save(p)
    proc = subprocess.run([str(exe), str(p), "stdout", "-l", "eng", "--psm", "7"],
                          env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=30, check=True)
    assert proc.stdout.strip() == "Dark Magician", repr(proc.stdout)
print("Bundled OCR smoke test passed.")
