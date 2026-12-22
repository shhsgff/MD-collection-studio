"""Adapted from fenn7/Master-Duel-Collection-Exporter, main-new-better.py.
Retain original header matching and 1600x900 relative geometry.
"""

from pathlib import Path
from functools import lru_cache
import cv2
import numpy as np


@lru_cache(maxsize=8)
def template_gray(root, filename):
    path = Path(root) / "templates" / filename
    if not path.is_file():
        raise RuntimeError("便携包缺少界面模板，请完整解压。" + str(path))
    template = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if template is None:
        raise RuntimeError("无法读取界面模板 " + str(path))
    return template


def match(im, root, filename, region, threshold=0.56):
    gray = np.asarray(im.convert("L"))
    h, w = gray.shape
    x, y, x1, y1 = region
    search = gray[y:y1, x:x1]
    template = template_gray(root, filename)
    best = None
    for factor in (1, 0.95, 1.05, 0.90, 1.10):
        tw = max(1, round(template.shape[1] * w / 1600 * factor))
        th = max(1, round(template.shape[0] * h / 900 * factor))
        if tw > search.shape[1] or th > search.shape[0]:
            continue
        t = cv2.resize(template, (tw, th), interpolation=cv2.INTER_LINEAR)
        _, score, _, loc = cv2.minMaxLoc(cv2.matchTemplate(search, t, cv2.TM_CCOEFF_NORMED))
        candidate = (float(score), x + loc[0], y + loc[1], tw, th)
        if best is None or candidate[0] > best[0]:
            best = candidate
    if best is None or best[0] < threshold:
        raise RuntimeError(
            f"自动定位失败：{filename}，匹配度 {best[0] if best else 0:.2f}。请确认英文卡组编辑界面完整可见。"
        )
    return best


def detect_full_collection_area(im, root):
    # Original detect_full_collection_area formulas.
    w, h = im.size
    score, header_x, header_y, header_w, header_h = match(im, root, "header.PNG", (w // 2, 0, w, h // 2))
    collection_area_x = header_x + int(header_w * 0.02)
    collection_area_w = int(header_w * 0.935)
    collection_area_y = header_y + header_h + int(10 * h / 900)
    collection_area_h = h - collection_area_y - int(50 * h / 900)
    px = collection_area_w / 6
    py = collection_area_h / 5
    cw = px * 0.92
    ch = min(px * 1.4, py * 0.96)
    gx, gy = collection_area_x, collection_area_y
    gw, gh = collection_area_w, collection_area_h
    if not (0 < gx < gx + gw <= w and 0 < gy < gy + gh <= h and 0.8 < py / px < 2.4):
        raise RuntimeError("列表几何异常，已停止，未点击游戏。")
    fx = gx + px / 2
    fy = gy + py / 2

    def box(cx, cy):
        return [round(cx - cw / 2), round(cy - ch / 2), round(cx + cw / 2), round(cy + ch / 2)]

    return dict(
        size=[w, h],
        grid=[gx, gy, gx + gw, gy + gh],
        first=box(fx, fy),
        last=box(fx + 5 * px, fy),
        second=box(fx, fy + py),
        cols=6,
        grid_score=score,
        header=[header_x, header_y, header_x + header_w, header_y + header_h],
        origin=[fx, fy],
        pitch=[px, py],
        tile_size=[cw, ch],
    )


def detect_and_capture_description_zone(im, root):
    # Original card header anchor and relative detail dimensions.
    w, h = im.size
    score, x, y, tw, th = match(
        im, root, "card_header.PNG", (0, 0, int(w * 0.263), int(h * 0.2)), threshold=0.47
    )
    dy = y + th + int(5 * h / 900)
    dw = min(round(tw * 352 / 345), w - x)
    dh = min(round(th * 239 / 41), h - dy)
    if dw < 80 or dh < 80:
        raise RuntimeError("详情区域尺寸异常")
    return (x, dy, x + dw, dy + dh), score


def _layout(im, root):
    cfg = detect_full_collection_area(im, root)
    desc, score = detect_and_capture_description_zone(im, root)
    x, y, x1, y1 = desc
    dw = x1 - x
    dh = y1 - y
    cfg.update(
        detail=list(desc),
        detail_score=score,
        title=[x + int(dw * 0.02), y + int(dh * 0.026), x + int(dw * 0.84), y + int(dh * 0.206)],
        attribute=[x + int(dw * 0.85), y, x1, y + int(dh * 0.25)],
        qty=[x + int(dw * 0.70), y + int(dh * 0.81), x1, min(im.height, y + int(dh * 0.97))],
        dust=[x + int(dw * 0.90), y + int(dh * 0.96), x1, min(im.height, y + int(dh * 1.10))],
        full_panel=[x, y, x1, min(im.height, y + int(im.height * 0.72))],
    )
    # Reject false matches in the points bar or another panel, before any click.
    if (
        x > im.width * 0.075
        or y > im.height * 0.2
        or cfg["grid"][0] < im.width * 0.57
        or cfg["grid"][1] > im.height * 0.40
    ):
        raise RuntimeError("检测到的卡牌区域不在编辑界面预期位置，已取消点击。")
    if x1 >= cfg["grid"][0]:
        raise RuntimeError("详情与列表重叠，已停止，未点击游戏。")
    return cfg


def viewport(im):
    """Only trim aspect-ratio padding when both opposing margins are black."""
    w, h = im.size
    usable_w, usable_h = min(w, round(h * 16 / 9)), min(h, round(w * 9 / 16))
    x, y = (w - usable_w) // 2, (h - usable_h) // 2
    a = np.asarray(im.convert("L"))
    if x >= 3:
        bars = (a[:, : x - 1], a[:, x + usable_w + 1 :])
    elif y >= 3:
        bars = (a[: y - 1, :], a[y + usable_h + 1 :, :])
    else:
        return (0, 0, w, h)
    if all(b.size and np.mean(b < 15) > 0.985 for b in bars):
        return (x, y, x + usable_w, y + usable_h)
    return (0, 0, w, h)


def locate(im, root):
    # All returned positions are physical pixels relative to the game client.
    bounds = viewport(im)
    x, y, right, bottom = bounds
    cfg = _layout(im.crop(bounds), root)
    for k in (
        "header",
        "grid",
        "first",
        "last",
        "second",
        "detail",
        "title",
        "attribute",
        "qty",
        "dust",
        "full_panel",
        "origin",
    ):
        cfg[k] = [value + (x if i % 2 == 0 else y) for i, value in enumerate(cfg[k])]
    cfg.update(size=list(im.size), viewport=list(bounds), scale=[(right - x) / 1600, (bottom - y) / 900])
    return cfg


def manual_layout(saved, im):
    """Rescale legacy boxes to a new client, preserving the original file."""
    w, h = saved["size"]
    dx, dy, r, b = viewport(im)
    old_x, old_y, old_r, old_b = saved.get("viewport", [0, 0, w, h])
    sx, sy = (r - dx) / (old_r - old_x), (b - dy) / (old_b - old_y)
    cfg = {"size": list(im.size), "viewport": [dx, dy, r, b], "cols": int(saved["cols"])}
    for name in ("first", "last", "second", "title", "qty", "grid"):
        box = cfg[name] = [
            round((v - old_y) * sy + dy if i % 2 else (v - old_x) * sx + dx)
            for i, v in enumerate(saved[name])
        ]
        if not (0 <= box[0] < box[2] <= im.width and 0 <= box[1] < box[3] <= im.height):
            raise RuntimeError("手动布局超出当前游戏画面，请使用自动定位。")
    x, y, x1, y1 = cfg["title"]
    aw = max(8, round((x1 - x) * 0.16))
    cfg["attribute"] = [min(x1, im.width - aw), y, min(x1 + aw, im.width), y1]
    cfg["full_panel"] = [
        min(x, cfg["qty"][0]),
        y,
        max(cfg["attribute"][2], cfg["qty"][2]),
        min(im.height, max(cfg["qty"][3], y + round((b - dy) * 0.72))),
    ]
    cfg["manual"] = True
    return cfg


def header_present(im, cfg, root):
    """Re-check the collection controls so a changed screen cannot be scanned."""
    if "header" not in cfg:
        return True
    header = np.asarray(im.crop(cfg["header"]).convert("L"))
    t = cv2.resize(template_gray(root, "header.PNG"), (header.shape[1], header.shape[0]))
    return cv2.matchTemplate(header, t, cv2.TM_CCOEFF_NORMED)[0, 0] >= 0.50


def count_marker(detail, root):
    """Original yellow pointer under the selected finish, scaled to the client."""
    w, h = detail.size
    template = template_gray(root, "count_header.png")
    x0, y0 = int(w * 0.65), int(h * 0.62)
    area = np.asarray(detail.convert("L"))[y0 : int(h * 0.90), x0:]
    candidates = []
    for factor in (1, 0.90, 1.1):
        side = max(8, round(template.shape[0] * w / 352 * factor))
        if min(area.shape) < side:
            continue
        t = cv2.resize(template, (side, side))
        _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(area, t, cv2.TM_CCOEFF_NORMED))
        if score >= 0.72:
            candidates.append((score, x + x0, y + y0 + side, side))
    return max(candidates) if candidates else None


def save_regions(im, cfg, folder):
    """Local diagnostic only, never sent anywhere. Only show the two used panels."""
    import json
    from PIL import Image, ImageDraw

    folder = Path(folder)
    (folder / "layout.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    canvas = Image.new("RGB", im.size, (16, 26, 36))
    for field in ("header", "full_panel", "grid"):
        if field in cfg:
            region = tuple(cfg[field])
            canvas.paste(im.crop(region), region[:2])
    draw = ImageDraw.Draw(canvas)
    for field, color in [
        ("header", "#aabbcc"),
        ("grid", "#32ddb7"),
        ("title", "#9cf0ff"),
        ("attribute", "#ffc857"),
        ("qty", "#32ddb7"),
        ("dust", "#ff9b9b"),
    ]:
        if field in cfg:
            draw.rectangle(cfg[field], outline=color, width=2)
    if "origin" in cfg:
        x, y = cfg["origin"]
        px, py = cfg["pitch"]
        for row in range(5):
            for col in range(cfg["cols"]):
                left, top = x + col * px, y + row * py
                draw.rectangle(
                    (left - px / 2, top - py / 2, left + px / 2, top + py / 2), outline="#32ddb7"
                )
                draw.ellipse((left - 4, top - 4, left + 4, top + 4), fill="#ffc857")
    canvas.save(folder / "layout.png")
