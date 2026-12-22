"""Master Duel Collection Studio - Windows, screenshot-only scanner."""

import ctypes
from ctypes import wintypes
import math
import os
import sys
import time
import traceback
from pathlib import Path

if os.name == "nt":
    try:
        if not ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

import numpy as np
from PIL import ImageGrab
import ocr_engine as ocr
from auto_layout import header_present, locate, manual_layout
from capture_store import CaptureStore, atomic_json
from inventory import key, exact_three
from motion import stable, shift_pixels, PageGuard, same_view_after_resize

ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
if os.name == "nt":
    import pyautogui as mouse

    mouse.FAILSAFE = True
    mouse.PAUSE = 0.07
else:
    mouse = None
U = ctypes.windll.user32 if os.name == "nt" else None
if U:
    U.GetForegroundWindow.restype = wintypes.HWND
    U.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    U.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    U.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    U.GetAsyncKeyState.argtypes = [ctypes.c_int]
    U.GetAsyncKeyState.restype = ctypes.c_short


def game():
    h = U.GetForegroundWindow()
    title = ctypes.create_unicode_buffer(512)
    U.GetWindowTextW(h, title, 512)
    if title.value.lower().replace(" ", "") != "masterduel":
        raise RuntimeError("没有找到前台游戏。请在倒计时结束前切回 Master Duel。")
    return h


def client(h):
    r = wintypes.RECT()
    p = wintypes.POINT(0, 0)
    if not U.GetClientRect(h, ctypes.byref(r)) or not U.ClientToScreen(h, ctypes.byref(p)):
        raise RuntimeError("无法读取游戏客户区")
    return p.x, p.y, r.right, r.bottom


def screenshot(h):
    x, y, w, z = client(h)
    if x < 0 or y < 0 or x + w > mouse.size().width or y + z > mouse.size().height:
        raise RuntimeError("请把整个游戏窗口放在主屏幕内。")
    return ImageGrab.grab(bbox=(x, y, x + w, y + z))


def center(box):
    x0, y0, x1, y1 = box
    return (x0 + x1) / 2, (y0 + y1) / 2


def area(box):
    return box[2] - box[0], box[3] - box[1]


def gray(im):
    return np.asarray(im.convert("L"))


def fingerprint(im):
    a = np.asarray(im.convert("L").resize((9, 8)))
    return int("".join("1" if x else "0" for x in (a[:, 1:] > a[:, :-1]).ravel()), 2)


class LayoutChanged(Exception):
    pass


class Scanner:
    def __init__(self, h, cfg, out, log, delay, stop, progress=None, relocated=None):
        self.h, self.cfg, self.out = h, cfg, Path(out)
        self.log, self.delay, self.stop = log, delay, stop
        self.progress = progress or (lambda message: None)
        self.pos = client(h)[:2] if h else (0, 0)
        self.failures = []
        self.seen = set()
        self.offset = self.empty = self.missing = 0
        self.relocated = relocated or (lambda pos, cfg: None)
        self.reference = None
        self.resize_count = 0
        self.saved = cfg if cfg.get("manual") else None
        self.configure(cfg)
        self.last = None
        self.pages = 0
        self.status = "PARTIAL"
        self.store = CaptureStore(out)

    def configure(self, cfg):
        self.cfg = cfg
        self.g = cfg["grid"]
        self.fx, self.fy = cfg.get("origin", center(cfg["first"]))
        lx, _ = center(cfg["last"])
        _, sy = center(cfg["second"])
        self.px, self.py = cfg.get("pitch", ((lx - self.fx) / (cfg["cols"] - 1), sy - self.fy))
        self.cw, self.ch = cfg.get("tile_size", area(cfg["first"]))

    def reflow(self):
        self.notify("检测到窗口变化，暂停点击并重新定位")
        self.resize_count += 1
        time.sleep(0.55)
        if self.stop.is_set() or game() != self.h:
            raise InterruptedError("调整窗口时游戏失去焦点，已停止。")
        bounds = client(self.h)
        current = screenshot(self.h)
        cfg = manual_layout(self.saved, current) if self.saved else locate(current, ROOT)
        if bounds != client(self.h):
            raise InterruptedError("游戏窗口仍在移动，请保持窗口稳定。")
        new_grid = gray(current.crop(cfg["grid"]))
        if self.reference is not None and not same_view_after_resize(self.reference, new_grid):
            raise InterruptedError("窗口变化后无法确认还是同一屏卡牌，已保存结果，避免重复点击。")
        rows = self.offset / self.py
        self.configure(cfg)
        self.offset = rows * self.py
        self.pos = bounds[:2]
        self.reference = new_grid
        self.relocated(self.pos, cfg)
        self.notify(f"已重新定位到 {bounds[2]}×{bounds[3]}，继续采集未扫卡位")

    def guard(self):
        if self.stop.is_set() or (U.GetAsyncKeyState(0x1B) & 0x8000):
            raise InterruptedError("用户停止")
        if U.GetForegroundWindow() != self.h:
            raise InterruptedError("游戏失去前台焦点，已安全停止")
        x, y, w, h = client(self.h)
        if x < 0 or y < 0 or x + w > mouse.size().width or y + h > mouse.size().height:
            raise InterruptedError("游戏窗口超出主屏幕")
        if (x, y) != self.pos or [w, h] != self.cfg["size"]:
            raise LayoutChanged()
        return x, y

    def snap(self):
        self.guard()
        image = screenshot(self.h)
        self.guard()
        return image

    def move(self, x, y):
        a, b = self.guard()
        mouse.moveTo(round(a + x), round(b + y))

    def click(self, x, y):
        self.move(x, y)
        a, b = self.guard()
        if math.dist(mouse.position(), (a + x, b + y)) > 3:
            raise InterruptedError("鼠标位置改变，已停止点击。")
        mouse.click()

    def neutral(self):
        # Move outside the card list, without clicking.
        self.move(max(2, self.g[0] - 15), max(2, self.g[1] - 10))

    def list_image(self):
        self.neutral()
        time.sleep(0.15)
        im = self.snap()
        if not header_present(im, self.cfg, ROOT):
            raise InterruptedError("游戏界面已变化，无法找到右侧列表，已停止。")
        return gray(im.crop(self.g))

    def tile_box(self, x, y):
        return (
            int(x - self.cw * 0.35),
            int(y - self.ch * 0.35),
            int(x + self.cw * 0.35),
            int(y + self.ch * 0.35),
        )

    def slots(self):
        # World row index stays fixed even when the scroll moves a partial row.
        lo = max(0, math.ceil((self.g[1] + self.ch / 2 - self.fy + self.offset) / self.py - 0.05))
        hi = math.floor((self.g[3] - self.ch / 2 - self.fy + self.offset) / self.py + 0.05)
        for row in range(lo, hi + 1):
            y = self.fy + row * self.py - self.offset
            for col in range(self.cfg["cols"]):
                x = self.fx + col * self.px
                if self.g[0] + self.cw * 0.4 <= x <= self.g[2] - self.cw * 0.4:
                    yield (row, col), x, y

    def notify(self, text):
        self.log(text)
        self.progress(
            f"已扫 {len(self.store.slots)} 个卡位  ·  {len(self.store.library)} 种卡  ·  待核 {self.store.review}\n{text}"
        )

    def select(self, x, y, confirm=False):
        """One click per slot. Sample a moving title on a bounded schedule.
        A scrolling effect paragraph must not keep the scanner waiting.
        """
        self.click(x, y)
        time.sleep(self.delay)
        first = self.snap()
        if not header_present(first, self.cfg, ROOT):
            raise InterruptedError("已离开卡牌列表，停止点击。")
        title_box = self.cfg["title"]
        frames = [first.crop(title_box)]
        time.sleep(0.20)
        last = self.snap()
        frames.append(last.crop(title_box))
        moving = not stable(gray(frames[0]), gray(frames[1]))
        if moving:
            time.sleep(0.35)
            last = self.snap()
            frames.append(last.crop(title_box))
        title = ocr.name(frames[0])
        self.guard()
        status = []
        if moving or not title:
            titles = [title]
            for frame in frames[1:]:
                titles.append(ocr.name(frame))
                self.guard()
            if not title or any(not t or key(t) != key(title) for t in titles):
                title = ocr.join_title(titles)
                status.append("TITLE_MOVING" if title else "TITLE_UNREADABLE")
        if not title and not status:
            status.append("TITLE_UNREADABLE")
        q, source = ocr.ownership(last, self.cfg, ROOT)
        self.guard()
        if q and not stable(gray(first.crop(self.cfg["qty"])), gray(last.crop(self.cfg["qty"]))):
            if ocr.ownership(first, self.cfg, ROOT) != (q, source):
                q = None
        if not q:
            status.append("COUNT_UNREADABLE")
        elif source != "triple":
            status.append("COUNT_POINTER")
        dust = None
        if not confirm and "dust" in self.cfg:
            dust = ocr.number(last.crop(self.cfg["dust"]))
            if q and dust is not None and dust > sum(q):
                dust = None
        return (
            title,
            q,
            last,
            ("+".join(status) or "OK"),
            source,
            dust,
            frames if moving or not title else (),
        )

    def scan_page(self, trial=False):
        im = self.snap()
        if not header_present(im, self.cfg, ROOT):
            raise InterruptedError("未找到卡牌列表，已停止。")
        before = len(self.store.slots)
        for slot, x, y in self.slots():
            self.guard()
            if slot in self.seen:
                continue
            tile = im.crop(self.tile_box(x, y))
            if gray(tile).std() < 9:
                self.seen.add(slot)
                self.empty += 1
                continue
            self.last = None
            label = f"第 {slot[0] + 1} 行 · 第 {slot[1] + 1} 列"
            self.notify(label + "  正在读取")
            title, q, detail, status, source, dust, frames = self.select(x, y)
            cfg = self.cfg
            panel = detail.crop(cfg["full_panel"])
            self.store.add(
                slot,
                title,
                q,
                tile,
                panel,
                detail.crop(cfg["attribute"]),
                "",
                status,
                art=fingerprint(tile),
                source=source,
                dust=dust,
                samples=frames,
            )
            self.seen.add(slot)
            self.last = (slot, title, q, status)
            self.missing = 0 if title else self.missing + 1
            if status != "OK":
                self.failures.append([list(slot), title, q, status])
            values = "/".join(map(str, q)) if q else "数量待核"
            self.notify(
                f"{label}  {title or '卡名待核'}  {values}" + (" · 待核" if status != "OK" else "")
            )
            if trial:
                break
            if self.missing >= 10:
                raise RuntimeError(
                    "连续 10 个卡位未读到可靠卡名。已保存截图，请先试扫首张并核对语言和画面。"
                )
        return len(self.store.slots) - before

    def scroll(self, old):
        for attempt in range(2):
            self.move(*center(self.g))
            self.guard()
            mouse.scroll(-1)
            time.sleep(max(0.75, self.delay))
            new = self.list_image()
            if stable(old, new):
                time.sleep(0.35)
                new = self.list_image()
                if stable(old, new):
                    self.notify(f"列表未移动，正在确认底部 {attempt + 1}/2")
                    continue
            dy = shift_pixels(old, new, self.py)
            if not dy:
                raise RuntimeError(
                    "无法确认列表移动了多少，已停止以免重复或漏扫。请检查列表是否被遮挡。"
                )
            self.reference = new
            return dy
        return 0

    def finish_bottom(self):
        if not self.last:
            return False
        slot, name, q, status = self.last
        matching = [(x, y) for s, x, y in self.slots() if s == slot]
        # Never fall back to an earlier readable card if the final one failed.
        if not matching or not name or not q or status != "OK":
            return False
        x, y = matching[0]
        observations = []
        for i in range(3):
            self.notify(f"最后一张核对 {i + 1}/3  {name}")
            title, qty, _, check, *_ = self.select(x, y, confirm=True)
            if not title or not qty or check != "OK":
                return False
            observations.append((title, qty, slot))
        return (
            exact_three(observations, True)
            and key(observations[-1][0]) == key(name)
            and observations[-1][1] == q
        )

    def report(self, reason="", status=None):
        return {
            "status": status or self.status,
            "pages": self.pages,
            "offset_px": self.offset,
            "client_size": self.cfg.get("size"),
            "resize_count": self.resize_count,
            "scanned_slots": len(self.store.slots),
            "unique_names": len(self.store.library),
            "recognized_slots": len(self.store.inv.slots),
            "empty_slots": self.empty,
            "failed_slots": self.failures,
            "review_slots": self.store.review,
            "repeated_names": self.store.duplicates,
            "reason": reason,
            "conflicts": len(self.store.inv.conflicts),
        }

    def run(self, trial=False):
        error = ""
        pages = PageGuard()
        try:
            for page in range(12000):
                self.pages = page + 1
                entered = False
                before = len(self.store.slots)
                for attempt in range(4):
                    try:
                        frame = self.list_image()
                        if not entered:
                            pages.enter(frame)
                            entered = True
                        self.reference = frame
                        self.notify(f"正在扫描第 {self.pages} 屏")
                        if not (trial and self.store.slots):
                            self.scan_page(trial)
                        if not self.store.slots:
                            raise RuntimeError(
                                "首屏未检测到卡牌。请检查已拥有筛选、列表位置和游戏窗口。"
                            )
                        if trial:
                            self.status = "PREVIEW"
                            break
                        atomic_json(self.out / "report.json", self.report(status="RUNNING"))
                        old = self.list_image()
                        self.reference = old
                        dy = self.scroll(old)
                        if not dy:
                            if not self.finish_bottom():
                                raise RuntimeError(
                                    "列表连续两次未动，末张未通过同一位置三次核对。已保留结果，不再重试。"
                                )
                            self.status = (
                                "REVIEW_REQUIRED"
                                if self.failures or self.store.duplicates or self.store.inv.conflicts
                                else "COMPLETE"
                            )
                            break
                        pages.progress(len(self.store.slots) - before)
                        self.offset += dy
                        self.notify(f"向下滚动 {dy} 像素，累计 {self.offset:.0f} 像素")
                        break
                    except LayoutChanged:
                        if attempt == 3:
                            raise InterruptedError("窗口持续变化，已停止点击并保留记录。")
                        self.reflow()
                if self.status != "PARTIAL":
                    break
            else:
                raise RuntimeError("达到总页数保护上限，未确认到底。")
        except InterruptedError as ex:
            error = str(ex)
        except Exception as ex:
            error = str(ex) or type(ex).__name__
            (self.out / "traceback.txt").write_text(traceback.format_exc(), encoding="utf-8")
        finally:
            try:
                self.store.summary()
            except OSError as ex:
                self.status = "PARTIAL"
                error += " 汇总保存失败，请关闭被占用的表格。" + str(ex)
            self.result = self.report(error)
            atomic_json(self.out / "report.json", self.result)
            if error:
                self.log("停止原因  " + error)
            self.log("本次目录  " + str(self.out))
        return self.status
