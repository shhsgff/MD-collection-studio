"""Master Duel Collection Studio. The GUI thread owns all Tk and display state."""

import ctypes
from ctypes import wintypes
import json
import os
import queue
import webbrowser
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from PIL import ImageTk

from scanner import ROOT, U, Scanner, area, center, client, game, screenshot
from auto_layout import locate, manual_layout, viewport, save_regions
from capture_store import atomic_json
import ocr_engine
import results

from runtime_paths import APP_DIR, VERSION, EDITION, DOWNLOAD, find_tess, missing_component

CONFIG = APP_DIR / "calibration.json"
STATUS = {
    "PREVIEW": "首张试扫",
    "COMPLETE": "扫描结束",
    "REVIEW_REQUIRED": "扫描结束，部分记录待核",
    "PARTIAL": "已停止，保留现有结果",
    "ERROR": "未能开始扫描",
}


def activate():
    """Locate the actual game, not the studio or a similarly named web tab."""
    U.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
    U.FindWindowW.restype = wintypes.HWND
    U.SetForegroundWindow.argtypes = [wintypes.HWND]
    U.IsIconic.argtypes = [wintypes.HWND]
    U.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    for title in ("masterduel", "Master Duel"):
        h = U.FindWindowW(None, title)
        if h:
            if U.IsIconic(h):
                U.ShowWindow(h, 9)
            U.SetForegroundWindow(h)
            return h


class Calibrator(tk.Toplevel):
    labels = [
        "1/6 框选整个右侧卡牌列表视口（不包含搜索栏和滚动条）",
        "2/6 框选第一行第一张卡牌的完整缩略图",
        "3/6 框选第一行最后一张卡牌的完整缩略图",
        "4/6 框选第二行第一张卡牌的完整缩略图",
        "5/6 框选左侧完整卡名文字，右侧属性图标会单独保存",
        "6/6 框选三项持有数量，例如 3/0/0，位于可分解数量上方",
    ]

    def __init__(self, parent, im, callback, columns):
        super().__init__(parent)
        self.title("截图标定：拖动鼠标框选")
        self.image = im
        self.callback = callback
        self.columns = columns
        self.boxes = []
        self.start = None
        self.scale = min(
            (self.winfo_screenwidth() - 120) / im.width, (self.winfo_screenheight() - 180) / im.height, 1
        )
        self.photo = ImageTk.PhotoImage(
            im.resize((int(im.width * self.scale), int(im.height * self.scale)))
        )
        self.label = ttk.Label(self, text=self.labels[0], font=("Microsoft YaHei", 12))
        self.label.pack(pady=8)
        self.canvas = tk.Canvas(
            self, width=self.photo.width(), height=self.photo.height(), highlightthickness=0
        )
        self.canvas.pack()
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        self.canvas.bind("<ButtonPress-1>", self.down)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.up)
        ttk.Button(self, text="撤销上一步", command=self.undo).pack(pady=6)

    def down(self, e):
        self.start = (e.x, e.y)
        self.canvas.delete("preview")

    def drag(self, e):
        if self.start:
            self.canvas.delete("preview")
            self.canvas.create_rectangle(
                *self.start, e.x, e.y, outline="#00ff80", width=2, tags="preview"
            )

    def up(self, e):
        if not self.start:
            return
        a, b = self.start
        self.start = None
        coords = (min(a, e.x), min(b, e.y), max(a, e.x), max(b, e.y))
        box = [max(0, int(v / self.scale)) for v in coords]
        if min(area(box)) < 5:
            return
        self.canvas.delete("preview")
        self.canvas.create_rectangle(
            *coords, outline="#00e7ff", width=2, tags="box" + str(len(self.boxes))
        )
        self.boxes.append(box)
        if len(self.boxes) == 6:
            try:
                g, first, last, second, title, qty = self.boxes
                x, y = center(first)
                lx, ly = center(last)
                sx, sy = center(second)
                px = (lx - x) / (self.columns - 1)
                py = sy - y
                cw, ch = area(first)
                if px < cw * 0.85 or py < ch * 0.85 or abs(ly - y) > ch * 0.2 or abs(sx - x) > cw * 0.2:
                    raise ValueError("卡牌行列框选不一致，请重新标定。")
                if not (g[0] <= x <= lx <= g[2] and g[1] <= y < sy <= g[3]):
                    raise ValueError("卡牌必须位于列表视口内。")
                cfg = dict(
                    size=list(self.image.size),
                    viewport=list(viewport(self.image)),
                    grid=g,
                    first=first,
                    last=last,
                    second=second,
                    title=title,
                    qty=qty,
                    cols=self.columns,
                )
                self.callback(cfg)
                self.destroy()
            except Exception as ex:
                messagebox.showerror("标定失败", str(ex), parent=self)
                while self.boxes:
                    self.undo()
        else:
            self.label.configure(text=self.labels[len(self.boxes)])

    def undo(self):
        if self.boxes:
            self.boxes.pop()
            self.canvas.delete("box" + str(len(self.boxes)))
        self.label.configure(text=self.labels[len(self.boxes)])


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Master Duel Collection Studio  {VERSION}  ·  {EDITION}")
        self.geometry("920x660")
        self.minsize(760, 540)
        self.messages = queue.Queue()
        self.stop = threading.Event()
        self.busy = False
        self.dest = tk.StringVar(value=str(APP_DIR / "exports"))
        self.exe = tk.StringVar(value=find_tess())
        self.delay = tk.DoubleVar(value=0.65)
        self.columns = tk.IntVar(value=6)
        self.manual = tk.BooleanVar(value=False)
        self.title_line = tk.StringVar(value="准备就绪  ·  自动定位游戏窗口和卡牌区域")
        self.feedback = tk.StringVar(value="每个卡位单独保存，按游戏内显示的卡名汇总。")
        self.last_dir = None
        self.data = []
        self.saved = None
        if CONFIG.is_file():
            try:
                self.saved = json.loads(CONFIG.read_text(encoding="utf-8"))
                self.columns.set(self.saved["cols"])
            except (OSError, ValueError, KeyError):
                self.saved = None
        self.build()
        self.refresh_ocr()
        self.after(75, self.poll)

    def refresh_ocr(self):
        issue = missing_component(self.exe.get())
        if issue:
            self.title_line.set("OCR 未就绪  ·  可打开旧表格")
            self.feedback.set(issue)
            if not self.download_button.winfo_manager():
                self.download_button.pack(anchor="w", before=self.tabs, pady=(0, 8))
        elif self.download_button.winfo_manager():
            self.download_button.pack_forget()
            self.title_line.set("准备就绪  ·  已找到 OCR 引擎和英文模型")
            self.feedback.set("点击试扫第一张即可检查识别结果。")
        return not issue

    def download_exe(self):
        try:
            if webbrowser.open(DOWNLOAD):
                return
        except (OSError, webbrowser.Error):
            pass
        self.clipboard_clear()
        self.clipboard_append(DOWNLOAD)
        messagebox.showinfo("下载单文件版", "已复制 GitHub 下载链接。请在浏览器地址栏中粘贴并打开。")

    def build(self):
        self.option_add("*Font", ("Microsoft YaHei UI", 10))
        frame = ttk.Frame(self, padding=(18, 14))
        frame.pack(fill="both", expand=True)
        top = ttk.Frame(frame)
        top.pack(fill="x")
        ttk.Label(top, text="卡牌库存", font=("Microsoft YaHei UI", 20, "bold")).pack(side="left")
        ttk.Button(top, text="打开本次目录", command=self.open_dest).pack(side="right")
        ttk.Button(top, text="打开旧表格", command=self.load).pack(side="right", padx=6)
        ttk.Label(
            frame,
            text="在英文版 Master Duel 中打开 Edit Deck，筛选已拥有卡牌，取消其他筛选，将列表滚到顶部。",
            wraplength=770,
        ).pack(anchor="w", pady=(8, 0))
        ttk.Label(
            frame,
            text="窗口完整放在主屏幕。点击扫描后程序会操作鼠标，按 Esc 随时停止并查看已扫记录。",
            wraplength=770,
        ).pack(anchor="w")
        controls = ttk.Frame(frame)
        controls.pack(fill="x", pady=(12, 10))
        for label, command in [
            ("开始自动扫描", lambda: self.start(False)),
            ("试扫第一张", lambda: self.start(True)),
            ("查看定位图", self.layout_preview),
            ("设置", self.settings),
        ]:
            ttk.Button(controls, text=label, command=command).pack(side="left", padx=(0, 6))
        ttk.Button(controls, text="导出副本", command=self.export).pack(side="right")
        ttk.Label(
            frame,
            textvariable=self.title_line,
            font=("Microsoft YaHei UI", 11, "bold"),
            foreground="#135873",
        ).pack(anchor="w")
        ttk.Label(frame, textvariable=self.feedback, wraplength=725, foreground="#764500").pack(
            anchor="w", pady=(4, 8)
        )
        self.download_button = ttk.Button(
            frame, text="从 GitHub 下载单文件版（内置 OCR）", command=self.download_exe
        )
        self.tabs = ttk.Notebook(frame)
        self.tabs.pack(fill="both", expand=True)
        self.tables = []
        for title in ("卡名汇总", "逐卡记录", "运行记录"):
            pane = ttk.Frame(self.tabs, padding=6)
            self.tabs.add(pane, text=title)
            if title == "运行记录":
                self.console = tk.Text(
                    pane, height=6, wrap="word", font=("Consolas", 10), state="disabled"
                )
                self.console.pack(fill="both", expand=True)
                break
            toolbar = ttk.Frame(pane)
            toolbar.pack(side="bottom", fill="x", pady=(6, 0))
            if not self.tables:
                for label, command in [
                    ("添加", lambda: self.edit(True)),
                    ("修改选中项", lambda: self.edit(False)),
                    ("移除选中项", self.remove),
                ]:
                    ttk.Button(toolbar, text=label, command=command).pack(side="left", padx=(0, 5))
                ttk.Label(toolbar, text="修改只用于导出副本，保留原始记录。").pack(side="left")
            else:
                ttk.Label(toolbar, text="双击查看该卡原图。空白表示识别不确定。").pack(side="left")
            columns = results.COLUMNS if not self.tables else ("row", "column", *results.COLUMNS)
            labels = results.LABELS if not self.tables else ("行", "列", *results.LABELS)
            tree = ttk.Treeview(pane, columns=columns, show="headings", selectmode="browse", height=8)
            for k, label in zip(columns, labels):
                tree.heading(k, text=label)
                tree.column(
                    k,
                    width=280 if k == "name" else 62,
                    anchor="w" if k == "name" else "center",
                    minwidth=40,
                    stretch=k == "name",
                )
            tree.tag_configure("review", foreground="#8A4A00", background="#FFF6DD")
            bar = ttk.Scrollbar(pane, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
            tree.pack(side="left", fill="both", expand=True)
            self.tables.append(tree)
        self.tables[0].bind("<Double-1>", lambda e: self.edit(False))
        self.tables[1].bind("<Double-1>", self.show_card)
        self.raw = []

    def open_dest(self):
        try:
            folder = self.last_dir or Path(self.dest.get())
            folder.mkdir(exist_ok=True, parents=True)
            os.startfile(folder)
        except OSError as ex:
            messagebox.showerror("无法打开目录", str(ex))

    def layout_preview(self):
        if not self.last_dir or not (self.last_dir / "layout.png").exists():
            messagebox.showinfo("自动定位", "试扫或自动扫描后，可查看程序定位的区域和点击中心。")
            return
        os.startfile(self.last_dir / "layout.png")

    def show_card(self, event):
        selected = self.tables[1].selection()
        if not selected or not self.last_dir:
            return
        row = self.raw[int(selected[0])]
        # Display only scanner-produced PNGs in this session's evidence directory.
        path = (self.last_dir / row.get("detail_image", "")).resolve()
        if (
            path.parent == (self.last_dir / "cards").resolve()
            and path.suffix == ".png"
            and path.is_file()
        ):
            os.startfile(path)

    def settings(self):
        window = tk.Toplevel(self)
        window.title("设置")
        window.transient(self)
        window.grab_set()
        pane = ttk.Frame(window, padding=15)
        pane.pack(fill="both", expand=True)

        def browse(var, folder):
            name = (
                filedialog.askdirectory(parent=window)
                if folder
                else filedialog.askopenfilename(
                    parent=window, filetypes=[("Tesseract", "tesseract.exe")]
                )
            )
            if name:
                var.set(name)

        for label, var, folder in [("输出目录", self.dest, True), ("OCR 引擎", self.exe, False)]:
            row = ttk.Frame(pane)
            row.pack(fill="x", pady=4)
            ttk.Label(row, text=label, width=12).pack(side="left")
            ttk.Entry(row, textvariable=var, width=48).pack(side="left")
            ttk.Button(row, text="浏览", command=lambda v=var, f=folder: browse(v, f)).pack(side="left")
        ttk.Label(pane, text="单文件版和便携版自带英文 OCR。手动选择时请指定 tesseract.exe。").pack(
            anchor="w"
        )
        row = ttk.Frame(pane)
        row.pack(fill="x", pady=10)
        ttk.Label(row, text="点击后等待（秒）").pack(side="left")
        ttk.Spinbox(row, from_=0.5, to=5, increment=0.05, textvariable=self.delay, width=6).pack(
            side="left"
        )
        ttk.Separator(pane).pack(fill="x", pady=8)
        ttk.Label(pane, text="默认使用原版分区自动定位。以下选项仅供特殊布局使用。").pack(anchor="w")
        row = ttk.Frame(pane)
        row.pack(fill="x", pady=5)
        ttk.Checkbutton(row, text="使用手动布局", variable=self.manual).pack(side="left")
        ttk.Label(row, text="每行列数").pack(side="left", padx=(15, 3))
        ttk.Spinbox(row, from_=2, to=12, textvariable=self.columns, width=4).pack(side="left")
        ttk.Button(row, text="手动框选", command=lambda: (window.destroy(), self.calibrate())).pack(
            side="right"
        )
        ttk.Button(pane, text="完成", command=window.destroy).pack(anchor="e", pady=(8, 0))
        self.wait_window(window)
        self.refresh_ocr()

    def calibrate(self):
        if self.busy:
            return
        try:
            c = self.columns.get()
            if not 2 <= c <= 12:
                raise ValueError("列数必须为 2 到 12")
        except (ValueError, tk.TclError) as e:
            messagebox.showerror("设置", str(e))
            return
        messagebox.showinfo("手动布局", "先显示一张卡的详情。确定后 3 秒内切回游戏窗口。")
        self.withdraw()
        activate()

        def capture():
            try:
                im = screenshot(game())
                self.deiconify()
                Calibrator(self, im, self.save_config, c)
            except Exception as e:
                self.deiconify()
                messagebox.showerror("布局", str(e))

        self.after(3000, capture)

    def save_config(self, cfg):
        atomic_json(CONFIG, cfg)
        self.saved = cfg
        self.manual.set(True)
        self.feedback.set("本次已启用手动布局。重新启动程序默认自动定位。")

    def populate(self, index, entries):
        tree = self.tables[index]
        tree.delete(*tree.get_children())
        for i, row in enumerate(entries):
            review = row["review"] == "YES"
            values = [row[k] for k in results.COLUMNS]
            values[5] = "待核" if review else "—"
            if index:
                values = [self.raw[i]["row"], self.raw[i]["column"], *values]
            tree.insert("", "end", iid=str(i), values=values, tags=("review",) if review else ())

    def load(self):
        path = filedialog.askopenfilename(filetypes=[("库存 CSV", "*.csv")])
        if not path:
            return
        try:
            self.data = [results.normalize(row) for row in results.read_table(path)]
            self.raw = []
            self.populate(0, self.data)
            self.populate(1, [])
            self.tabs.select(0)
            self.last_dir = Path(path).parent
            self.title_line.set(f"已打开 {len(self.data)} 条记录")
            self.feedback.set(str(path))
        except Exception as ex:
            messagebox.showerror("读取失败", str(ex))

    def edit(self, new):
        selection = self.tables[0].selection()
        if not new and not selection:
            return
        index = None if new else int(selection[0])
        src = {} if new else self.data[index]
        win = tk.Toplevel(self)
        win.title("编辑库存副本")
        win.transient(self)
        win.grab_set()
        variables = []
        for i, label in enumerate(results.LABELS[:4]):
            ttk.Label(win, text=label).grid(row=i, column=0, padx=10)
            value = tk.StringVar(value=src.get(results.COLUMNS[i], "" if i == 0 else "0"))
            ttk.Entry(win, width=45, textvariable=value).grid(row=i, column=1, padx=10, pady=6)
            variables.append(value)

        def apply():
            name, *parts = [v.get().strip() for v in variables]
            if not name or any(not v.isdecimal() or len(v) > 6 for v in parts):
                messagebox.showerror("格式", "请填写卡名及三项非负整数。", parent=win)
                return
            changed = dict(
                zip(results.COLUMNS, [name, *parts, sum(map(int, parts)), "NO", src.get("dustable", "")])
            )
            if new:
                self.data.append(changed)
            else:
                self.data[index] = changed
            self.populate(0, self.data)
            self.feedback.set("修改仅在当前表中生效。点击导出副本以保存。")
            win.destroy()

        ttk.Button(win, text="应用到副本", command=apply).grid(row=4, column=1, pady=10)

    def remove(self):
        selection = self.tables[0].selection()
        if selection and messagebox.askyesno("移除", "从当前副本移除选中记录？原始扫描记录仍保留。"):
            self.data.pop(int(selection[0]))
            self.populate(0, self.data)

    def export(self):
        entries = self.data
        if self.tabs.index("current") == 1 and self.raw:
            entries = [results.normalize(r) for r in self.raw]
        if not entries:
            messagebox.showinfo("导出", "当前没有可导出的记录。逐卡记录可在本次目录查看。")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            initialfile="库存副本",
            filetypes=[("Excel 工作簿", "*.xlsx"), ("CSV 表格", "*.csv")],
        )
        if path:
            try:
                if (
                    self.last_dir
                    and Path(path).resolve().parent == self.last_dir.resolve()
                    and Path(path).name.lower()
                    in {"scans.csv", "collection.csv", "conflicts.csv", "variants.csv"}
                ):
                    raise ValueError("请改用新的文件名，保留原始扫描结果。")
                results.export(path, entries)
                self.feedback.set("已导出  " + path)
            except Exception as ex:
                messagebox.showerror("导出失败", str(ex))

    def start(self, trial):
        # Validate before hiding the result window, activating the game or
        # creating an empty scan folder. Previous scans stay visible on error.
        if self.busy or not self.refresh_ocr():
            return
        try:
            delay = self.delay.get()
            if not 0.5 <= delay <= 5:
                raise ValueError("点击后等待时间应在 0.5 到 5 秒之间。")
            saved = self.saved if self.manual.get() else None
            if self.manual.get() and not saved:
                raise ValueError("没有手动布局，关闭该选项即可自动定位。")
            out = Path(self.dest.get()).expanduser().resolve() / datetime.now().strftime(
                "%Y%m%d-%H%M%S-%f"
            )
            out.mkdir(parents=True)
        except Exception as ex:
            messagebox.showerror("无法开始", str(ex))
            return
        self.stop.clear()
        self.busy = True
        self.last_dir = out
        exe = self.exe.get()
        self.withdraw()
        self.overlay = tk.Toplevel(self)
        self.overlay.overrideredirect(True)
        self.overlay.attributes("-topmost", True)
        self.live = tk.StringVar(value="准备切回游戏窗口…")
        self.overlay_label = tk.Label(
            self.overlay,
            textvariable=self.live,
            font=("Microsoft YaHei UI", 10),
            bg="#10273B",
            fg="white",
            justify="center",
            padx=5,
            pady=5,
        )
        self.overlay_label.pack(fill="both", expand=True)
        self.overlay.geometry("420x86+20+20")
        self.overlay.update_idletasks()
        h = activate()
        if h:
            try:
                x, y, w, height = client(h)
                self.place_status((x, y), {"size": [w, height]})
            except Exception:
                pass

        def tick(seconds):
            if seconds and not self.stop.is_set():
                self.live.set(
                    f"{seconds} 秒后{'试扫首张' if trial else '自动扫描'}   ·   Esc 停止\n请切回游戏窗口，保持卡牌列表可见"
                )
                self.after(1000, tick, seconds - 1)
                return
            self.live.set("正在定位游戏区域并检查 OCR…\nEsc 停止并查看已采集的记录")
            threading.Thread(
                target=self.worker, args=(out, trial, exe, saved, delay), daemon=True
            ).start()

        tick(3)

    def place_status(self, pos, cfg):
        x, y = pos
        w, h = cfg["size"]
        left, top, r, b = cfg.get("viewport", (0, 0, w, h))
        # The centre deck region is not used by the list or the detail reader.
        width = int((r - left) * 0.38)
        self.overlay_label.configure(wraplength=width - 14)
        self.overlay.geometry(
            f"{width}x104+{max(0, x + left + int((r - left) * 0.27))}+{max(0, y + top + int((b - top) * 0.42))}"
        )

    def worker(self, out, trial, exe, saved, delay):
        # No Tk access from the scan thread. Always hand back a result or an error.
        report = {"status": "ERROR", "scanned_slots": 0, "unique_names": 0, "review_slots": 0}

        def log(text):
            self.messages.put(("log", text))

        def progress(text):
            self.messages.put(("progress", text))

        def layout(pos, cfg):
            self.messages.put(("place", (pos, cfg)))
            log(
                "游戏客户区 {}×{}   列表 {}   卡名 {}   数量 {}".format(
                    *cfg["size"], cfg["grid"], cfg["title"], cfg["qty"]
                )
            )

        scan = None
        try:
            if self.stop.is_set():
                raise InterruptedError("已取消扫描。")
            ocr_engine.configure(exe)
            h = game()
            pos = client(h)[:2]
            im = screenshot(h)
            cfg = manual_layout(saved, im) if saved else locate(im, ROOT)
            layout(pos, cfg)
            save_regions(im, cfg, out)
            if self.stop.is_set():
                raise InterruptedError("已取消扫描。")
            scan = Scanner(h, cfg, out, log, delay, self.stop, progress, layout)
            scan.run(trial=trial)
            report = scan.result
        except Exception as ex:
            if scan:
                report = scan.report(status="PARTIAL")
            report["reason"] = str(ex) or type(ex).__name__
            try:
                (out / "traceback.txt").write_text(traceback.format_exc(), encoding="utf-8")
                atomic_json(out / "report.json", report)
            except OSError as save_error:
                report["reason"] += " 无法写入报告 " + str(save_error)
        finally:
            self.messages.put(("done", report))

    def finish(self, report):
        self.busy = False
        self.overlay.destroy()
        self.deiconify()
        self.lift()
        self.title_line.set(
            f"{STATUS[report['status']]}   ·   {report['scanned_slots']} 个卡位   ·   {report['unique_names']} 种卡   ·   {report['review_slots']} 个卡位待核"
        )
        note = report.get("reason") or (
            "请核对卡名和普通、闪卡、皇家数量。"
            if report["status"] == "PREVIEW"
            else "双击逐卡记录可查看原始截图。"
        )
        if report.get("repeated_names"):
            note += f"  有 {report['repeated_names']} 个卡名出现在多个位置，已标记复核。"
        self.feedback.set(note)
        self.data, self.raw = [], []
        for table in self.tables:
            table.delete(*table.get_children())
        self.tabs.select(2)
        if not self.last_dir:
            return
        try:
            path = self.last_dir / "collection.csv"
            if path.is_file():
                self.data = [results.normalize(r) for r in results.read_table(path)]
                self.populate(0, self.data)
            log = self.last_dir / "scans.jsonl"
            if log.is_file():
                with log.open(encoding="utf-8") as f:
                    self.raw = [json.loads(line) for line in f if line.strip()]
                self.populate(1, [results.normalize(r) for r in self.raw])
            self.tabs.select(
                1 if self.raw and (report["review_slots"] or not self.data) else 0 if self.data else 2
            )
        except Exception as ex:
            self.feedback.set(note + " 表格读取失败，请打开本次目录。" + str(ex))
        self.messages.put(("log", self.title_line.get() + "  " + self.feedback.get()))

    def poll(self):
        try:
            if self.busy and U and U.GetAsyncKeyState(0x1B) & 0x8000:
                self.stop.set()
                self.live.set("正在停止，保存已采集的记录…")
            for _ in range(70):
                try:
                    action, item = self.messages.get_nowait()
                except queue.Empty:
                    break
                if action == "done":
                    self.finish(item)
                elif action == "place":
                    self.place_status(*item)
                elif action == "progress":
                    self.live.set(item + "\nEsc 停止并查看结果")
                else:
                    self.console.config(state="normal")
                    self.console.insert("end", item + "\n")
                    if int(self.console.index("end-1c").split(".")[0]) > 1500:
                        self.console.delete("1.0", "201.0")
                    self.console.see("end")
                    self.console.config(state="disabled")
        finally:
            self.after(75, self.poll)


if __name__ == "__main__":
    if os.name != "nt":
        raise SystemExit("Windows only")
    if "--self-test" in sys.argv:
        try:
            from self_check import run

            run(ROOT, find_tess(), App)
            (APP_DIR / "verified.txt").write_text("OK", encoding="utf-8")
        except Exception:
            (APP_DIR / "self-test-error.txt").write_text(traceback.format_exc(), encoding="utf-8")
            raise SystemExit(1)
    else:
        App().mainloop()
