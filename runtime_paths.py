"""Keep persistent exports next to the app and read embedded assets in place."""

import os
from pathlib import Path
import shutil
import sys

VERSION = "1.1.1"
SINGLE_EXE = f"MDCollectionStudio-{VERSION}-Windows-x64.exe"
DOWNLOAD = f"https://github.com/shhsgff/MD-collection-studio/releases/download/v{VERSION}/{SINGLE_EXE}"
FROZEN = getattr(sys, "frozen", False)
APP_DIR = Path(sys.executable if FROZEN else __file__).resolve().parent
ENGINE = Path("dependencies") / "tesseract" / "tesseract.exe"
MODEL = Path("tessdata") / "eng.traineddata"


def resource_dir(app_dir, extraction_dir):
    # The single-file build includes an embedded directory. Portable ZIPs use
    # the external directories, even though PyInstaller also defines _MEIPASS.
    if extraction_dir:
        embedded = Path(extraction_dir) / "embedded"
        if embedded.is_dir():
            return embedded
    return app_dir


RESOURCES = resource_dir(APP_DIR, getattr(sys, "_MEIPASS", None))
EDITION = "单文件版" if RESOURCES != APP_DIR else ("便携版" if FROZEN else "Python 源码版")


def find_tess(root=RESOURCES, frozen=FROZEN):
    bundled = root / ENGINE
    if frozen:
        # Never silently run another program from PATH in a packaged release.
        return str(bundled)
    candidates = [bundled, root / "dist" / "MDCollectionStudio" / ENGINE]
    if os.getenv("TESSERACT_CMD"):
        candidates.append(Path(os.environ["TESSERACT_CMD"].strip('"')))
    for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if os.getenv(var):
            folder = Path(os.environ[var])
            if var == "LOCALAPPDATA":
                folder = folder / "Programs"
            candidates.append(folder / "Tesseract-OCR" / "tesseract.exe")
    resolved = shutil.which("tesseract")
    if resolved:
        candidates.append(Path(resolved))
    engines = [p for p in candidates if p.is_file()]
    ready = next((p for p in engines if (p.parent / MODEL).is_file()), None)
    return str(ready or (engines[0] if engines else ""))


def missing_component(exe, frozen=FROZEN):
    if not exe or not Path(exe).is_file():
        if not frozen:
            return "当前运行的是 Python 源码版，找不到 tesseract.exe。请下载下方单文件版，或在设置中指定已安装的引擎。"
        return "缺少 tesseract.exe。请重新下载单文件版，或完整解压便携包。"
    if not (Path(exe).parent / MODEL).is_file():
        return "找到了 tesseract.exe，但缺少英文模型 eng.traineddata。请下载单文件版或选择含英文模型的引擎。"
    return ""
