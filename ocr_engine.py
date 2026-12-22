"""Offline OCR. Pass pixels over stdin and resolve tessdata from the executable's
working directory, including in an extracted Windows folder with a Chinese name.
"""

import csv
import ctypes
import io
import os
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageOps

from auto_layout import count_marker
from inventory import counts, key, valid_name

EXE = None
DATA = None


def _run(image, psm, options=()):
    env = os.environ.copy()
    env["TESSDATA_PREFIX"] = DATA
    cmd = [str(EXE), "stdin", "stdout", "--tessdata-dir", DATA, "-l", "eng", "--psm", str(psm), *options]
    buff = io.BytesIO()
    image.save(buff, format="PNG")
    try:
        result = subprocess.run(
            cmd,
            cwd=EXE.parent,
            input=buff.getvalue(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("OCR 单次识别超时，已停止等待。") from exc
    if result.returncode:
        raise RuntimeError(
            result.stderr.decode("utf-8", "replace").strip()[:500] or f"OCR 退出码 {result.returncode}"
        )
    return result.stdout.decode("utf-8", "replace").strip()


def configure(exe, data=None):
    global EXE, DATA
    exe = Path(exe).resolve()
    if not exe.is_file():
        raise RuntimeError("未找到 OCR 引擎，请完整解压 Windows 便携包后运行。")
    folder = Path(data).resolve() if data else exe.parent / "tessdata"
    if not (folder / "eng.traineddata").is_file():
        raise RuntimeError("缺少英文模型，请完整解压便携包。" + str(folder / "eng.traineddata"))
    if os.name == "nt" and getattr(sys, "frozen", False):
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    EXE = exe
    DATA = "tessdata" if folder == exe.parent / "tessdata" else str(folder)
    # This really opens the English model instead of trusting a cached list.
    _run(Image.new("L", (160, 48), 255), 7)


def _prepare(im):
    g = ImageOps.autocontrast(im.convert("L"))
    if g.resize((1, 1)).getpixel((0, 0)) < 128:
        g = ImageOps.invert(g)
    return g.resize((g.width * 3, g.height * 3), Image.Resampling.BICUBIC)


def _tsv(im, psm):
    # Avoid the optional tessdata/configs/tsv file.
    output = _run(im, psm, ("-c", "tessedit_create_tsv=1"))
    found = []
    for row in csv.DictReader(io.StringIO(output), delimiter="\t", quoting=csv.QUOTE_NONE):
        try:
            t = row["text"].strip()
            confidence = float(row["conf"])
            if t and confidence >= 0:
                found.append((t, confidence))
        except (KeyError, ValueError, AttributeError, TypeError):
            continue
    return " ".join(t for t, c in found), sum(c for t, c in found) / max(1, len(found))


def name(im):
    prepared = _prepare(im)
    for v, mode in [(prepared, 7), (prepared.point(lambda x: 255 if x > 125 else 0), 6)]:
        text, confidence = _tsv(v, mode)
        if valid_name(text) and confidence >= 40:
            return text
    return None


def parse_quantity(text):
    # Full triples only. Never mistake ATK/DEF, rating or level for ownership.
    value = counts(text)
    return value if value and sum(value) > 0 else None


def quantity(im):
    g = _prepare(im)
    for v in (g, g.point(lambda x: 255 if x > 120 else 0)):
        text = _run(v, 7, ("-c", "tessedit_char_whitelist=0123456789/| "))
        q = parse_quantity(text)
        if q:
            return q
    return None


def number(im, allow_x=False):
    response = _run(
        _prepare(im), 8, ("-c", "tessedit_char_whitelist=0123456789" + ("x" if allow_x else ""))
    )
    match = re.fullmatch(r"x?(\d{1,4})" if allow_x else r"(\d{1,4})", response)
    return int(match[1]) if match else None


def ownership(im, cfg, root):
    # Prefer the actual 3/0/0 line. The original exporter's count_header pointer
    # is also useful for finding this line when vertical scaling differs.
    if "detail" not in cfg:
        return quantity(im.crop(cfg["qty"])), "triple"
    x, y, x1, y1 = cfg["detail"]
    detail = im.crop(cfg["detail"])
    marker = count_marker(detail, root)
    if marker:
        _, mx, my, side = marker
        line = im.crop((x + int(detail.width * 0.715), y + my, x1, y + my + round(side * 1.56)))
        q = quantity(line)
        if q:
            return q, "triple"
    q = quantity(im.crop(cfg["qty"]))
    if q or not marker:
        return q, "triple"
    # Legacy single-finish counts are explicitly labelled and require review.
    finish = min(range(3), key=lambda i: abs(mx / detail.width - (0.735, 0.811, 0.884)[i]))
    if abs(mx / detail.width - (0.735, 0.811, 0.884)[finish]) < 0.04:
        n = number(
            im.crop((x + mx, y + my, min(x1, x + mx + round(1.45 * side)), y + my + round(1.6 * side))),
            True,
        )
        if n:
            return tuple(n if i == finish else 0 for i in range(3)), "pointer"
    return None, "unknown"


def join_title(parts):
    """Only join scrolling title frames with an unambiguous exact word overlap.
    The caller flags reconstructed names for review, never fuzzy-matches a catalog.
    """
    parts = [p.strip() for p in parts if p and p.strip()]
    if len(parts) < 2:
        return None
    current = parts[0]
    for part in parts[1:]:
        if key(current) == key(part):
            continue
        words, other = current.split(), part.split()
        overlaps = [
            n
            for n in range(1, min(len(words), len(other)) + 1)
            if len(" ".join(other[:n])) >= 5 and words[-n:] == other[:n]
        ]
        if len(overlaps) != 1:
            return None
        current = " ".join(words + other[overlaps[0] :])
    return current if len(current) > max(map(len, parts)) else None
