"""Simple native Windows-style UI for ShinchanHelper v0.1.37."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import ttk
from browser_registry import SUPPORTED_BROWSERS

FONT = "Microsoft JhengHei UI"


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


def build_ui(app, title):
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
    app.browser_text.set("\n".join(labels))
