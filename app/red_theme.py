"""Responsive Shinchan Automation Studio UI built with native Tk widgets."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageOps, ImageTk

from browser_registry import SUPPORTED_BROWSERS

FONT = "Microsoft JhengHei UI"
COLORS = {
    "ink": "#55263a", "muted": "#8b6675", "paper": "#fff5f4",
    "white": "#fffdfb", "blue": "#8bc9e8", "blue_dark": "#d84f78",
    "orange": "#f29a42", "yellow": "#efc452", "green": "#248c4a",
    "red": "#cf315b", "line": "#f3c4d1", "soft": "#fff0f2",
}


def _state_color(state):
    if state == "error":
        return COLORS["red"]
    if state == "paused":
        return COLORS["yellow"]
    if state == "stopping":
        return COLORS["orange"]
    if state == "blind_box_complete":
        return COLORS["green"]
    if state in {"main_auto", "ninja_running"}:
        return COLORS["green"]
    if state in {"stopped", "ready"}:
        return COLORS["muted"]
    return COLORS["orange"]


def _draw_dessert_header(app, event):
    canvas = app.dessert_header
    width, height = max(1, event.width), max(1, event.height)
    if getattr(app, "_dessert_header_size", None) == (width, height):
        return
    app._dessert_header_size = (width, height)
    canvas.delete("all")
    if app.dessert_banner_source is not None:
        banner = ImageOps.fit(
            app.dessert_banner_source,
            (width, height),
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.0),
        )
        app.dessert_banner = ImageTk.PhotoImage(banner, master=app.root)
        canvas.create_image(0, 0, image=app.dessert_banner, anchor="nw")

    center_x = width / 2
    canvas.create_text(
        center_x, height * 0.22,
        text="小新小幫手・v0.1.59",
        fill="#ad7d88", font=(FONT, 9), tags="header-title",
    )
    title_y = height * 0.49
    canvas.create_polygon(
        center_x - 96, title_y - 10,
        center_x - 88, title_y - 12,
        center_x - 81, title_y - 9,
        center_x - 73, title_y - 9,
        center_x - 66, title_y - 12,
        center_x - 58, title_y - 10,
        center_x - 55, title_y - 2,
        center_x - 58, title_y + 6,
        center_x - 65, title_y + 7,
        center_x - 71, title_y + 2,
        center_x - 83, title_y + 2,
        center_x - 89, title_y + 7,
        center_x - 96, title_y + 6,
        smooth=True, splinesteps=16,
        fill="#fff0f1", outline="#b55268", width=2,
        tags="header-title",
    )
    canvas.create_line(center_x - 90, title_y - 4, center_x - 90, title_y + 3,
                       fill="#b55268", width=2, tags="header-title")
    canvas.create_line(center_x - 93, title_y - 0.5, center_x - 87, title_y - 0.5,
                       fill="#b55268", width=2, tags="header-title")
    canvas.create_oval(center_x - 69, title_y - 5, center_x - 66, title_y - 2,
                       fill="#c56e7f", outline="", tags="header-title")
    canvas.create_oval(center_x - 64, title_y + 1, center_x - 61, title_y + 4,
                       fill="#c56e7f", outline="", tags="header-title")
    canvas.create_text(
        center_x - 49, title_y,
        text="遊戲自動化",
        fill="#984d58", font=(FONT, 18, "normal"), anchor="w", tags="header-title",
    )

    pill_width, pill_height = 182, 24
    pill_left, pill_right = center_x - pill_width / 2, center_x + pill_width / 2
    pill_top, pill_bottom = height * 0.69 - pill_height / 2, height * 0.69 + pill_height / 2
    radius = pill_height / 2
    canvas.create_oval(pill_left, pill_top, pill_left + pill_height, pill_bottom,
                       fill="#fff0f2", outline="#b85f70", width=1, tags="header-title")
    canvas.create_oval(pill_right - pill_height, pill_top, pill_right, pill_bottom,
                       fill="#fff0f2", outline="#b85f70", width=1, tags="header-title")
    canvas.create_rectangle(pill_left + radius, pill_top, pill_right - radius, pill_bottom,
                            fill="#fff0f2", outline="#fff0f2", tags="header-title")
    canvas.create_line(pill_left + radius, pill_top, pill_right - radius, pill_top,
                       fill="#b85f70", width=1, tags="header-title")
    canvas.create_line(pill_left + radius, pill_bottom, pill_right - radius, pill_bottom,
                       fill="#b85f70", width=1, tags="header-title")
    canvas.create_text(
        center_x, height * 0.69,
        text="草莓奶油控制室",
        fill="#a65362", font=(FONT, 9), tags="header-title",
    )


def build_ui(app, title):
    root = app.root
    root.title("小新小幫手 v0.1.59 — 草莓奶油控制室")
    root.geometry("1120x760")
    root.minsize(1000, 720)
    root.configure(bg=COLORS["paper"])
    root.protocol("WM_DELETE_WINDOW", app.close)
    root.bind("<Escape>", lambda event: app.stop())
    root.bind("<F8>", lambda event: _toggle_pause(app))

    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("Studio.TFrame", background=COLORS["paper"])
    style.configure("Card.TFrame", background=COLORS["white"])
    style.configure("Studio.TLabel", background=COLORS["paper"], foreground=COLORS["ink"], font=(FONT, 10))
    style.configure("Muted.TLabel", background=COLORS["white"], foreground=COLORS["muted"], font=(FONT, 9))
    style.configure("Title.TLabel", background=COLORS["paper"], foreground="#a9234e", font=(FONT, 21, "bold"))
    style.configure("Section.TLabel", background=COLORS["white"], foreground=COLORS["ink"], font=(FONT, 12, "bold"))

    app.state_text = tk.StringVar(value="已停止")
    app.detail_text = tk.StringVar(value="先開啟遊戲，按開始後切回遊戲視窗。")
    app.metrics_text = tk.StringVar(value="操作 0 次　擷取 — ms　辨識 — ms　每輪 — ms")
    app.browser_text = tk.StringVar(value="尚未開始")
    app.elapsed_text = tk.StringVar(value="00:00:00")
    app.total_clicks_text = tk.StringVar(value="0 次")
    app.active_browsers_text = tk.StringVar(value="0 / 4")
    app.log_expanded = False
    app.started_at = None
    app._last_log_signature = None

    header = tk.Canvas(root, bg=COLORS["paper"], height=126, highlightthickness=0, bd=0)
    header.pack(fill="x", padx=18, pady=(12, 8))
    art_path = Path(__file__).parent / "assets" / "dessert-frame.png"
    try:
        with Image.open(art_path) as source:
            app.dessert_banner_source = source.convert("RGB")
    except OSError:
        app.dessert_banner_source = None
        app.dessert_banner = None
    app.dessert_header = header
    app._dessert_header_size = None
    header.bind("<Configure>", lambda event: _draw_dessert_header(app, event))

    shell = tk.Frame(root, bg=COLORS["paper"])
    shell.pack(fill="both", expand=True, padx=22, pady=(0, 10))
    shell.columnconfigure(0, weight=1, uniform="main")
    shell.columnconfigure(1, weight=1, uniform="main")
    shell.rowconfigure(0, weight=1)
    left = tk.Frame(shell, bg=COLORS["paper"], padx=10)
    left.grid(row=0, column=0, sticky="nsew", padx=(0, 9))
    right = tk.Frame(shell, bg=COLORS["white"], highlightbackground=COLORS["line"], highlightthickness=2, padx=18, pady=15)
    right.grid(row=0, column=1, sticky="nsew", padx=(9, 0))
    right.columnconfigure(0, weight=1)

    status_card = tk.Frame(left, bg=COLORS["white"], highlightbackground=COLORS["line"], highlightthickness=2, padx=16, pady=12)
    status_card.pack(fill="x", pady=(5, 10))
    tk.Label(status_card, text="目前狀態", bg=COLORS["white"], fg=COLORS["muted"], font=(FONT, 10, "bold")).pack(anchor="w")
    app.status_dot = tk.Label(status_card, text="●", bg=COLORS["white"], fg=COLORS["muted"], font=(FONT, 20))
    app.status_dot.pack(side="left", padx=(2, 10), pady=5)
    app.status_frame = tk.Label(status_card, textvariable=app.state_text, bg=COLORS["white"], fg=COLORS["ink"], font=(FONT, 20, "bold"), anchor="w")
    app.status_frame.pack(side="left", fill="x", expand=True)
    tk.Label(status_card, textvariable=app.detail_text, bg=COLORS["white"], fg=COLORS["muted"], font=(FONT, 9), justify="left", wraplength=400, anchor="w").pack(fill="x", pady=(4, 0))

    stats = tk.Frame(left, bg=COLORS["white"], highlightbackground=COLORS["line"], highlightthickness=2, padx=14, pady=11)
    stats.pack(fill="x", pady=(0, 10))
    tk.Label(stats, text="本次修行統計", bg=COLORS["white"], fg=COLORS["ink"], font=(FONT, 12, "bold")).pack(anchor="w", pady=(0, 6))
    for label, variable in (("運行時間", app.elapsed_text), ("本次操作", app.total_clicks_text), ("運作瀏覽器", app.active_browsers_text)):
        line = tk.Frame(stats, bg=COLORS["white"])
        line.pack(fill="x", pady=4)
        tk.Label(line, text=label, bg=COLORS["white"], fg=COLORS["muted"], font=(FONT, 10)).pack(side="left")
        tk.Label(line, textvariable=variable, bg=COLORS["white"], fg=COLORS["ink"], font=(FONT, 13, "bold")).pack(side="right")

    controls = tk.Frame(left, bg=COLORS["paper"])
    controls.pack(fill="x", pady=(5, 4))
    controls.columnconfigure(0, weight=1, uniform="buttons")
    controls.columnconfigure(1, weight=1, uniform="buttons")
    app.start_button = tk.Button(controls, text="▶  開始", command=app.start, bg="#45b52f", fg="white", activebackground="#379c27", activeforeground="white", relief="flat", bd=0, font=(FONT, 15, "bold"), padx=12, pady=15, cursor="hand2", highlightbackground="#2d8a22", highlightthickness=2)
    app.start_button.grid(row=0, column=0, sticky="ew", padx=(0, 6))
    app.stop_button = tk.Button(controls, text="■  停止", command=app.stop, bg="#db3c62", fg="white", activebackground="#c42f54", activeforeground="white", relief="flat", bd=0, font=(FONT, 15, "bold"), padx=12, pady=15, cursor="hand2", state="disabled", highlightbackground="#b72548", highlightthickness=2)
    app.stop_button.grid(row=0, column=1, sticky="ew", padx=(6, 0))
    app.pause_button = tk.Button(left, text="Ⅱ  暫停（F8）", command=lambda: _toggle_pause(app), bg="#fffdfb", fg=COLORS["blue_dark"], activebackground="#ffe6ed", relief="flat", bd=0, font=(FONT, 10, "bold"), padx=10, pady=9, cursor="hand2", state="disabled", highlightbackground=COLORS["line"], highlightthickness=1)
    app.pause_button.pack(fill="x", pady=(5, 0))
    tk.Label(left, text="ESC 全部停止", bg=COLORS["paper"], fg=COLORS["muted"], font=(FONT, 9)).pack(pady=5)

    tk.Label(right, text="瀏覽器執行次數", bg=COLORS["white"], fg="#a9234e", font=(FONT, 16, "bold")).grid(row=0, column=0, sticky="w")
    tk.Label(right, text="執行狀態與操作數來自即時控制器快照", bg=COLORS["white"], fg=COLORS["muted"], font=(FONT, 9)).grid(row=1, column=0, sticky="w", pady=(2, 10))
    app.browser_rows = {}
    app.browser_row_frames = {}
    row_colors = {"Chrome":"#e8f4ff", "Brave":"#ffeddf", "Edge":"#e4f8f8", "Firefox":"#f7e9fb"}
    for index, (key, entry) in enumerate(SUPPORTED_BROWSERS.items(), start=2):
        row = tk.Frame(right, bg=COLORS["soft"], padx=11, pady=10, highlightbackground=COLORS["line"], highlightthickness=1, cursor="hand2")
        row.grid(row=index, column=0, sticky="ew", pady=5)
        name = entry["display_name"]
        tk.Label(row, text=name, width=10, anchor="w", bg=COLORS["soft"], fg=COLORS["ink"], font=(FONT, 11, "bold")).pack(side="left")
        value = tk.StringVar(value="尚未開始")
        count = tk.StringVar(value="0 次")
        tk.Label(row, textvariable=value, bg=COLORS["soft"], fg=COLORS["muted"], font=(FONT, 9), anchor="w").pack(side="left", fill="x", expand=True, padx=7)
        tk.Label(row, textvariable=count, bg=COLORS["soft"], fg=COLORS["ink"], font=(FONT, 12, "bold")).pack(side="right")
        for widget in row.winfo_children():
            widget.bind("<Button-1>", lambda event, browser=key: _show_browser_info(app, browser))
        app.browser_rows[key] = (value, count)
        app.browser_row_frames[key] = (row, row_colors.get(name, COLORS["soft"]), row.winfo_children())

    tk.Frame(right, bg=COLORS["line"], height=2).grid(row=6, column=0, sticky="ew", pady=(14, 10))
    tk.Label(right, text="即時效能", bg=COLORS["white"], fg=COLORS["ink"], font=(FONT, 11, "bold")).grid(row=7, column=0, sticky="w")
    app.metrics_label = tk.Label(right, textvariable=app.metrics_text, bg="#fff2ee", fg="#a23b58", font=(FONT, 10, "bold"), justify="left", anchor="w", padx=10, pady=10, wraplength=460)
    app.metrics_label.grid(row=8, column=0, sticky="ew", pady=(5, 0))

    app.log_frame = tk.Frame(root, bg=COLORS["white"], highlightbackground=COLORS["line"], highlightthickness=1)
    app.log_frame.pack(fill="x", padx=22, pady=(0, 12))
    app.log_frame.columnconfigure(0, weight=1)
    log_head = tk.Frame(app.log_frame, bg=COLORS["white"], padx=13, pady=7)
    log_head.grid(row=0, column=0, sticky="ew")
    tk.Label(log_head, text="執行紀錄", bg=COLORS["white"], fg=COLORS["ink"], font=(FONT, 10, "bold")).pack(side="left")
    tk.Label(log_head, text="本機實際紀錄", bg=COLORS["white"], fg=COLORS["muted"], font=(FONT, 8)).pack(side="left", padx=(9, 0))
    tk.Button(log_head, text="開啟紀錄資料夾", command=app.open_log_folder, bg=COLORS["white"], fg=COLORS["blue_dark"], relief="flat", bd=0, font=(FONT, 9, "bold"), cursor="hand2").pack(side="right", padx=(4, 0))
    app.log_toggle = tk.Button(log_head, text="展開紀錄　⌄", command=lambda: _toggle_logs(app), bg=COLORS["white"], fg=COLORS["blue_dark"], relief="flat", bd=0, font=(FONT, 9, "bold"), cursor="hand2")
    app.log_toggle.pack(side="right")
    app.log_text = tk.Text(app.log_frame, height=3, bg="#fffaf8", fg=COLORS["ink"], relief="flat", bd=0, font=(FONT, 9), wrap="word", padx=12, pady=6, state="disabled")
    app.log_text.grid(row=1, column=0, sticky="ew", padx=1, pady=(0, 1))
    app.log_frame.rowconfigure(1, weight=0)
    app.log_file = _controller_log_path()
    app.current_browser_snapshots = {}
    app._last_state_color = None
    _set_log_text(app, ["尚無執行紀錄；開始自動玩後會顯示控制器實際紀錄。"])
    _refresh_status(app, {})
    _set_log_text(app, _read_recent_events(app.log_file))


def _controller_log_path():
    local_data = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local_data) / "ShinchanHelper" / "controller.jsonl"


def _divider(parent, pady=(8, 8)):
    tk.Frame(parent, bg=COLORS["line"], height=1).pack(fill="x", pady=pady)


def _metric(parent, label, variable, app, key):
    if key == "task":
        variable = tk.StringVar(value="尚未開始")
        app.task_text = variable
    row = tk.Frame(parent, bg=COLORS["white"])
    row.pack(fill="x", pady=3)
    tk.Label(row, text=label, bg=COLORS["white"], fg=COLORS["muted"], font=(FONT, 8)).pack(side="left")
    tk.Label(row, textvariable=variable, bg=COLORS["white"], fg=COLORS["ink"], font=(FONT, 9, "bold"), anchor="e").pack(side="right", fill="x", expand=True, padx=(8, 0))


def _draw_scene(app, width, height, dx=0, dy=0):
    canvas = app.scene_canvas
    if not canvas.winfo_exists() or width < 80 or height < 80:
        return
    canvas.delete("scene")
    w, h = width, height
    if getattr(app, "room_original", None) is not None:
        room = ImageOps.fit(app.room_original, (int(w * 1.025), int(h * 1.025)),
                            method=Image.Resampling.LANCZOS,
                            centering=(0.5 + dx / max(1, w) * 0.35,
                                       0.5 + dy / max(1, h) * 0.35))
        app.room_photo = ImageTk.PhotoImage(room, master=app.root)
        app.room_image_id = canvas.create_image(w/2 + dx, h/2 + dy, image=app.room_photo,
                                                tags=("scene", "room-image"))
        canvas.tag_bind("room-image", "<Button-1>", lambda event: _show_task_info(app))
        _draw_station_tags(app, canvas, w, h)
        _rounded(canvas, 16, h-39, 175, 25, "#fffdf7", "#e6ddcf", 12, tags=("scene",))
        canvas.create_text(28, h-27, text="SHINCHAN OFFICE  /  LIVE BROWSER STATUS",
                           anchor="w", fill=COLORS["blue_dark"], font=(FONT, 8, "bold"), tags="scene")
        app.room_center = (w/2, h/2)
        app.animation_offset = 0
        return
    # Airy illustrated room, with an isometric floor plane and layered furniture.
    canvas.create_rectangle(0, 0, w, h * .62, fill="#eaf6fb", outline="", tags="scene")
    canvas.create_rectangle(0, h * .62, w, h, fill="#fff8e9", outline="", tags="scene")
    canvas.create_polygon(w*.05, h*.13, w*.48, h*.03, w*.94, h*.18, w*.51, h*.31,
                          fill="#fffdf7", outline="#e3e9df", width=2, tags="scene")
    canvas.create_polygon(w*.05, h*.13, w*.05, h*.59, w*.51, h*.77, w*.51, h*.31,
                          fill="#fffaf1", outline="#e3e9df", width=2, tags="scene")
    canvas.create_polygon(w*.51, h*.31, w*.94, h*.18, w*.94, h*.61, w*.51, h*.77,
                          fill="#f8fbf3", outline="#e3e9df", width=2, tags="scene")
    # Window and wall shelf.
    wx, wy = w*.12+dx*.25, h*.22+dy*.2
    canvas.create_polygon(wx, wy, wx+w*.19, wy-h*.035, wx+w*.19, wy+h*.19, wx, wy+h*.24,
                          fill="#d4effb", outline="#b4d8e5", width=3, tags="scene")
    canvas.create_line(wx+w*.095, wy-h*.02, wx+w*.095, wy+h*.22, fill="#ffffff", width=4, tags="scene")
    canvas.create_line(wx, wy+h*.11, wx+w*.19, wy+h*.075, fill="#ffffff", width=4, tags="scene")
    canvas.create_polygon(w*.67, h*.23, w*.86, h*.18, w*.86, h*.21, w*.67, h*.27,
                          fill="#d9a66e", outline="#bd8956", tags="scene")
    for i, color in enumerate(("#f4cf61", "#8bc9e8", "#f49a58")):
        sx = w*(.70+i*.055)
        canvas.create_rectangle(sx, h*.16, sx+w*.04, h*.235, fill=color, outline="", tags="scene")
    # Plant in an isometric pot.
    px, py = w*.82+dx*.18, h*.52+dy*.2
    canvas.create_oval(px-w*.045, py-h*.015, px+w*.045, py+h*.018, fill="#d89c69", outline="#c08250", tags="scene")
    canvas.create_polygon(px-w*.036, py, px+w*.036, py, px+w*.026, py+h*.09, px-w*.026, py+h*.09,
                          fill="#eca971", outline="#c08250", tags="scene")
    for ox, oy in ((-.03,-.12),(.02,-.16),(.045,-.09),(-.055,-.07),(0,-.23)):
        lx, ly = px+w*ox, py+h*oy
        canvas.create_oval(lx-w*.025, ly-h*.038, lx+w*.025, ly+h*.01,
                           fill="#79b98d", outline="#5e9e74", width=1, tags="scene")
    # Desk top, sides, keyboard and monitor; perspective polygons add depth.
    deskx, desky = w*.38+dx, h*.49+dy*.3
    canvas.create_polygon(deskx-w*.19, desky, deskx, desky-h*.09, deskx+w*.22, desky-h*.01,
                          deskx+w*.02, desky+h*.11, fill="#c98b59", outline="#ae7045", width=2, tags="scene")
    canvas.create_polygon(deskx-w*.19, desky, deskx+w*.02, desky+h*.11, deskx+w*.02, desky+h*.27,
                          deskx-w*.18, desky+h*.16, fill="#b9784a", outline="#ae7045", tags="scene")
    canvas.create_polygon(deskx+w*.02, desky+h*.11, deskx+w*.22, desky-h*.01, deskx+w*.22, desky+h*.16,
                          deskx+w*.02, desky+h*.27, fill="#c48552", outline="#ae7045", tags="scene")
    mx, my = deskx+w*.01, desky-h*.11
    canvas.create_polygon(mx-w*.09, my, mx+w*.09, my-h*.025, mx+w*.09, my+h*.13, mx-w*.09, my+h*.16,
                          fill="#314a5d", outline="#263b4b", width=2, tags="scene")
    canvas.create_polygon(mx-w*.078, my+h*.012, mx+w*.078, my-h*.012, mx+w*.078, my+h*.105,
                          mx-w*.078, my+h*.126, fill="#9fdded", outline="", tags="scene")
    canvas.create_oval(mx-w*.025, my+h*.035, mx+w*.022, my+h*.09, fill="#f4cf61", outline="", tags="scene")
    canvas.create_line(mx, my+h*.15, mx, my+h*.2, fill="#495c6b", width=4, tags="scene")
    canvas.create_line(mx-w*.04, my+h*.2, mx+w*.04, my+h*.2, fill="#495c6b", width=4, tags="scene")
    for i in range(8):
        x = deskx-w*.075+i*w*.018
        canvas.create_line(x, desky+h*.015, x+w*.012, desky+h*.016, fill="#f5dfb9", width=2, tags="scene")
    # Mascot artwork keeps the character recognizable and animated gently.
    size = min(w*.34, h*.48)
    mascot = _scaled_mascot(app, size)
    canvas.create_oval(w*.26, h*.80, w*.55, h*.85, fill="#d9cbb4", outline="", tags="scene")
    state = getattr(app, "current_state", "stopped")
    moving = state if state in {"main_auto", "ninja_running"} else None
    bob = getattr(app, "animation_offset", 0) if moving else 0
    canvas.create_image(w*.39+dx*.2, h*.67+dy*.2+bob, image=mascot, tags=("scene", "mascot"))
    canvas.tag_bind("mascot", "<Button-1>", lambda event: _show_task_info(app))
    # Floating task badge reflects only controller-backed state.
    state = getattr(app, "current_state", "stopped")
    dot = _state_color(state)
    bx, by = w*.61, h*.39
    _rounded(canvas, bx, by, w*.31, 48, "#ffffff", "#e8e5dc", 14, tags=("scene",))
    canvas.create_oval(bx+12, by+16, bx+24, by+28, fill=dot, outline="", tags="scene")
    canvas.create_text(bx+33, by+22, text=app.state_text.get(), anchor="w", fill=COLORS["ink"],
                       font=(FONT, 10, "bold"), tags="scene")
    canvas.create_text(bx+12, by+38, text="自動化任務代表 · 實際控制器狀態", anchor="w", fill=COLORS["muted"],
                       font=(FONT, 8), tags="scene")
    canvas.create_text(w*.5, h*.92, text="SHINCHAN GAME ROOM   /   LOCAL CONTROL", fill="#a1aa9f",
                       font=(FONT, 8, "bold"), tags="scene")
    app._mascot_size = size


def _draw_station_tags(app, canvas, width, height):
    from share_app import STATE_LABELS

    positions = {
        "chrome.exe": (.12, .36),
        "brave.exe": (.50, .06),
        "firefox.exe": (.43, .69),
        "msedge.exe": (.86, .42),
    }
    card_width = min(168, max(132, width * .23))
    card_height = 45
    for key, definition in SUPPORTED_BROWSERS.items():
        px, py = positions[key]
        x = max(7, min(width-card_width-7, width*px-card_width/2))
        y = max(7, min(height-card_height-7, height*py))
        snapshot = app.current_browser_snapshots.get(key)
        if snapshot:
            raw_state = snapshot.get("state", "wait")
            state_label = (STATE_LABELS.get(raw_state, raw_state) if app.run_active else "已停止")
            clicks = int(snapshot.get("clicks", 0) or 0)
            dot_color = _state_color(raw_state if app.run_active else "stopped")
        elif app.run_active:
            raw_state, state_label, clicks = "waiting_chrome", "等待遊戲視窗", 0
            dot_color = _state_color(raw_state)
        else:
            raw_state = "stopped" if app.controller is not None else "ready"
            state_label = "已停止" if app.controller is not None else "尚未開始"
            clicks = 0
            dot_color = _state_color(raw_state)
        tag = f"station-{key}"
        _rounded(canvas, x, y, card_width, card_height, "#fffdf7", "#ded8cd", 12, tags=("scene", tag))
        canvas.create_oval(x+9, y+10, x+18, y+19, fill=dot_color, outline="", tags=("scene", tag))
        canvas.create_text(x+24, y+14, text=definition["display_name"], anchor="w",
                           fill=COLORS["ink"], font=(FONT, 9, "bold"), tags=("scene", tag))
        app.station_counter_text_ids[key] = canvas.create_text(
            x+9, y+33, text=f"{state_label[:18]}　·　{clicks} 次",
            anchor="w", fill=COLORS["muted"], font=(FONT, 8), tags=("scene", tag))
        canvas.tag_bind(tag, "<Button-1>", lambda event, browser=key: _show_browser_info(app, browser))
        canvas.tag_bind(tag, "<Enter>", lambda event: canvas.configure(cursor="hand2"))
        canvas.tag_bind(tag, "<Leave>", lambda event: canvas.configure(cursor=""))


def _scaled_mascot(app, size):
    if getattr(app, "_mascot_size", None) == size and getattr(app, "mascot_photo", None):
        return app.mascot_photo
    path = Path(__file__).parent / "assets" / "貓米圖.png"
    from PIL import Image, ImageTk
    with Image.open(path) as image:
        mascot = image.convert("RGBA")
    mascot.thumbnail((int(size), int(size)), Image.Resampling.LANCZOS)
    app.mascot_photo = ImageTk.PhotoImage(mascot, master=app.root)
    app._mascot_size = size
    return app.mascot_photo


def _parallax(app, event):
    canvas = app.scene_canvas
    w, h = canvas.winfo_width(), canvas.winfo_height()
    dx = max(-7, min(7, (event.x - w/2) / max(1, w) * 14))
    dy = max(-5, min(5, (event.y - h/2) / max(1, h) * 10))
    if getattr(app, "room_image_id", None):
        canvas.coords(app.room_image_id, w/2 + dx, h/2 + dy)
        return
    _draw_scene(app, w, h, dx, dy)


def _animate_scene(app):
    if not app.root.winfo_exists():
        return
    app.animation_offset = -2 if getattr(app, "animation_offset", 0) == 0 else 0
    if getattr(app, "current_state", "stopped") in {"main_auto", "ninja_running"}:
        if getattr(app, "room_image_id", None):
            center_x, center_y = app.room_center
            app.scene_canvas.coords(app.room_image_id, center_x, center_y + app.animation_offset)
        else:
            _draw_scene(app, app.scene_canvas.winfo_width(), app.scene_canvas.winfo_height())
    app.root.after(650, lambda: _animate_scene(app))


def _show_task_info(app):
    from tkinter import messagebox
    messagebox.showinfo("自動化任務狀態", f"{app.state_text.get()}\n\n{app.detail_text.get()}", parent=app.root)


def _show_browser_info(app, browser):
    from tkinter import messagebox
    name = SUPPORTED_BROWSERS[browser]["display_name"]
    entry = app.current_browser_snapshots.get(browser)
    if entry:
        from share_app import STATE_LABELS
        state = (STATE_LABELS.get(entry.get("state", "wait"), entry.get("state", "wait"))
                 if app.run_active else "已停止")
        clicks = entry.get("clicks", 0)
    else:
        state = "等待遊戲視窗" if app.run_active else ("已停止" if app.controller else "尚未開始")
        clicks = 0
    messagebox.showinfo("瀏覽器工作站", f"{name}\n狀態：{state}\n操作次數：{clicks}", parent=app.root)


def _toggle_pause(app):
    controller = app.controller
    if controller is None or not app.run_active:
        return
    if controller.pause_event.is_set():
        if hasattr(controller, "resume"):
            controller.resume()
        else:
            return
    else:
        if hasattr(controller, "pause_all"):
            controller.pause_all("已由控制室按 F8 暫停")
        else:
            controller.pause_event.set()
    _refresh_status(app, controller.snapshot())


def _refresh_status(app, snapshot):
    browsers = snapshot.get("browsers", {}) if snapshot else {}
    app.current_browser_snapshots = browsers
    active_count = 0
    click_total = snapshot.get("clicks", 0) if snapshot else 0
    app.total_clicks_text.set(f"{click_total} 次")
    for key, (value, counter) in getattr(app, "browser_rows", {}).items():
        entry = browsers.get(key)
        raw = entry.get("state", "wait") if entry else ("waiting_chrome" if app.run_active else "stopped")
        if not app.run_active:
            label = "已停止" if snapshot else "尚未開始"
            count = entry.get("clicks", 0) if entry else 0
        else:
            from share_app import STATE_LABELS
            label = STATE_LABELS.get(raw, raw)
            count = entry.get("clicks", 0) if entry else 0
        value.set(label)
        counter.set(f"{count} 次")
        if app.run_active and raw not in {"stopped", "wait", "waiting_chrome", "ready"}:
            active_count += 1
        row_data = getattr(app, "browser_row_frames", {}).get(key)
        if row_data:
            row, normal_color, children = row_data
            if raw == "error":
                row_color = "#ffe3e9"
            elif raw == "paused":
                row_color = "#fff4cf"
            elif app.run_active and raw not in {"stopped", "wait", "waiting_chrome", "ready"}:
                row_color = "#e4f5e8"
            elif app.run_active:
                row_color = "#fff5d9"
            else:
                row_color = "#f4eff0"
            row.configure(bg=row_color)
            for child in children:
                child.configure(bg=row_color)
    app.active_browsers_text.set(f"{active_count} / {len(app.browser_rows)}")
    app.browser_text.set("\n".join(f"{SUPPORTED_BROWSERS[key]['display_name']}：{value.get()}（{counter.get()}）"
                                    for key, (value, counter) in getattr(app, "browser_rows", {}).items()))
    state = "stopping" if app.run_active and app.stop_requested.is_set() else str(snapshot.get("state") or ("starting" if app.run_active else "stopped"))
    app.current_state = state
    if snapshot and snapshot.get("detail") and app.run_active:
        app.detail_text.set(str(snapshot["detail"]))
    elif not app.run_active and not app.last_error:
        app.detail_text.set("先開啟遊戲，按開始後 3 秒內切回遊戲視窗。")
    if hasattr(app, "status_dot"):
        color = _state_color(state)
        app.status_dot.configure(fg=color)
        app.status_frame.configure(fg=color) if hasattr(app, "status_frame") else None

    if hasattr(app, "task_text"):
        app.task_text.set(app.detail_text.get()[:34] + ("…" if len(app.detail_text.get()) > 34 else ""))
    if app.run_active and app.started_at:
        import time
        elapsed = int(time.monotonic() - app.started_at)
        app.elapsed_text.set(f"{elapsed//3600:02d}:{(elapsed//60)%60:02d}:{elapsed%60:02d}")
    elif hasattr(app, "elapsed_text") and not app.run_active:
        app.elapsed_text.set("00:00:00")
    if hasattr(app, "start_button"):
        app.start_button.configure(state="disabled" if app.run_active and not (app.controller and app.controller.pause_event.is_set()) else "normal")
        app.stop_button.configure(text="正在停止…" if app.run_active and app.stop_requested.is_set() else "■  停止", state="normal" if app.run_active else "disabled")
        if hasattr(app, "pause_button"):
            paused = bool(app.controller and app.controller.pause_event.is_set())
            app.pause_button.configure(text="▶  繼續" if paused else "Ⅱ  暫停",
                                       state="normal" if app.run_active else "disabled")


def render_browsers(app, snapshot):
    _refresh_status(app, snapshot)


def _refresh_station_counters(app):
    for browser, item_id in getattr(app, "station_counter_text_ids", {}).items():
        row = app.browser_rows.get(browser)
        if row:
            state, counter = row
            app.scene_canvas.itemconfigure(item_id, text=f"{state.get()[:18]}　·　{counter.get()}")


def render_dashboard(app, snapshot):
    _refresh_status(app, snapshot)
    events = _read_recent_events(app.log_file)
    signature = tuple(events)
    if signature != app._last_log_signature:
        _set_log_text(app, events)
        app._last_log_signature = signature


def _read_recent_events(path):
    if not path.exists():
        return ["尚無執行紀錄；開始自動玩後會顯示控制器實際紀錄。"]
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-80:]
    except OSError as error:
        return [f"無法讀取紀錄：{error}"]
    labels = []
    for line in lines:
        try:
            item = json.loads(line)
            raw_time = str(item.get("time", ""))
            time_part = raw_time[11:19] if len(raw_time) >= 19 else ""
            event = item.get("event", "controller_update")
            browser = item.get("browser")
            messages = {
                "task_started": "自動化任務開始",
                "task_finished": "自動化任務結束",
                "status_changed": f"狀態：{item.get('state', '')} · {item.get('detail', '')}",
                "input_sent": f"已操作：{item.get('state', '')}",
                "error": f"系統錯誤：{item.get('message', '')}",
            }
            detail = messages.get(event) or item.get("detail") or item.get("message") or item.get("state") or event.replace("_", " ")
            labels.append(f"{time_part}  {browser + ' · ' if browser else ''}{detail}")
        except (json.JSONDecodeError, TypeError):
            continue
    return labels[-3:] or ["目前紀錄檔尚無事件。"]


def _set_log_text(app, lines):
    widget = getattr(app, "log_text", None)
    if widget is None or not widget.winfo_exists():
        return
    widget.configure(state="normal")
    widget.delete("1.0", "end")
    widget.insert("end", "\n".join(lines))
    widget.configure(state="disabled")


def _toggle_logs(app):
    app.log_expanded = not app.log_expanded
    app.log_text.configure(height=9 if app.log_expanded else 3)
    app.log_toggle.configure(text="收合紀錄　⌃" if app.log_expanded else "展開紀錄　⌄")
