"""Exercise the release entry points without touching the desktop mouse."""

import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from auto_layout import locate, save_regions
from capture_store import CaptureStore
from results import export, read_table, normalize
import ocr_engine


def run(root, exe, application=None, data=None, font="arial.ttf"):
    ocr_engine.configure(exe, data)
    image = Image.new("RGB", (1600, 900), (24, 34, 44))
    for file, x, y in [
        ("header.PNG", 1120, 100),
        ("card_header.PNG", 15, 45),
        ("count_header.png", 274, 284),
    ]:
        with Image.open(root / "templates" / file) as anchor:
            image.paste(anchor.convert("RGB"), (x, y))
    cfg = locate(image, root)
    draw = ImageDraw.Draw(image)
    tx, ty, _, _ = cfg["title"]
    draw.text((tx + 4, ty + 5), "Dark Magician", font=ImageFont.truetype(font, 23), fill="white")
    draw.text((273, 301), "3/0/0", font=ImageFont.truetype(font, 21), fill="white")
    name = ocr_engine.name(image.crop(cfg["title"]))
    counts, source = ocr_engine.ownership(image, cfg, root)
    if name != "Dark Magician" or counts != (3, 0, 0) or source != "triple":
        raise RuntimeError(f"Packaged OCR read {name!r} {counts!r} {source}")
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp) / "模拟扫描"
        store = CaptureStore(directory)
        save_regions(image, cfg, directory)
        store.add(
            (0, 0),
            name,
            counts,
            image.crop(cfg["first"]),
            image.crop(cfg["full_panel"]),
            image.crop(cfg["attribute"]),
            "",
            "OK",
        )
        store.summary()
        if read_table(directory / "collection.csv")[0]["card_name"] != name:
            raise RuntimeError("Missing CSV result")
        export(directory / "copy.xlsx", [normalize(r) for r in store.aggregate()])
        if application:
            ui = application()
            # Missing OCR must not touch the game, start a countdown or hide the result window.
            original = ui.exe.get()
            ui.exe.set(str(directory / "missing" / "tesseract.exe"))
            ui.start(True)
            if ui.busy or ui.last_dir or not ui.download_button.winfo_manager():
                raise RuntimeError("Missing-engine preflight did not block the scan")
            ui.exe.set(original)
            if not ui.refresh_ocr() or ui.download_button.winfo_manager():
                raise RuntimeError("Bundled engine was not restored")
            ui.last_dir = directory
            import tkinter as tk

            ui.overlay = tk.Toplevel(ui)
            ui.overlay_label = tk.Label(ui.overlay, text="TEST")
            ui.place_status((0, 0), cfg)
            ui.withdraw()
            ui.finish({"status": "PREVIEW", "scanned_slots": 1, "unique_names": 1, "review_slots": 0})
            ui.update()
            if (
                ui.state() == "withdrawn"
                or ui.tables[0].set("0", "name") != name
                or ui.tables[1].set("0", "total") != "3"
            ):
                raise RuntimeError("Result window did not restore after preview")
            ui.destroy()
