"""Simple native Windows-style UI for ShinchanHelper v0.1.37."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import ttk
from browser_registry import SUPPORTED_BROWSERS

FONT = "Microsoft JhengHei UI"


class RoundedButton(tk.Canvas):
    """Keyboard-accessible rounded control with the existing ttk state API."""
    def __init__(self, parent, text, command):
        super().__init__(parent, highlightthickness=0, bg='#fffaf0', takefocus=1)
        self.label = text
        self.command = command
        self.disabled = False
        self.bind('<Configure>', lambda event: self._draw())
        self.bind('<ButtonRelease-1>', lambda event: self.invoke())
        self.bind('<Return>', lambda event: self.invoke())
        self.bind('<space>', lambda event: self.invoke())
        self.bind('<FocusIn>', lambda event: self._draw())
        self.bind('<FocusOut>', lambda event: self._draw())

    def _draw(self):
        self.delete('all')
        w,h = self.winfo_width(),self.winfo_height()
        self.create_polygon(25,2,w-25,2,w-2,2,w-2,25,w-2,h-25,w-2,h-2,w-25,h-2,
                            25,h-2,2,h-2,2,h-25,2,25,2,2,smooth=True,
                            fill='#eae5dc' if self.disabled else '#43b68c',
                            outline='#17324c' if self.focus_get() is self else '#c5d9cd',width=2)
        symbol = '▶' if self.label == '開始' else '■'
        self.create_text(w/2,h/2,text=symbol+'  '+self.label,font=(FONT,20,'bold'),
                         fill='#838d91' if self.disabled else 'white')

    def configure(self, cnf=None, **kwargs):
        if 'text' in kwargs:
            self.label = kwargs.pop('text')
            self._draw()
        if cnf or kwargs:
            return super().configure(cnf, **kwargs)

    def cget(self, key):
        return self.label if key == 'text' else super().cget(key)

    def state(self, states):
        self.disabled = 'disabled' in states
        self._draw()

    def instate(self, states):
        return self.disabled if 'disabled' in states else not self.disabled

    def invoke(self):
        if not self.disabled:
            self.focus_set()
            return self.command()


def _configure_styles(root: tk.Tk) -> None:
    style = ttk.Style(root)
    # On Windows this selects a native ttk theme when available.  Falling back
    # to the current theme is harmless on older systems.
    for candidate in ("vista", "xpnative", "winnative"):
        if candidate in style.theme_names():
            try:
                style.theme_use(candidate)
                break
            except tk.TclError:
                pass
    style.configure("TLabel", font=(FONT, 10))
    style.configure("TLabelframe.Label", font=(FONT, 10))
    style.configure("TButton", font=(FONT, 10), padding=(10, 5))
    style.configure("State.TLabel", font=(FONT, 10, "bold"))


def _legacy_build_ui(app, title):
    root = app.root
    root.title(title)
    root.geometry("680x520")
    root.minsize(620, 470)
    root.resizable(True, True)
    root.protocol("WM_DELETE_WINDOW", app.close)
    _configure_styles(root)

    app.state_text = tk.StringVar(value="尚未開始")
    app.detail_text = tk.StringVar(value="先開啟遊戲，按開始後 3 秒內切回遊戲。")
    app.metrics_text = tk.StringVar(value="點擊 0 次　擷取 — ms　辨識 — ms　每輪 — ms")
    app.browser_text = tk.StringVar(value="\n".join(f"{entry['display_name']}：尚未開始" for entry in SUPPORTED_BROWSERS.values()))

    outer = ttk.Frame(root, padding=(20, 16, 20, 16))
    outer.pack(fill="both", expand=True)

    ttk.Label(outer, text=title, font=(FONT, 11)).pack(anchor="w")
    ttk.Label(
        outer,
        text="Windows 自動操作分享版 · 全程本機執行 · 不需要 AI API",
    ).pack(anchor="w", pady=(8, 0))
    ttk.Label(
        outer,
        text="Chrome、Brave、Firefox、Edge 可各開一個已登入的小新遊戲視窗（網頁縮放 100%，不要最小化）。開始後依遊戲狀態輪流操作；只有一個視窗也可以使用。",
        wraplength=620,
        justify="left",
    ).pack(anchor="w", pady=(10, 12))

    app.status_frame = ttk.LabelFrame(outer, text="目前狀態", padding=(12, 10))
    app.status_frame.pack(fill="x")
    ttk.Label(app.status_frame, textvariable=app.state_text, style="State.TLabel").pack(anchor="w")
    ttk.Label(
        app.status_frame,
        textvariable=app.detail_text,
        wraplength=610,
        justify="left",
    ).pack(anchor="w", pady=(8, 0))
    ttk.Separator(app.status_frame).pack(fill="x", pady=9)
    ttk.Label(app.status_frame, textvariable=app.browser_text, wraplength=610, justify="left").pack(anchor="w")
    ttk.Label(app.status_frame, textvariable=app.metrics_text).pack(anchor="w", pady=(8, 0))

    controls = ttk.Frame(outer)
    controls.pack(fill="x", pady=(16, 10))
    app.start_button = ttk.Button(controls, text="開始", command=app.start)
    app.stop_button = ttk.Button(controls, text="停止", command=app.stop)
    app.start_button.pack(side="left", fill="x", expand=True, padx=(0, 6))
    app.stop_button.pack(side="left", fill="x", expand=True, padx=(6, 0))

    ttk.Label(
        outer,
        text="ESC：全部停止\n切到其他程式或非遊戲分頁時不操作；切回遊戲後自動重新辨識。",
        justify="left",
        wraplength=620,
    ).pack(anchor="w", pady=(0, 12))

    log_path = os.path.join(os.environ.get("LOCALAPPDATA", "%LOCALAPPDATA%"), "ShinchanHelper")
    ttk.Label(outer, text=f"紀錄：{log_path}").pack(anchor="w")


def render_browsers(app, snapshot):
    browsers = snapshot.get("browsers", {})
    from share_app import STATE_LABELS

    labels = []
    for key, definition in SUPPORTED_BROWSERS.items():
        display = definition["display_name"]
        entry = browsers.get(key)
        if entry is None:
            state = "等待遊戲視窗" if app.run_active else "尚未開始"
            count = 0
        else:
            raw = entry.get("state", "wait")
            state = "已停止" if not app.run_active else STATE_LABELS.get(raw, raw)
            count = entry.get("clicks", 0)
        labels.append(f"{display}：{state}（{count} 次）")
        if hasattr(app, 'browser_rows'):
            value, counter = app.browser_rows[key]
            value.set(state)
            counter.set(f'{count} 次')
    app.browser_text.set("\n".join(labels))


def build_ui(app, title):
    root = app.root
    root.title(title)
    root.geometry('720x850')
    root.minsize(720,850)
    root.configure(bg='#d7eee3')
    root.protocol('WM_DELETE_WINDOW', app.close)
    root.bind('<Escape>', lambda event: app.stop())
    style = ttk.Style(root)
    style.theme_use('clam')
    style.configure('Mint.TButton',font=(FONT,18,'bold'),padding=16,background='#43b68c',foreground='white',borderwidth=0)
    style.map('Mint.TButton',background=[('disabled','#eae5dc'),('active','#299c78')],foreground=[('disabled','#838d91')])
    style.configure('Log.TButton',font=(FONT,12,'bold'),padding=8,background='#fff2dc',foreground='#17324c',borderwidth=0)
    app.state_text = tk.StringVar(value='已停止')
    app.detail_text = tk.StringVar(value='')
    app.metrics_text = tk.StringVar(value='點擊 0 次　擷取 — ms　辨識 — ms　每輪 — ms')
    app.browser_text = tk.StringVar()
    c = tk.Canvas(root,width=720,height=850,bg='#fffaf0',highlightthickness=0)
    c.pack(fill='both',expand=True,padx=8,pady=8)
    def rounded(x,y,w,h,fill,r=22):
        c.create_polygon(x+r,y,x+w-r,y,x+w,y,x+w,y+r,x+w,y+h-r,x+w,y+h,x+w-r,y+h,x+r,y+h,x,y+h,x,y+h-r,x,y+r,x,y,smooth=True,fill=fill,outline='')
    def text(x,y,value,size=12,color='#17324c',weight='normal'):
        c.create_text(x,y,text=value,anchor='w',fill=color,font=(FONT,size,weight))
    text(28,55,'忍者小幫手' if app.selected_mode == 'ninja' else '小新小幫手',28,weight='bold')
    text(30,105,'本機自動操作・免 AI API',18,'#08775b','bold')
    text(30,147,'遊戲視窗請保持開啟・網頁縮放 100%')
    # Keep a Tk image reference for the lifetime of the window.
    from PIL import Image, ImageTk
    mascot_path = os.path.join(os.path.dirname(__file__), 'assets', '貓米圖.png')
    with Image.open(mascot_path) as original:
        mascot = original.convert('RGBA')
    mascot.thumbnail((196, 196), Image.Resampling.LANCZOS)
    app.mascot_image = ImageTk.PhotoImage(mascot, master=root)
    c.create_image(588, 106, image=app.mascot_image)
    rounded(18,208,668,390,'#ffffff')
    text(39,238,'▥   目前狀態',18,'#08775b','bold')
    rounded(34,268,636,80,'#e9f7ed')
    text(51,307,'✓',30,'#43b68c','bold')
    app.status_frame = tk.Label(c,textvariable=app.state_text,bg='#e9f7ed',fg='#08775b',font=(FONT,22,'bold'),anchor='w')
    c.create_window(112,282,window=app.status_frame,anchor='nw',width=540,height=51)
    app.browser_rows = {}
    for i,(key,entry) in enumerate(SUPPORTED_BROWSERS.items()):
        y = 365+i*44
        rounded(34,y,636,38,'#f7f4ef',13)
        c.create_oval(46,y+8,68,y+30,fill=['#35aa72','#ed7547','#eea646','#32acc5'][i],outline='')
        text(80,y+19,entry['display_name'],14,weight='bold')
        value = tk.StringVar(value='已停止' if i<2 else '尚未開始')
        count = tk.StringVar(value='0 次')
        label = tk.Label(c,textvariable=value,bg='#f7f4ef',fg='#08775b',font=(FONT,11),anchor='w')
        c.create_window(204,y+3,window=label,anchor='nw',width=337,height=30)
        counter = tk.Label(c,textvariable=count,bg='#f7f4ef',fg='#17324c',font=(FONT,12),anchor='e')
        c.create_window(549,y+3,window=counter,anchor='nw',width=98,height=30)
        app.browser_rows[key] = (value,count)
    rounded(34,547,636,36,'#e9f7ed',12)
    metrics = tk.Label(c,textvariable=app.metrics_text,bg='#e9f7ed',fg='#08775b',font=(FONT,11,'bold'))
    c.create_window(43,550,window=metrics,anchor='nw',width=618,height=28)
    app.start_button = RoundedButton(c,text='開始',command=app.start)
    app.stop_button = RoundedButton(c,text='停止',command=app.stop)
    c.create_window(34,620,window=app.start_button,anchor='nw',width=308,height=65)
    c.create_window(358,620,window=app.stop_button,anchor='nw',width=308,height=65)
    rounded(18,708,668,112,'#fff2dc')
    text(42,736,'☀   ESC　全部停止',18,weight='bold')
    text(91,767,'離開遊戲頁面時自動暫停')
    app.log_button = ttk.Button(c,text='▱  開啟紀錄資料夾  ›',style='Log.TButton',command=app.open_log_folder)
    c.create_window(83,785,window=app.log_button,anchor='nw',width=260,height=32)
    for x in range(0,720,110):
        c.create_oval(x,830,x+160,920,fill='#cde7c5',outline='')
