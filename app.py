"""Master Duel Collection Studio - Windows, screenshot-only scanner."""
import ctypes
from ctypes import wintypes
import json
import math
import os
import queue
import re
import shutil
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

if os.name == "nt":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

import cv2
import numpy as np
from PIL import Image, ImageGrab, ImageTk, ImageOps
import pyautogui as mouse
import pytesseract as tess
from inventory import Inventory, counts, key, valid_name, exact_three

ROOT = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
CONFIG = ROOT / "calibration.json"
mouse.FAILSAFE = True
mouse.PAUSE = 0.10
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
    if "masterduel" not in title.value.lower().replace(" ", ""):
        raise RuntimeError("请先点击 Master Duel 游戏窗口，保持它在最前方。")
    return h

def client(h):
    r = wintypes.RECT()
    p = wintypes.POINT(0, 0)
    if not U.GetClientRect(h, ctypes.byref(r)) or not U.ClientToScreen(h, ctypes.byref(p)):
        raise RuntimeError("无法读取游戏客户区")
    return p.x, p.y, r.right, r.bottom

def screenshot(h):
    x, y, w, z = client(h)
    if x < 0 or y < 0 or x+w > mouse.size().width or y+z > mouse.size().height:
        raise RuntimeError("请把整个游戏窗口放在主屏幕内。")
    return ImageGrab.grab(bbox=(x, y, x+w, y+z))

def center(box):
    x0,y0,x1,y1 = box
    return (x0+x1)/2, (y0+y1)/2

def area(box):
    return box[2]-box[0], box[3]-box[1]

def gray(im):
    return np.asarray(im.convert("L"))

def fingerprint(im):
    a = np.asarray(im.convert("L").resize((9,8)))
    return int("".join("1" if x else "0" for x in (a[:,1:] > a[:,:-1]).ravel()), 2)

def stable(a,b):
    if a.shape != b.shape:
        return False
    d = cv2.absdiff(a,b)
    return np.mean(d) < 2.5 and np.mean(d > 22) < .025

def shift_pixels(old, new, pitch):
    """Find upward scrolling using several independent horizontal strips."""
    h,w = old.shape
    strip = max(12, int(pitch*.60))
    lo, hi = int(w*.07), int(w*.93)
    hits = []
    for y in [int(h*f) for f in (.22,.43,.64,.80)]:
        if y+strip >= h:
            continue
        patch = old[y:y+strip,lo:hi]
        if patch.std() < 12:
            continue
        result = cv2.matchTemplate(new[:,lo:hi], patch, cv2.TM_CCOEFF_NORMED)
        _, score, _, loc = cv2.minMaxLoc(result)
        dy = y-loc[1]
        if score >= .83 and 2 <= dy <= h-strip:
            hits.append(dy)
    for dy in hits:
        agreeing = [a for a in hits if abs(a-dy) <= 3]
        if len(agreeing) >= 2:
            return int(round(float(np.median(agreeing))))
    return None

class Calibrator(tk.Toplevel):
    labels = [
        "1/6 框选整个右侧卡牌列表视口（不包含搜索栏和滚动条）",
        "2/6 框选第一行第一张卡牌的完整缩略图",
        "3/6 框选第一行最后一张卡牌的完整缩略图",
        "4/6 框选第二行第一张卡牌的完整缩略图",
        "5/6 框选左侧卡牌名称文字（不要包含属性图标）",
        "6/6 框选左侧持有数量，例如 0/0/1（不要包含其他文字）"
    ]
    def __init__(self, parent, im, callback, columns):
        super().__init__(parent)
        self.title("截图标定：拖动鼠标框选")
        self.image=im
        self.callback=callback
        self.columns=columns
        self.boxes=[]
        self.start=None
        self.scale=min((self.winfo_screenwidth()-120)/im.width,
                       (self.winfo_screenheight()-180)/im.height,1)
        self.photo=ImageTk.PhotoImage(im.resize((int(im.width*self.scale),int(im.height*self.scale))))
        self.label=ttk.Label(self,text=self.labels[0],font=("Microsoft YaHei",12))
        self.label.pack(pady=8)
        self.canvas=tk.Canvas(self,width=self.photo.width(),height=self.photo.height(),highlightthickness=0)
        self.canvas.pack()
        self.canvas.create_image(0,0,image=self.photo,anchor="nw")
        self.canvas.bind("<ButtonPress-1>",self.down)
        self.canvas.bind("<B1-Motion>",self.drag)
        self.canvas.bind("<ButtonRelease-1>",self.up)
        ttk.Button(self,text="撤销上一步",command=self.undo).pack(pady=6)
    def down(self,e):
        self.start=(e.x,e.y)
        self.canvas.delete("preview")
    def drag(self,e):
        if self.start:
            self.canvas.delete("preview")
            self.canvas.create_rectangle(*self.start,e.x,e.y,outline="#00ff80",width=2,tags="preview")
    def up(self,e):
        if not self.start:
            return
        a,b=self.start
        self.start=None
        coords=(min(a,e.x),min(b,e.y),max(a,e.x),max(b,e.y))
        box=[max(0,int(v/self.scale)) for v in coords]
        if min(area(box)) < 5:
            return
        self.canvas.delete("preview")
        self.canvas.create_rectangle(*coords,outline="#00e7ff",width=2,tags="box"+str(len(self.boxes)))
        self.boxes.append(box)
        if len(self.boxes)==6:
            try:
                g,first,last,second,title,qty=self.boxes
                x,y=center(first); lx,ly=center(last); sx,sy=center(second)
                px=(lx-x)/(self.columns-1); py=sy-y
                cw,ch=area(first)
                if px < cw*.85 or py < ch*.85 or abs(ly-y)>ch*.2 or abs(sx-x)>cw*.2:
                    raise ValueError("卡牌行列框选不一致，请重新标定。")
                if not (g[0]<=x<=lx<=g[2] and g[1]<=y<sy<=g[3]):
                    raise ValueError("卡牌必须位于列表视口内。")
                cfg=dict(size=list(self.image.size),grid=g,first=first,last=last,
                         second=second,title=title,qty=qty,cols=self.columns)
                self.callback(cfg)
                self.destroy()
            except Exception as ex:
                messagebox.showerror("标定失败",str(ex),parent=self)
                while self.boxes:
                    self.undo()
        else:
            self.label.configure(text=self.labels[len(self.boxes)])
    def undo(self):
        if self.boxes:
            self.boxes.pop()
            self.canvas.delete("box"+str(len(self.boxes)))
        self.label.configure(text=self.labels[len(self.boxes)])

def find_tess():
    bundled = ROOT / "dependencies" / "tesseract" / "tesseract.exe"
    if bundled.is_file():
        return str(bundled)
    if getattr(sys, "frozen", False):
        return ""
    candidates=[os.getenv("TESSERACT_CMD"), str(bundled),
                r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                shutil.which("tesseract")]
    return next((p for p in candidates if p and Path(p).is_file()),"")

def configure_tess(exe):
    if not Path(exe).is_file():
        raise RuntimeError("请选择 tesseract.exe")
    tess.pytesseract.tesseract_cmd=str(Path(exe).resolve())
    data=Path(exe).resolve().parent/"tessdata"
    if (data/"eng.traineddata").exists():
        os.environ["TESSDATA_PREFIX"]=str(data)
    if "eng" not in tess.get_languages(config=""):
        raise RuntimeError("未找到 eng 英文识别模型")

def ocr(im, qty=False):
    # Two preprocessing passes; choose highest-confidence nonempty result.
    im=ImageOps.grayscale(im)
    im=ImageOps.autocontrast(im).resize((im.width*3,im.height*3))
    result=[]
    for variant in (im,ImageOps.invert(im)):
        cfg="--psm 7" + (" -c tessedit_char_whitelist=0123456789/|" if qty else "")
        data=tess.image_to_data(variant,lang="eng",config=cfg,output_type=tess.Output.DICT,timeout=8)
        words=[(str(t).strip(),float(c)) for t,c in zip(data["text"],data["conf"])
               if str(t).strip() and float(c)>=0]
        if words:
            s=" ".join(t for t,c in words)
            conf=sum(c for t,c in words)/len(words)
            if qty:
                q=counts(s.replace(" / ","/"))
                if q is not None and conf>=30:
                    result.append((conf,q))
            elif valid_name(s) and conf>=45:
                result.append((conf,s))
    return max(result,key=lambda x:x[0])[1] if result else None

class Scanner:
    def __init__(self,h,cfg,out,log,delay,stop):
        self.h=h
        self.cfg=cfg
        self.out=out
        self.log=log
        self.delay=delay
        self.stop=stop
        self.inv=Inventory()
        self.failures=[]
        self.seen=set()
        self.offset=0
        self.g=cfg["grid"]
        self.fx,self.fy=center(cfg["first"])
        lx,_=center(cfg["last"])
        _,sy=center(cfg["second"])
        self.px=(lx-self.fx)/(cfg["cols"]-1)
        self.py=sy-self.fy
        self.cw,self.ch=area(cfg["first"])
        self.last=None
        self.status="PARTIAL"
    def guard(self):
        if self.stop.is_set() or (U.GetAsyncKeyState(0x1B)&0x8000):
            raise InterruptedError("用户停止")
        if U.GetForegroundWindow()!=self.h:
            raise InterruptedError("游戏失去前台焦点，已安全停止")
        x,y,w,h=client(self.h)
        if [w,h]!=self.cfg["size"]:
            raise InterruptedError("游戏窗口尺寸变化，请重新标定")
        if x<0 or y<0 or x+w>mouse.size().width or y+h>mouse.size().height:
            raise InterruptedError("游戏窗口超出主屏幕")
        return x,y
    def snap(self):
        self.guard()
        return screenshot(self.h)
    def move(self,x,y):
        a,b=self.guard()
        mouse.moveTo(round(a+x),round(b+y))
    def click(self,x,y):
        self.move(x,y)
        self.guard()
        mouse.click()
    def neutral(self):
        # Move outside the card list, without clicking.
        self.move(max(2,self.g[0]-15),max(2,self.g[1]-10))
    def list_image(self):
        self.neutral()
        time.sleep(.15)
        return gray(self.snap().crop(self.g))
    def select(self,x,y):
        self.click(x,y)
        time.sleep(self.delay)
        im=self.snap()
        title=ocr(im.crop(self.cfg["title"]))
        q=ocr(im.crop(self.cfg["qty"]),True)
        return title,q,im
    def tile_box(self,x,y):
        return (int(x-self.cw*.35),int(y-self.ch*.35),
                int(x+self.cw*.35),int(y+self.ch*.35))
    def slots(self):
        # World row index stays fixed even when the scroll moves a partial row.
        lo=max(0,math.ceil((self.g[1]+self.ch/2-self.fy+self.offset)/self.py-.05))
        hi=math.floor((self.g[3]-self.ch/2-self.fy+self.offset)/self.py+.05)
        for row in range(lo,hi+1):
            y=self.fy+row*self.py-self.offset
            for col in range(self.cfg["cols"]):
                x=self.fx+col*self.px
                if self.g[0]+self.cw*.4<=x<=self.g[2]-self.cw*.4:
                    yield (row,col),x,y
    def scan_page(self):
        im=self.snap()
        for slot,x,y in self.slots():
            self.guard()
            if slot in self.seen:
                continue
            tile=im.crop(self.tile_box(x,y))
            # Empty deck-list background is usually low texture. Keep a diagnostic
            # of empty slots and never consider it proof that scanning is complete.
            if gray(tile).std()<9:
                self.seen.add(slot)
                continue
            art=fingerprint(tile)
            title=q=None
            for attempt in range(3):
                title,q,detail=self.select(x,y)
                if title and q and sum(q)>0:
                    # Read again after animation; do not accept a stale or unstable name.
                    time.sleep(.25)
                    check=self.snap()
                    t2=ocr(check.crop(self.cfg["title"]))
                    q2=ocr(check.crop(self.cfg["qty"]),True)
                    if t2 and key(t2)==key(title) and q2==q:
                        break
                time.sleep(.35)
            else:
                self.failures.append([list(slot),str(title),str(q)])
                detail.crop(self.cfg["title"]).save(self.out/("failed_%d_%d_name.png"%slot))
                detail.crop(self.cfg["qty"]).save(self.out/("failed_%d_%d_qty.png"%slot))
                self.log("未识别: 行%d 列%d"%(slot[0]+1,slot[1]+1))
                self.seen.add(slot)
                continue
            self.inv.add(title,q,slot,art)
            self.seen.add(slot)
            self.last=(slot,title,q,art)
            self.inv.export(self.out)
            self.log("%s | %d/%d/%d | 已收录 %d 种"%(title,*q,len(self.inv.cards)))
    def scroll(self,old):
        for _ in range(2):
            self.move(*center(self.g))
            self.guard()
            mouse.scroll(-1)
            time.sleep(max(.75,self.delay))
            new=self.list_image()
            if stable(old,new):
                time.sleep(.4)
                if stable(new,self.list_image()):
                    continue
            dy=shift_pixels(old,new,self.py)
            if dy is None:
                raise RuntimeError("滚动位移无法可靠确认，停止并保留部分结果；请核对列表标定。")
            return dy
        return 0
    def finish_bottom(self):
        positions=list(self.slots())
        if not self.last:
            return False
        slot,name,q,art=self.last
        matching=[(x,y) for s,x,y in positions if s==slot]
        if not matching:
            return False
        # The final confirmed card is clicked THREE times, each fresh OCR exact.
        x,y=matching[0]
        observations=[]
        for i in range(3):
            title,qty,_=self.select(x,y)
            if not title or qty is None:
                return False
            observations.append((title,qty,slot))
            self.log("底部确认 %d/3: %s"%(i+1,title))
        return exact_three(observations,True) and key(observations[-1][0])==key(name) and observations[-1][1]==q
    def run(self):
        self.out.mkdir(parents=True,exist_ok=True)
        error=""
        try:
            self.guard()
            for page in range(12000):
                self.scan_page()
                old=self.list_image()
                dy=self.scroll(old)
                if not dy:
                    if self.finish_bottom():
                        self.status="COMPLETE" if not self.failures and not self.inv.conflicts else "REVIEW_REQUIRED"
                        break
                    raise RuntimeError("列表停止滚动，但最后一张卡未通过连续三次一致验证。")
                self.offset+=dy
                self.log("滚动 %d px，累计 %d px"%(dy,self.offset))
            else:
                raise RuntimeError("达到安全页数上限，未确认到底")
        except Exception as ex:
            error=str(ex)
            self.log("停止: "+error)
            (self.out/"traceback.txt").write_text(traceback.format_exc(),encoding="utf-8")
        finally:
            self.inv.export(self.out)
            report={"status":self.status,"unique_names":len(self.inv.cards),
                    "recognized_slots":len(self.inv.slots),"failed_slots":self.failures,
                    "conflicts":len(self.inv.conflicts),"reason":error}
            (self.out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
            self.log("状态: "+self.status+" | "+str(self.out))
        return self.status

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Master Duel Collection Studio 1.0.1")
        self.geometry("780x580")
        self.minsize(640,450)
        self.cfg=None
        self.messages=queue.Queue()
        self.stop=threading.Event()
        self.busy=False
        self.exe=tk.StringVar(value=find_tess())
        self.columns=tk.IntVar(value=6)
        self.delay=tk.DoubleVar(value=.8)
        self.dest=tk.StringVar(value=str(ROOT/"exports"))
        self.state=tk.StringVar(value="未标定")
        f=ttk.Frame(self,padding=18)
        f.pack(fill="both",expand=True)
        ttk.Label(f,text="游戏王 · 卡牌库存导出",font=("Microsoft YaHei",21,"bold")).pack(anchor="w")
        ttk.Label(f,text="截图识别 · 卡名库存索引 · 底部连续三次一致才结束").pack(anchor="w",pady=(2,12))
        for label,var,cmd in [("OCR 路径",self.exe,self.choose_exe),("输出目录",self.dest,self.choose_dest)]:
            line=ttk.Frame(f);line.pack(fill="x",pady=3)
            ttk.Label(line,text=label,width=10).pack(side="left")
            ttk.Entry(line,textvariable=var).pack(side="left",fill="x",expand=True)
            ttk.Button(line,text="浏览",command=cmd).pack(side="left",padx=4)
        line=ttk.Frame(f);line.pack(fill="x",pady=8)
        ttk.Label(line,text="每行列数").pack(side="left")
        ttk.Spinbox(line,from_=2,to=12,width=5,textvariable=self.columns).pack(side="left",padx=8)
        ttk.Label(line,text="点击后等待(秒)").pack(side="left")
        ttk.Spinbox(line,from_=.5,to=5,increment=.1,width=5,textvariable=self.delay).pack(side="left",padx=8)
        ttk.Label(line,textvariable=self.state).pack(side="right")
        line=ttk.Frame(f);line.pack(fill="x",pady=7)
        ttk.Button(line,text="1. 标定游戏画面",command=self.calibrate).pack(side="left",padx=3)
        ttk.Button(line,text="2. 测试当前卡牌",command=lambda:self.start(True)).pack(side="left",padx=3)
        ttk.Button(line,text="3. 开始完整扫描",command=lambda:self.start(False)).pack(side="left",padx=3)
        ttk.Button(line,text="打开导出目录",command=self.open_dest).pack(side="right")
        ttk.Label(f,text="先设置英文、只显示已拥有的卡牌、列表置顶。窗口隐藏后请点击游戏。Esc 可停止。",wraplength=700).pack(anchor="w")
        self.console=tk.Text(f,height=13,wrap="word",font=("Consolas",10))
        self.console.pack(fill="both",expand=True,pady=10)
        self.after(100,self.poll)
        if CONFIG.exists():
            try:
                self.cfg=json.loads(CONFIG.read_text(encoding="utf-8"))
                self.columns.set(self.cfg["cols"])
                self.state.set("已保存标定")
            except Exception:
                self.cfg=None
    def choose_exe(self):
        p=filedialog.askopenfilename(filetypes=[("Tesseract","tesseract.exe"),("EXE","*.exe")])
        if p:self.exe.set(p)
    def choose_dest(self):
        p=filedialog.askdirectory()
        if p:self.dest.set(p)
    def open_dest(self):
        p=Path(self.dest.get());p.mkdir(parents=True,exist_ok=True)
        os.startfile(p)
    def log(self,s):
        self.messages.put(s)
    def poll(self):
        while not self.messages.empty():
            s=self.messages.get_nowait()
            if s=="__DONE__":
                self.busy=False
                self.deiconify()
            else:
                self.console.insert("end",s+"\n");self.console.see("end")
        self.after(100,self.poll)
    def calibrate(self):
        if self.busy:return
        try:
            c=self.columns.get()
            if not 2<=c<=12:raise ValueError("列数必须 2–12")
        except Exception as e:
            messagebox.showerror("设置",str(e));return
        messagebox.showinfo("准备标定","关闭筛选菜单，列表置顶，先点一张卡显示名称和数量。\n确定后 3 秒内点击游戏窗口。")
        self.withdraw()
        def capture():
            try:
                h=game();im=screenshot(h)
                self.deiconify()
                Calibrator(self,im,self.save_config,c)
            except Exception as e:
                self.deiconify();messagebox.showerror("标定",str(e))
        self.after(3000,capture)
    def save_config(self,cfg):
        self.cfg=cfg
        CONFIG.write_text(json.dumps(cfg,ensure_ascii=False,indent=2),encoding="utf-8")
        self.state.set("已标定")
        self.log("标定成功: "+str(cfg["size"]))
    def start(self,test):
        if self.busy:return
        if not self.cfg:
            messagebox.showerror("请先标定","先点击标定游戏画面。");return
        try:
            exe=self.exe.get();dest=Path(self.dest.get());delay=self.delay.get()
            if not .5<=delay<=5:raise ValueError("等待时间必须 0.5–5 秒")
        except Exception as e:
            messagebox.showerror("设置",str(e));return
        messagebox.showinfo("准备","请确认游戏列表置顶、仅显示已拥有卡牌、没有筛选条件。\n确定后 3 秒内点击游戏窗口。Esc 可停止。")
        self.busy=True;self.stop.clear();self.withdraw()
        cfg=dict(self.cfg)
        def worker():
            try:
                configure_tess(exe)
                h=game()
                if list(screenshot(h).size)!=cfg["size"]:
                    raise RuntimeError("游戏大小与标定不一致，请重新标定")
                if test:
                    im=screenshot(h)
                    self.log("卡名: "+str(ocr(im.crop(cfg["title"]))))
                    self.log("持有数量(普通/闪/皇家): "+str(ocr(im.crop(cfg["qty"]),True)))
                else:
                    out=dest/datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                    Scanner(h,cfg,out,self.log,delay,self.stop).run()
            except Exception as e:
                self.log("错误: "+str(e))
            finally:
                self.messages.put("__DONE__")
        self.after(3000,lambda:threading.Thread(target=worker,daemon=True).start())

if __name__=="__main__":
    if os.name!="nt":
        raise SystemExit("Windows only")
    App().mainloop()
