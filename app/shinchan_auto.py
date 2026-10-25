import argparse
import ctypes
from ctypes import wintypes
import json
import math
import msvcrt
import os
from pathlib import Path
import statistics
import time
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import datetime

import numpy as np
from PIL import Image, ImageDraw


USER32 = ctypes.WinDLL("user32", use_last_error=True)
GDI32 = ctypes.WinDLL("gdi32", use_last_error=True)

PW_RENDERFULLCONTENT = 0x00000002
DIB_RGB_COLORS = 0
BI_RGB = 0
VK_ESCAPE = 0x1B
VK_F8 = 0x77
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class RGBQUAD(ctypes.Structure):
    _fields_ = [
        ("rgbBlue", ctypes.c_byte),
        ("rgbGreen", ctypes.c_byte),
        ("rgbRed", ctypes.c_byte),
        ("rgbReserved", ctypes.c_byte),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", RGBQUAD * 1),
    ]


EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

USER32.EnumWindows.argtypes = [EnumWindowsProc, wintypes.LPARAM]
USER32.EnumWindows.restype = wintypes.BOOL
USER32.IsWindowVisible.argtypes = [wintypes.HWND]
USER32.IsWindowVisible.restype = wintypes.BOOL
USER32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
USER32.GetWindowTextW.restype = ctypes.c_int
USER32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
USER32.GetWindowRect.restype = wintypes.BOOL
USER32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
USER32.PrintWindow.restype = wintypes.BOOL
USER32.GetWindowDC.argtypes = [wintypes.HWND]
USER32.GetWindowDC.restype = wintypes.HDC
USER32.GetDC.argtypes = [wintypes.HWND]
USER32.GetDC.restype = wintypes.HDC
USER32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
USER32.ReleaseDC.restype = ctypes.c_int
USER32.SetForegroundWindow.argtypes = [wintypes.HWND]
USER32.SetForegroundWindow.restype = wintypes.BOOL
USER32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
USER32.SetCursorPos.restype = wintypes.BOOL
USER32.GetAsyncKeyState.argtypes = [ctypes.c_int]
USER32.GetAsyncKeyState.restype = ctypes.c_short
USER32.mouse_event.argtypes = [
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
]

GDI32.CreateCompatibleDC.argtypes = [wintypes.HDC]
GDI32.CreateCompatibleDC.restype = wintypes.HDC
GDI32.CreateDIBSection.argtypes = [
    wintypes.HDC,
    ctypes.POINTER(BITMAPINFO),
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_void_p),
    wintypes.HANDLE,
    wintypes.DWORD,
]
GDI32.CreateDIBSection.restype = wintypes.HBITMAP
GDI32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
GDI32.SelectObject.restype = wintypes.HGDIOBJ
GDI32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
GDI32.DeleteObject.restype = wintypes.BOOL
GDI32.DeleteDC.argtypes = [wintypes.HDC]
GDI32.DeleteDC.restype = wintypes.BOOL
GDI32.BitBlt.argtypes = [
    wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HDC,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.DWORD,
]
GDI32.BitBlt.restype = wintypes.BOOL


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


@dataclass
class Bounds:
    left: int
    right: int

    @property
    def width(self) -> int:
        return self.right - self.left


@dataclass
class Detection:
    state: str
    confidence: float = 0.0
    actions: tuple = ()
    reason: str = ""
    rois: tuple = ()
    meta: dict = None


class TimingStats:
    def __init__(self):
        self.values = defaultdict(list)
        self.slow_loops = []

    def add(self, **kwargs):
        for key, value in kwargs.items():
            self.values[key].append(float(value))

    def percentile(self, key, pct):
        vals = sorted(self.values.get(key, []))
        if not vals:
            return 0.0
        idx = min(len(vals) - 1, max(0, math.ceil((pct / 100.0) * len(vals)) - 1))
        return vals[idx]

    def summary(self):
        out = {}
        for key, vals in self.values.items():
            if not vals:
                continue
            out[key] = {
                "avg": statistics.fmean(vals),
                "max": max(vals),
                "p50": self.percentile(key, 50),
                "p95": self.percentile(key, 95),
            }
        return out


class ShinchanBot:
    def __init__(self, args):
        self.args = args
        self.mode = args.mode
        self.idle_ms = args.idle_ms
        self.active_ms = args.active_ms
        self.loop_budget_ms = args.loop_budget_ms
        self.window = None
        self.esc_since = None
        self.f8_was_down = False
        self.stop_after_action = False
        self.state_counts = Counter()
        self.click_count = 0
        self.payment_blocks = 0
        self.whitelist_rejects = 0
        self.planned_counts = Counter()
        self.free_reward_candidates = []
        self.candidate_hashes = {}
        self.candidate_count = 0
        self.rejected_count = 0
        self.safe_mode = bool(args.safe_mode)
        self.safe_mode_reasons = []
        self.unknown_hashes = set()
        self.unknown_count = 0
        self.timing = TimingStats()
        self.last_state = None
        self.state_streak = 0
        self.cooldown_until = 0.0
        self.last_action_key = None
        self.last_action_at = 0.0
        self.current_soft_payment_warning = None
        self.prank_no_candidate_last = 0.0
        self.prank_click_cooldown_until = 0.0
        self.last_prank_click_at = 0.0
        self.last_prank_click_coord = None
        self.last_prank_click_frame_hash = None
        self.prank_clicked_areas = []
        self.last_auto_long_press_at = 0.0
        self.last_auto_check_at = 0.0
        self.auto_go_confirm_count = 0
        self.commander_last_rect = None
        self.commander_rect_streak = 0
        self.commander_expected_rect = None
        self.log_dir = Path(args.log_dir)
        self.unknown_dir = self.log_dir / "unknown_frames"
        self.candidate_dir = Path(args.candidate_dir)
        self.unknown_dir.mkdir(parents=True, exist_ok=True)
        self.candidate_dir.mkdir(parents=True, exist_ok=True)
        self.jsonl_path = self.log_dir / "shinchan_auto.jsonl"
        self.blind_box_template_dir = self.log_dir / "manual_samples" / "blind_box_true"
        self.blind_box_templates = self.load_blind_box_templates()
        self.loaded_templates = {}

    def log(self, event):
        event = {"ts": datetime.now().isoformat(timespec="milliseconds"), **event}
        with self.jsonl_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")

    def find_window(self):
        matches = []

        @EnumWindowsProc
        def callback(hwnd, _):
            if not USER32.IsWindowVisible(hwnd):
                return True
            buf = ctypes.create_unicode_buffer(512)
            USER32.GetWindowTextW(hwnd, buf, 512)
            title = buf.value
            if not title:
                return True
            lowered = title.lower()
            if "g123" not in lowered and "shinchan" not in lowered and "h5.g123.jp" not in lowered:
                return True
            rect = RECT()
            if not USER32.GetWindowRect(hwnd, ctypes.byref(rect)):
                return True
            matches.append(
                WindowInfo(
                    hwnd=int(hwnd),
                    title=title,
                    left=rect.left,
                    top=rect.top,
                    right=rect.right,
                    bottom=rect.bottom,
                )
            )
            return True

        USER32.EnumWindows(callback, 0)
        if not matches:
            return None
        matches.sort(key=lambda w: ("google chrome" in (w.title or "").lower(), w.width * w.height), reverse=True)
        return matches[0]

    def update_window_rect(self):
        if not self.window:
            self.window = self.find_window()
            return self.window
        rect = RECT()
        if not USER32.GetWindowRect(self.window.hwnd, ctypes.byref(rect)):
            self.window = self.find_window()
            return self.window
        self.window.left = rect.left
        self.window.top = rect.top
        self.window.right = rect.right
        self.window.bottom = rect.bottom
        return self.window

    def commander_window_identity_ok(self):
        if not self.window:
            return False
        buf = ctypes.create_unicode_buffer(512)
        USER32.GetWindowTextW(self.window.hwnd, buf, 512)
        title = buf.value
        self.window.title = title
        lowered = title.lower()
        return any(token in lowered for token in ("g123", "shinchan", "h5.g123.jp"))

    def commander_window_rect(self):
        if not self.window:
            return None
        return (
            int(self.window.hwnd),
            int(self.window.left),
            int(self.window.top),
            int(self.window.right),
            int(self.window.bottom),
        )

    def window_size_ok(self):
        w, h = self.window.width, self.window.height
        return self.args.min_width <= w <= self.args.max_width and self.args.min_height <= h <= self.args.max_height

    def get_dpi(self):
        try:
            return int(USER32.GetDpiForWindow(self.window.hwnd))
        except Exception:
            return 96

    def calibrate_startup(self):
        reasons = []
        title = (self.window.title or "").lower()
        if "g123" not in title and "shinchan" not in title and "h5.g123.jp" not in title:
            reasons.append("title does not contain G123/shinchan/h5.g123.jp")
        if not self.window_size_ok():
            reasons.append(f"window size {self.window.width}x{self.window.height} outside allowed range")
        if self.args.expected_width and abs(self.window.width - self.args.expected_width) > 8:
            reasons.append(f"width {self.window.width} != expected {self.args.expected_width}")
        if self.args.expected_height and abs(self.window.height - self.args.expected_height) > 8:
            reasons.append(f"height {self.window.height} != expected {self.args.expected_height}")
        dpi = self.get_dpi()
        if dpi not in (96, 120, 144):
            reasons.append(f"unexpected dpi {dpi}")
        try:
            img = self.capture_window()
            bounds = self.get_game_bounds(img)
            if bounds.width < 420 or bounds.width > 540 or bounds.left < 0 or bounds.right > img.shape[1]:
                reasons.append(f"game bounds look wrong left={bounds.left} right={bounds.right} width={bounds.width}")
        except Exception as exc:
            reasons.append(f"startup capture failed: {exc}")
        if reasons:
            self.safe_mode = True
            self.safe_mode_reasons.extend(reasons)
            self.log({"event": "safe_mode_entered", "reasons": reasons, "window": {"title": self.window.title, "width": self.window.width, "height": self.window.height, "dpi": dpi}})
        return reasons

    def capture_window(self):
        win = self.window
        w, h = win.width, win.height
        hdc_window = USER32.GetWindowDC(win.hwnd)
        if not hdc_window:
            raise RuntimeError("GetWindowDC failed")
        hdc_mem = GDI32.CreateCompatibleDC(hdc_window)
        if not hdc_mem:
            USER32.ReleaseDC(win.hwnd, hdc_window)
            raise RuntimeError("CreateCompatibleDC failed")

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB
        bits = ctypes.c_void_p()
        hbmp = GDI32.CreateDIBSection(hdc_window, ctypes.byref(bmi), DIB_RGB_COLORS, ctypes.byref(bits), None, 0)
        if not hbmp:
            GDI32.DeleteDC(hdc_mem)
            USER32.ReleaseDC(win.hwnd, hdc_window)
            raise RuntimeError("CreateDIBSection failed")

        old_obj = GDI32.SelectObject(hdc_mem, hbmp)
        ok = USER32.PrintWindow(win.hwnd, hdc_mem, PW_RENDERFULLCONTENT)
        if not ok:
            screen_dc = USER32.GetDC(0)
            GDI32.BitBlt(hdc_mem, 0, 0, w, h, screen_dc, win.left, win.top, 0x00CC0020)
            USER32.ReleaseDC(0, screen_dc)

        buf_type = ctypes.c_ubyte * (w * h * 4)
        buf = buf_type.from_address(bits.value)
        bgra = np.ctypeslib.as_array(buf).reshape((h, w, 4)).copy()
        rgb = bgra[:, :, :3][:, :, ::-1]

        if old_obj:
            GDI32.SelectObject(hdc_mem, old_obj)
        GDI32.DeleteObject(hbmp)
        GDI32.DeleteDC(hdc_mem)
        USER32.ReleaseDC(win.hwnd, hdc_window)
        return rgb

    def stop_requested(self):
        down = bool(USER32.GetAsyncKeyState(VK_ESCAPE) & 0x8000)
        now = time.perf_counter()
        if down:
            if self.esc_since is None:
                self.esc_since = now
            return (now - self.esc_since) >= 2.0
        self.esc_since = None
        return False

    def commander_game_bounds(self, img):
        """Use the detected game column, with a centered 482px fallback.

        The notebook-paper background can occasionally look like the right edge
        of the game.  A wildly off-centre result is therefore rejected before
        any live click is allowed.
        """
        h, w = img.shape[:2]
        bounds = self.get_game_bounds(img)
        center = (bounds.left + bounds.right) / 2.0
        if bounds.width < 440 or bounds.width > 520 or abs(center - w / 2.0) > w * 0.08:
            width = min(482, max(440, w - 20))
            left = max(0, int((w - width) / 2))
            bounds = Bounds(left, min(w, left + width))
        return bounds

    def commander_ratio(self, img, bounds, rel_rect, kind):
        h = img.shape[0]
        x1, y1, x2, y2 = rel_rect
        rect = (
            bounds.left + bounds.width * x1,
            h * y1,
            bounds.left + bounds.width * x2,
            h * y2,
        )
        return self.ratio(img, rect, kind)

    def commander_detect(self, img):
        """Conservative scene dispatcher for the persistent live controller."""
        h = img.shape[0]
        bounds = self.commander_game_bounds(img)
        rr = lambda rect, kind: self.commander_ratio(img, bounds, rect, kind)

        bottom_blue = rr((0.50, 0.84, 0.96, 0.99), "bluebutton")
        bottom_orange = rr((0.04, 0.84, 0.50, 0.99), "orange")
        lower_white = rr((0.04, 0.66, 0.96, 0.99), "white")
        middle_blue = rr((0.10, 0.20, 0.90, 0.70), "bluebutton")
        middle_beige = rr((0.06, 0.20, 0.94, 0.54), "beige")
        middle_white = rr((0.03, 0.34, 0.97, 0.91), "white")
        right_list_blue = rr((0.75, 0.42, 0.95, 0.86), "bluebutton")
        dark_top = rr((0.03, 0.22, 0.97, 0.34), "dark")
        bottom_dark = rr((0.35, 0.88, 0.65, 0.995), "dark")
        # The collection mini-game uses a purple circular centre button
        # instead of the brown die control.  Keep this ROI narrow so purple
        # decorations elsewhere cannot trigger a click.
        bottom_purple = rr((0.34, 0.78, 0.66, 0.98), "purple")
        pink_boxes = rr((0.02, 0.52, 0.98, 0.99), "pink")
        main_bottom_blue = rr((0.23, 0.90, 0.89, 0.995), "mainblue")
        main_auto_gold = rr((0.31, 0.82, 0.69, 0.995), "orange")
        side_red = rr((0.02, 0.24, 0.22, 0.90), "red")
        side_blue = rr((0.02, 0.24, 0.22, 0.90), "bluebutton")
        side_orange = rr((0.78, 0.22, 0.99, 0.90), "orange")
        central_button_red = rr((0.28, 0.76, 0.72, 0.95), "red")
        has_main_hud = (main_bottom_blue > 0.05 and main_auto_gold > 0.03) or (side_red + side_blue + side_orange) > 0.055

        # Profile card: large beige clipboard over a dark overlay, with a single
        # round close control at the very bottom centre.
        if middle_beige > 0.45 and bottom_dark > 0.45 and bottom_blue < 0.04:
            x = int(bounds.left + bounds.width * 0.50)
            y = int(h * 0.952)
            return Detection(
                "profile_popup",
                confidence=min(1.0, middle_beige + bottom_dark),
                actions=(("click", x, y, "profile_close"),),
                reason="beige profile card with bottom close control",
                rois=(("profile_close", x - 36, y - 36, x + 36, y + 36),),
            )

        # Target-switch list: never touch a player, blue switch icon or bottom
        # action buttons.  Close it only with the round X at bottom centre.
        if middle_white > 0.40 and right_list_blue > 0.04 and dark_top > 0.70:
            x = int(bounds.left + bounds.width * 0.50)
            y = int(h * 0.955)
            return Detection(
                "target_switch_popup",
                confidence=min(1.0, middle_white + right_list_blue),
                actions=(("click", x, y, "target_switch_close"),),
                reason="white target list with blue switch icons and dark backdrop",
                rois=(("target_switch_close", x - 38, y - 38, x + 38, y + 38),),
            )

        # Activity/tutorial pages use the same darkened game background but
        # expose a single blue "下一頁" button at the bottom.  Advance it
        # before resuming normal GO/AUTO or task detection.
        if middle_white > 0.46 and bottom_blue > 0.16 and dark_top > 0.55:
            x = int(bounds.left + bounds.width * 0.50)
            y = int(h * 0.94)
            return Detection(
                "activity_next_page",
                confidence=min(1.0, middle_white + bottom_blue),
                actions=(("click", x, y, "activity_next_page"),),
                reason="activity/tutorial page with blue next-page button",
                rois=(("activity_next_page", x - int(bounds.width * .28), y - 42,
                       x + int(bounds.width * .28), y + 20),),
            )

        # Reward pages are accepted only when the orange-left / blue-right pair
        # and the white reward sheet are present together.
        reward_pair = bottom_blue > 0.12 and bottom_orange > 0.10 and lower_white > 0.22
        if reward_pair and middle_blue > 0.105 and middle_beige < 0.18:
            x = int(bounds.left + bounds.width * 0.025)
            y = int(h * 0.52)
            return Detection(
                "facebook_overlay",
                confidence=min(1.0, bottom_blue + bottom_orange + middle_blue),
                actions=(("click", x, y, "facebook_safe_blank"),),
                reason="reward buttons visible below Facebook binding overlay",
                rois=(("safe_blank", bounds.left, int(h * 0.34), bounds.left + 32, int(h * 0.72)),),
            )
        if reward_pair:
            claim_rect = (
                int(bounds.left + bounds.width * 0.50),
                int(h * 0.84),
                int(bounds.left + bounds.width * 0.96),
                int(h * 0.99),
            )
            blue = self.center_of_color(img, claim_rect, "bluebutton", 80)
            if blue:
                x, y = int(blue[0]), int(blue[1])
                return Detection(
                    "reward_claim",
                    confidence=min(1.0, bottom_blue + bottom_orange + lower_white),
                    actions=(("click", x, y, "blue_claim"),),
                    reason="paired orange share and blue claim buttons",
                    rois=(("blue_claim", *claim_rect),),
                )

        # Click only one freshly detected blind box per frame.  The caller
        # verifies that this box changed before allowing another click.
        if pink_boxes > 0.16 and bottom_blue < 0.05:
            matches = self.visual_blind_box_matches(img, bounds)
            safe_matches = [m for m in matches if int(h * 0.54) <= m["y"] <= int(h * 0.975)]
            actions = tuple(("click", m["x"], m["y"], "blind_box") for m in safe_matches[:1])
            return Detection(
                "blind_box",
                confidence=min(1.0, pink_boxes + 0.45),
                actions=actions,
                reason=f"pink blind boxes ratio={pink_boxes:.3f}",
                rois=(("box_area", bounds.left + 10, int(h * 0.54), bounds.right - 10, int(h * 0.98)),),
            )

        # Jail screen has the blue lower panel plus a dark/brown die control;
        # the normal GO button is much redder and has less dark content.
        if bottom_blue > 0.35 and bottom_dark > 0.07 and bottom_orange < 0.055 and lower_white < 0.12:
            x = int(bounds.left + bounds.width * 0.50)
            y = int(h * 0.85)
            return Detection(
                "jail_dice",
                confidence=min(1.0, bottom_blue + bottom_dark),
                actions=(("click", x, y, "jail_die"),),
                reason="blue jail panel with dark central die",
                rois=(("jail_die", x - 70, y - 70, x + 70, y + 70),),
            )

        if bottom_purple > 0.10 and bottom_blue < 0.12 and not has_main_hud:
            x = int(bounds.left + bounds.width * 0.50)
            y = int(h * 0.87)
            return Detection(
                "jail_dice",
                confidence=min(1.0, bottom_purple + 0.35),
                actions=(("click", x, y, "jail_die"),),
                reason="purple collection control detected",
                rois=(("purple_control", x - 78, y - 78, x + 78, y + 78),),
            )

        yellow_candidates, yellow_roi = self.yellow_ring_candidates(img, bounds)
        valid_rings = [c for c in yellow_candidates if not c.get("blocked_roi") and not c.get("blocked_clicked_area")]
        if valid_rings and not has_main_hud:
            actions = tuple(("click", c["x"], c["y"], "yellow_ring") for c in valid_rings[:4])
            return Detection(
                "prank_building",
                confidence=max(c["confidence"] for c in valid_rings),
                actions=actions,
                reason=f"valid yellow rings={len(valid_rings)}",
                rois=(("yellow_ring_area", *yellow_roi),),
            )

        auto_state, auto_roi, center, metrics = self.detect_auto_button_state(img, bounds)
        if has_main_hud and central_button_red > 0.11:
            auto_state = "GO"
            metrics = {**metrics, "commander_red_override": central_button_red}
        if has_main_hud and auto_state == "AUTO" and central_button_red < 0.03:
            return Detection("main_auto", confidence=1.0, reason="AUTO confirmed",
                             rois=(("auto_button", *auto_roi),),
                             meta={"auto_state": auto_state, "center": center})
        if has_main_hud and auto_state == "GO":
            return Detection(
                "main_go",
                confidence=1.0,
                reason="GO confirmed",
                rois=(("go_button", *auto_roi),),
                meta={"auto_state": auto_state, "center": center, "metrics": metrics},
            )
        return Detection("wait", reason="no safe commander rule matched")

    def commander_action_blacklisted(self, detection, action):
        _, x, y, label = action
        label = label.lower()
        if any(token in label for token in ("share", "bind", "paid", "shop", "gift", "x1", "x2")):
            return True
        bounds = self.current_bounds
        h = self.current_shape[0]
        # Permanent orange-share exclusion, but only on reward-style screens.
        if detection.state in {"reward_claim", "facebook_overlay"}:
            if bounds.left <= x <= bounds.left + int(bounds.width * 0.50) and y >= int(h * 0.84):
                return True
        # Never allow ordinary actions on the right activity/payment rail.
        if x >= bounds.right - 105 and int(h * 0.20) <= y <= int(h * 0.95):
            if detection.state != "blind_box":
                return True
        return False

    def commander_click_actions(self, detection):
        done = 0
        for action in detection.actions:
            if self.stop_requested() or self.commander_action_blacklisted(detection, action):
                continue
            self.update_window_rect()
            if self.commander_window_rect() != self.commander_expected_rect:
                self.log({
                    "event": "commander_action_blocked",
                    "state": detection.state,
                    "blocked_reason": "window_moved_before_click",
                    "expected_rect": self.commander_expected_rect,
                    "actual_rect": self.commander_window_rect(),
                })
                self.commander_rect_streak = 0
                break
            self.perform_click(action, detection)
            done += 1
            if detection.state == "prank_building":
                self.prank_clicked_areas.append((int(action[1]), int(action[2])))
            time.sleep(0.045)
        return done

    def blind_box_visual_changed(self, before_img, after_img, action):
        """Return whether the clicked blind-box body changed substantially."""
        _, x, y, _ = action
        radius = 55
        before = self.crop(before_img, x - radius, y - radius, x + radius, y + radius)
        after = self.crop(after_img, x - radius, y - radius, x + radius, y + radius)
        if before.size == 0 or before.shape != after.shape:
            return False, {"reason": "target_patch_unavailable"}

        delta = np.abs(before.astype(np.int16) - after.astype(np.int16))
        mean_delta = float(delta.mean())
        changed_pixel_ratio = float(np.any(delta >= 18, axis=2).mean())
        before_pink = float(self.color_mask(before, "pink").mean())
        after_pink = float(self.color_mask(after, "pink").mean())
        pink_drop = max(0.0, before_pink - after_pink)
        changed = (
            (mean_delta >= 8.0 and changed_pixel_ratio >= 0.08)
            or pink_drop >= 0.08
        )
        return changed, {
            "reason": "target_changed" if changed else "target_unchanged",
            "mean_delta": round(mean_delta, 3),
            "changed_pixel_ratio": round(changed_pixel_ratio, 4),
            "before_pink_ratio": round(before_pink, 4),
            "after_pink_ratio": round(after_pink, 4),
            "pink_drop": round(pink_drop, 4),
        }

    def commander_long_press_go(self, detection):
        center = (detection.meta or {}).get("center")
        if not center:
            return False
        now = time.perf_counter()
        if now - self.last_auto_long_press_at < 10.0:
            return False
        self.update_window_rect()
        if self.commander_window_rect() != self.commander_expected_rect:
            self.commander_rect_streak = 0
            return False
        x, y = map(int, center)
        USER32.SetForegroundWindow(self.window.hwnd)
        USER32.SetCursorPos(self.window.left + x, self.window.top + y)
        time.sleep(0.03)
        USER32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, None)
        started = time.perf_counter()
        while time.perf_counter() - started < 2.0:
            if self.stop_requested():
                USER32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, None)
                return False
            time.sleep(0.05)
        USER32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, None)
        self.last_auto_long_press_at = time.perf_counter()
        self.click_count += 1
        self.log({"event": "commander_go_long_press", "x": x, "y": y, "duration_ms": 2000})
        return True

    def write_commander_status(self, state, detail=""):
        path = self.log_dir / "commander_status.json"
        tmp = path.with_suffix(".tmp")
        payload = {
            "pid": os.getpid(),
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "state": state,
            "detail": detail,
            "clicks": self.click_count,
            "running": True,
            "stop_instruction": "Hold ESC for about 2 seconds",
        }
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)

    def run_commander(self):
        self.log_dir.mkdir(parents=True, exist_ok=True)
        lock_path = self.log_dir / "shinchan_commander.lock"
        lock_handle = lock_path.open("a+b")
        lock_handle.seek(0, 2)
        if lock_handle.tell() == 0:
            lock_handle.write(b"0")
            lock_handle.flush()
        lock_handle.seek(0)
        try:
            msvcrt.locking(lock_handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise SystemExit("COMMANDER_ALREADY_RUNNING")

        print("SHINCHAN_COMMANDER_RUNNING: hold ESC for about 2 seconds to stop", flush=True)
        started = time.perf_counter()
        last_status = 0.0
        last_state = None
        state_streak = 0
        last_action_at = 0.0
        blind_box_wait = None
        try:
            while self.args.test_seconds <= 0 or time.perf_counter() - started < self.args.test_seconds:
                if self.stop_requested():
                    print("STOPPED_BY_ESC", flush=True)
                    break
                self.update_window_rect()
                if not self.window:
                    self.window = self.find_window()
                    last_state = None
                    state_streak = 0
                    self.commander_last_rect = None
                    self.commander_rect_streak = 0
                    if time.perf_counter() - last_status >= 1.0:
                        self.write_commander_status("waiting_for_chrome", "No G123/Shinchan Chrome window")
                        last_status = time.perf_counter()
                    time.sleep(0.5)
                    continue
                if not self.commander_window_identity_ok():
                    last_state = None
                    state_streak = 0
                    self.commander_last_rect = None
                    self.commander_rect_streak = 0
                    if time.perf_counter() - last_status >= 1.0:
                        self.write_commander_status("waiting_for_game_tab", "Chrome is not showing the G123/Shinchan tab")
                        last_status = time.perf_counter()
                    time.sleep(0.35)
                    continue
                if not self.window_size_ok():
                    last_state = None
                    state_streak = 0
                    self.commander_last_rect = None
                    self.commander_rect_streak = 0
                    self.write_commander_status("window_size_guard", f"{self.window.width}x{self.window.height}")
                    time.sleep(0.5)
                    continue

                current_rect = self.commander_window_rect()
                if current_rect == self.commander_last_rect:
                    self.commander_rect_streak += 1
                else:
                    self.commander_last_rect = current_rect
                    self.commander_rect_streak = 1
                    last_state = None
                    state_streak = 0
                if self.commander_rect_streak < 3:
                    if time.perf_counter() - last_status >= 1.0:
                        self.write_commander_status("window_stabilizing", f"rect={current_rect}")
                        last_status = time.perf_counter()
                    time.sleep(0.12)
                    continue
                self.commander_expected_rect = current_rect

                loop_started = time.perf_counter()
                img = self.capture_window()
                self.current_img = img
                self.current_bounds = self.commander_game_bounds(img)
                self.current_shape = img.shape
                detection = self.commander_detect(img)
                self.state_counts[detection.state] += 1
                if detection.state in {"main_auto", "main_go", "reward_claim", "facebook_overlay", "blind_box", "jail_dice"}:
                    self.prank_clicked_areas.clear()
                if detection.state == last_state:
                    state_streak += 1
                else:
                    last_state = detection.state
                    state_streak = 1

                if blind_box_wait:
                    confirmed_blind_box_exit_states = {
                        "main_auto",
                        "main_go",
                        "reward_claim",
                        "facebook_overlay",
                        "jail_dice",
                        "profile_popup",
                        "target_switch_popup",
                        "prank_building",
                    }
                    if detection.state in confirmed_blind_box_exit_states:
                        self.log({
                            "event": "blind_box_wait_cleared",
                            "reason": "left_blind_box_scene",
                            "next_state": detection.state,
                        })
                        blind_box_wait = None
                    elif detection.state == "blind_box":
                        recovered, recovery_metrics = self.blind_box_visual_changed(
                            blind_box_wait["before_img"], img, blind_box_wait["action"]
                        )
                        if recovered:
                            self.log({
                                "event": "blind_box_visual_recovered",
                                "action": blind_box_wait["action"],
                                "metrics": recovery_metrics,
                            })
                            blind_box_wait = None

                acted = 0
                now = time.perf_counter()
                if self.mode == "dry-run":
                    acted = 0
                elif detection.state == "main_go":
                    if state_streak >= 3:
                        acted = int(self.commander_long_press_go(detection))
                elif (
                    detection.actions
                    and now - last_action_at >= 0.16
                    and not (detection.state == "blind_box" and blind_box_wait)
                ):
                    before_hash = self.dhash(img)
                    primary_action = detection.actions[0]
                    acted = self.commander_click_actions(detection)
                    if acted:
                        last_action_at = time.perf_counter()
                        time.sleep(0.55 if detection.state == "blind_box" else 0.10)
                        after_img = self.capture_window()
                        verification_metrics = {}
                        if detection.state == "blind_box":
                            changed, verification_metrics = self.blind_box_visual_changed(
                                img, after_img, primary_action
                            )
                            if not changed:
                                blind_box_wait = {
                                    "before_img": img.copy(),
                                    "action": primary_action,
                                }
                        else:
                            changed = self.dhash(after_img) != before_hash
                        self.log({
                            "event": "commander_action_verified",
                            "state": detection.state,
                            "actions": acted,
                            "visual_changed": changed,
                            "visual_metrics": verification_metrics,
                            "waiting_for_visual_change": bool(blind_box_wait),
                            "reason": detection.reason,
                        })

                if time.perf_counter() - last_status >= 1.0:
                    status_detail = detection.reason
                    if detection.state == "blind_box" and blind_box_wait:
                        status_detail = "Blind box unchanged; waiting without clicking"
                    self.write_commander_status(detection.state, status_detail)
                    last_status = time.perf_counter()
                    print(f"state={detection.state} actions={acted} clicks={self.click_count}", flush=True)

                target_ms = self.active_ms if detection.state not in {"main_auto", "wait"} else self.idle_ms
                sleep_s = max(0.0, target_ms / 1000.0 - (time.perf_counter() - loop_started))
                if sleep_s:
                    time.sleep(min(sleep_s, 0.25))
        finally:
            try:
                status_path = self.log_dir / "commander_status.json"
                status_path.write_text(json.dumps({
                    "pid": os.getpid(),
                    "timestamp": datetime.now().isoformat(timespec="seconds"),
                    "state": "stopped",
                    "clicks": self.click_count,
                    "running": False,
                }, ensure_ascii=False, indent=2), encoding="utf-8")
            finally:
                lock_handle.seek(0)
                msvcrt.locking(lock_handle.fileno(), msvcrt.LK_UNLCK, 1)
                lock_handle.close()
        self.print_final_summary()

    def maybe_capture_manual_sample(self, img):
        down = bool(USER32.GetAsyncKeyState(VK_F8) & 0x8000)
        if not down:
            self.f8_was_down = False
            return
        if self.f8_was_down:
            return
        self.f8_was_down = True

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        out_dir = self.log_dir / "manual_samples" / "blind_box_true"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{stamp}_blind_box_true.png"
        Image.fromarray(img).convert("RGB").save(path)
        event_time = datetime.now().isoformat(timespec="milliseconds")
        self.log({
            "event": "manual_sample_capture",
            "manual_sample_capture": True,
            "manual_sample_label": "blind_box_true",
            "source": "F8",
            "saved_path": str(path),
            "timestamp": event_time,
            "window_width": self.window.width,
            "window_height": self.window.height,
        })
        print(f"[MANUAL SAMPLE] blind_box_true saved: {path.name}")

    def get_game_bounds(self, img):
        h, w = img.shape[:2]
        edges = []
        rows = [180, 260, 360, 500, 640]
        for y in rows:
            if y >= h - 20:
                continue
            row = img[y, :, :]
            paper = (
                (row[:, 0] > 222)
                & (row[:, 1] > 212)
                & (row[:, 2] > 182)
                & (np.abs(row[:, 0].astype(np.int16) - row[:, 1].astype(np.int16)) < 38)
                & ((row[:, 0].astype(np.int16) - row[:, 2].astype(np.int16)) < 85)
            )
            run = 0
            for x in range(w - 2, 120, -2):
                if paper[x]:
                    run += 2
                else:
                    if run > 24:
                        edges.append(x)
                        break
                    run = 0
        if edges:
            right = int(max(edges))
        else:
            right = int(min(w - 1, w * 0.93))
        if right < 560:
            right = int(min(w - 1, w * 0.93))
        if w < 850:
            right = int(min(w - 1, w - 54))
        left = int(max(0, right - 482))
        return Bounds(left=left, right=right)

    @staticmethod
    def crop(img, x1, y1, x2, y2):
        h, w = img.shape[:2]
        x1 = max(0, min(w - 1, int(x1)))
        x2 = max(0, min(w, int(x2)))
        y1 = max(0, min(h - 1, int(y1)))
        y2 = max(0, min(h, int(y2)))
        if x2 <= x1 or y2 <= y1:
            return img[0:0, 0:0]
        return img[y1:y2, x1:x2]

    @staticmethod
    def color_mask(region, kind):
        if region.size == 0:
            return np.zeros((0, 0), dtype=bool)
        r = region[:, :, 0].astype(np.int16)
        g = region[:, :, 1].astype(np.int16)
        b = region[:, :, 2].astype(np.int16)
        if kind == "beige":
            return (r > 185) & (g > 160) & (b > 115) & (r > b + 25)
        if kind == "shelf":
            return (b > 55) & (g > 45) & (r < 120)
        if kind == "mainblue":
            return (b > 130) & (g > 115) & (r < 95)
        if kind == "bluebutton":
            return (b > 145) & (g > 115) & (r < 135)
        if kind == "orange":
            return (r > 210) & (g > 80) & (g < 190) & (b < 130)
        if kind == "red":
            return (r > 190) & (g < 100) & (b < 100)
        if kind == "pink":
            return (r > 185) & (g > 65) & (g < 185) & (b > 120) & (b < 230)
        if kind == "purple":
            return (r > 95) & (r < 220) & (b > 105) & (b > g * 1.10) & (r > g * 1.08)
        if kind == "glow":
            return ((r > 235) & (g > 165) & (b < 115)) | ((r > 245) & (g > 225) & (b < 175))
        if kind == "white":
            return (r > 235) & (g > 235) & (b > 235)
        if kind == "dark":
            return (r < 90) & (g < 90) & (b < 90)
        return np.zeros(region.shape[:2], dtype=bool)

    def ratio(self, img, rect, kind):
        region = self.crop(img, *rect)
        if region.size == 0:
            return 0.0
        return float(self.color_mask(region, kind).mean())

    def blind_box_candidate_patches(self, img, bounds):
        h = img.shape[0]
        rect = (bounds.left + 10, int(h * 0.56), bounds.right - 10, int(h * 0.99))
        region = self.crop(img, *rect)
        if region.size == 0:
            return []
        mask = self.color_mask(region[::4, ::4], "pink")
        ys, xs = np.nonzero(mask)
        clusters = []
        for x0, y0 in zip(xs * 4 + rect[0], ys * 4 + rect[1]):
            best = None
            best_dist = 999999
            for cluster in clusters:
                cx = cluster["sum_x"] / cluster["count"]
                cy = cluster["sum_y"] / cluster["count"]
                dist = (x0 - cx) ** 2 + (y0 - cy) ** 2
                if dist < best_dist:
                    best_dist = dist
                    best = cluster
            if best is not None and best_dist < 8100:
                best["sum_x"] += int(x0)
                best["sum_y"] += int(y0)
                best["count"] += 1
                best["min_x"] = min(best["min_x"], int(x0))
                best["max_x"] = max(best["max_x"], int(x0))
                best["min_y"] = min(best["min_y"], int(y0))
                best["max_y"] = max(best["max_y"], int(y0))
            else:
                clusters.append({"sum_x": int(x0), "sum_y": int(y0), "count": 1, "min_x": int(x0), "max_x": int(x0), "min_y": int(y0), "max_y": int(y0)})

        patches = []
        for cluster in clusters:
            if cluster["count"] < 18:
                continue
            cx = int(cluster["sum_x"] / cluster["count"])
            cy = int(cluster["sum_y"] / cluster["count"])
            width = max(90, cluster["max_x"] - cluster["min_x"] + 42)
            height = max(90, cluster["max_y"] - cluster["min_y"] + 42)
            patch = self.crop(img, cx - width // 2, cy - height // 2, cx + width // 2, cy + height // 2)
            if patch.size == 0:
                continue
            gray = np.dot(patch[:, :, :3], [0.299, 0.587, 0.114]).astype(np.uint8)
            sample = np.asarray(Image.fromarray(gray).resize((64, 64), Image.Resampling.BILINEAR), dtype=np.float32)
            sample = (sample - sample.mean()) / (sample.std() + 1e-6)
            patches.append({"x": cx, "y": cy, "patch": sample, "count": cluster["count"]})
        return patches

    def load_blind_box_templates(self):
        templates = []
        sample_dir = getattr(self, "blind_box_template_dir", None)
        if not sample_dir or not sample_dir.exists():
            return templates
        for path in sorted(sample_dir.glob("*.png")):
            try:
                img = np.asarray(Image.open(path).convert("RGB"))
            except Exception:
                continue
            bounds = self.get_game_bounds(img)
            for idx, item in enumerate(self.blind_box_candidate_patches(img, bounds)):
                templates.append({"name": f"{path.name}#{idx}", "patch": item["patch"]})
        return templates

    def match_blind_box_templates(self, img, bounds):
        if not self.blind_box_templates:
            return []
        matches = []
        for item in self.blind_box_candidate_patches(img, bounds):
            best_name = ""
            best_score = -1.0
            for template in self.blind_box_templates:
                score = float((item["patch"] * template["patch"]).mean())
                if score > best_score:
                    best_score = score
                    best_name = template["name"]
            if best_score >= 0.78:
                matches.append({"x": item["x"], "y": item["y"], "score": best_score, "template": best_name})
        deduped = []
        for match in sorted(matches, key=lambda m: m["score"], reverse=True):
            if all((match["x"] - kept["x"]) ** 2 + (match["y"] - kept["y"]) ** 2 > 3600 for kept in deduped):
                deduped.append(match)
        return deduped[:8]

    def visual_blind_box_matches(self, img, bounds):
        matches = []
        for item in self.blind_box_candidate_patches(img, bounds):
            count = int(item.get("count", 0))
            if count < 26:
                continue
            score = min(0.90, 0.62 + count / 220.0)
            matches.append({"x": item["x"], "y": item["y"], "score": score, "template": "visual_pink_box"})
        deduped = []
        for match in sorted(matches, key=lambda m: m["score"], reverse=True):
            if all((match["x"] - kept["x"]) ** 2 + (match["y"] - kept["y"]) ** 2 > 3600 for kept in deduped):
                deduped.append(match)
        return deduped[:8]

    def center_of_color(self, img, rect, kind, min_hits=10):
        region = self.crop(img, *rect)
        if region.size == 0:
            return None
        mask = self.color_mask(region, kind)
        ys, xs = np.nonzero(mask)
        if len(xs) < min_hits:
            return None
        return (int(rect[0] + xs.mean()), int(rect[1] + ys.mean()), int(len(xs)))

    def glow_clusters(self, img, rect):
        region = self.crop(img, *rect)
        if region.size == 0:
            return []
        mask = self.color_mask(region[::5, ::5], "glow")
        ys, xs = np.nonzero(mask)
        clusters = []
        for x0, y0 in zip(xs * 5 + rect[0], ys * 5 + rect[1]):
            best = None
            best_dist = 999999
            for cluster in clusters:
                cx = cluster["sum_x"] / cluster["count"]
                cy = cluster["sum_y"] / cluster["count"]
                dist = (x0 - cx) ** 2 + (y0 - cy) ** 2
                if dist < best_dist:
                    best_dist = dist
                    best = cluster
            if best is not None and best_dist < 4900:
                best["sum_x"] += int(x0)
                best["sum_y"] += int(y0)
                best["count"] += 1
            else:
                clusters.append({"sum_x": int(x0), "sum_y": int(y0), "count": 1})
        out = []
        for cluster in clusters:
            if cluster["count"] >= 28:
                out.append(
                    {
                        "x": int(cluster["sum_x"] / cluster["count"]),
                        "y": int(cluster["sum_y"] / cluster["count"]),
                        "count": cluster["count"],
                    }
                )
        return sorted(out, key=lambda c: c["count"], reverse=True)

    def yellow_ring_candidates(self, img, bounds):
        h = img.shape[0]
        rect = (
            bounds.left + 70,
            int(h * 0.22),
            bounds.right - 90,
            int(h * 0.78),
        )
        region = self.crop(img, *rect)
        if region.size == 0:
            return [], rect

        rgb = region[:, :, :3].astype(np.float32) / 255.0
        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
        maxc = np.max(rgb, axis=2)
        minc = np.min(rgb, axis=2)
        delta = maxc - minc
        hue = np.zeros_like(maxc)
        nonzero = delta > 1e-6
        rmax = (maxc == r) & nonzero
        gmax = (maxc == g) & nonzero
        bmax = (maxc == b) & nonzero
        hue[rmax] = ((g[rmax] - b[rmax]) / delta[rmax]) % 6.0
        hue[gmax] = ((b[gmax] - r[gmax]) / delta[gmax]) + 2.0
        hue[bmax] = ((r[bmax] - g[bmax]) / delta[bmax]) + 4.0
        hue *= 60.0
        sat = np.zeros_like(delta)
        np.divide(delta, maxc, out=sat, where=maxc > 1e-6)
        sat *= 255.0
        val = maxc * 255.0

        mask = (hue >= 5.0) & (hue <= 40.0) & (sat > 80.0) & (val > 130.0)
        if mask.size == 0 or not mask.any():
            return [], rect

        visited = np.zeros(mask.shape, dtype=bool)
        candidates = []
        mh, mw = mask.shape
        for y in range(mh):
            xs = np.flatnonzero(mask[y] & ~visited[y])
            for x in xs:
                if visited[y, x] or not mask[y, x]:
                    continue
                stack = [(int(x), int(y))]
                visited[y, x] = True
                points = []
                while stack:
                    px, py = stack.pop()
                    points.append((px, py))
                    for nx, ny in ((px + 1, py), (px - 1, py), (px, py + 1), (px, py - 1)):
                        if 0 <= nx < mw and 0 <= ny < mh and mask[ny, nx] and not visited[ny, nx]:
                            visited[ny, nx] = True
                            stack.append((nx, ny))
                area = len(points)
                if area < 90:
                    continue
                arr = np.asarray(points, dtype=np.int32)
                min_x, min_y = arr.min(axis=0)
                max_x, max_y = arr.max(axis=0)
                width = int(max_x - min_x + 1)
                height = int(max_y - min_y + 1)
                if width < 40 or width > 130 or height < 40 or height > 130:
                    continue
                aspect = width / max(1, height)
                if aspect < 0.55 or aspect > 1.80:
                    continue
                fill_ratio = area / float(width * height)
                if fill_ratio < 0.025:
                    continue
                cx = int(rect[0] + arr[:, 0].mean())
                cy = int(rect[1] + arr[:, 1].mean())
                bbox = (int(rect[0] + min_x), int(rect[1] + min_y), int(rect[0] + max_x), int(rect[1] + max_y))
                size_score = min(1.0, area / 900.0)
                shape_score = max(0.0, 1.0 - abs(1.0 - aspect) / 0.80)
                confidence = min(1.0, 0.45 + size_score * 0.35 + shape_score * 0.20)
                blocked_roi = self.prank_candidate_blocked_roi(cx, cy, img, bounds)
                previous_clicked = self.previously_clicked_prank_area(cx, cy)
                candidates.append({
                    "x": cx,
                    "y": cy,
                    "bbox": bbox,
                    "area": int(area),
                    "width": width,
                    "height": height,
                    "aspect": float(aspect),
                    "fill_ratio": float(fill_ratio),
                    "confidence": float(confidence),
                    "blocked_roi": blocked_roi,
                    "blocked_clicked_area": previous_clicked,
                })
        return sorted(candidates, key=lambda c: (c["blocked_roi"] is not None, c["blocked_clicked_area"] is not None, -c["confidence"], -c["area"])), rect

    def playfield_roi(self, img, bounds):
        h = img.shape[0]
        return (
            bounds.left + 125,
            int(h * 0.24),
            bounds.right - 135,
            int(h * 0.73),
        )

    def ui_blacklist_rois(self, img, bounds):
        h = img.shape[0]
        auto_roi = self.auto_button_roi(img, bounds)
        return {
            "auto_button_roi": auto_roi,
            "x2_button_roi": (bounds.left + int(bounds.width * 0.58), int(h * 0.70), bounds.left + int(bounds.width * 0.90), int(h * 0.91)),
            "switch_target_roi": (bounds.left + int(bounds.width * 0.22), int(h * 0.70), bounds.left + int(bounds.width * 0.62), int(h * 0.96)),
            "left_activity_bar": (bounds.left, int(h * 0.14), bounds.left + 150, int(h * 0.98)),
            "right_activity_bar": (bounds.right - 150, int(h * 0.14), bounds.right, int(h * 0.98)),
            "daily_button_roi": (bounds.right - 140, int(h * 0.14), bounds.right, int(h * 0.42)),
            "top_status_bar": (bounds.left, 0, bounds.right, int(h * 0.24)),
            "bottom_nav_bar": (bounds.left, int(h * 0.73), bounds.right, h),
            "bottom_button_area": (bounds.left, int(h * 0.70), bounds.right, h),
        }

    def prank_candidate_blocked_roi(self, x, y, img, bounds):
        for name, rect in self.ui_blacklist_rois(img, bounds).items():
            if self.point_in_rect(x, y, rect):
                return name
        playfield = self.playfield_roi(img, bounds)
        if not self.point_in_rect(x, y, playfield):
            return "outside_playfield"
        return None

    def previously_clicked_prank_area(self, x, y):
        for px, py in self.prank_clicked_areas:
            if math.hypot(int(x) - px, int(y) - py) < 80.0:
                return [px, py]
        return None

    @staticmethod
    def prank_blocked_reason(blocked_roi):
        if blocked_roi in {"auto_button_roi", "x2_button_roi", "bottom_nav_bar", "switch_target_roi", "bottom_button_area"}:
            return "candidate_in_auto_or_bottom_ui"
        return "candidate_in_ui_blacklist"

    def save_prank_debug(self, img, candidates, selected, roi_rect, reason):
        now = time.perf_counter()
        if not candidates and now - self.prank_no_candidate_last < 5.0:
            return None
        if not candidates:
            self.prank_no_candidate_last = now
        out_dir = self.log_dir / "prank_building_debug"
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        suffix = "candidate" if candidates else "no_candidate"
        path = out_dir / f"{stamp}_{suffix}.png"
        canvas = Image.fromarray(img).convert("RGB")
        draw = ImageDraw.Draw(canvas)
        draw.rectangle(tuple(map(int, roi_rect)), outline=(0, 180, 255), width=3)
        draw.text((int(roi_rect[0]) + 4, int(roi_rect[1]) + 4), reason, fill=(255, 255, 255))
        bounds = self.get_game_bounds(img)
        draw.rectangle(self.playfield_roi(img, bounds), outline=(0, 255, 0), width=3)
        for name, rect in self.ui_blacklist_rois(img, bounds).items():
            draw.rectangle(rect, outline=(255, 0, 255), width=2)
            draw.text((int(rect[0]) + 2, int(rect[1]) + 2), name, fill=(255, 255, 255))
        for cand in candidates:
            color = (255, 220, 0) if cand is selected else ((120, 120, 120) if cand.get("blocked_roi") or cand.get("blocked_clicked_area") else (255, 120, 0))
            draw.rectangle(cand["bbox"], outline=color, width=3)
            x, y = int(cand["x"]), int(cand["y"])
            draw.ellipse((x - 6, y - 6, x + 6, y + 6), outline=(255, 0, 0), width=3)
            label = f"{cand['confidence']:.2f}"
            if cand.get("blocked_roi"):
                label += f" blocked={cand['blocked_roi']}"
            if cand.get("blocked_clicked_area"):
                label += f" clicked={cand['blocked_clicked_area']}"
            draw.text((x + 8, y + 4), label, fill=(255, 255, 255))
        canvas.save(path)
        return path

    def dhash(self, img):
        gray = np.dot(img[:, :, :3], [0.299, 0.587, 0.114]).astype(np.uint8)
        pil = Image.fromarray(gray).resize((9, 8), Image.Resampling.BILINEAR)
        arr = np.asarray(pil)
        diff = arr[:, 1:] > arr[:, :-1]
        value = 0
        for bit in diff.flatten():
            value = (value << 1) | int(bit)
        return f"{value:016x}"

    def detect_payment_guard(self, img, bounds):
        h = img.shape[0]
        rois = {
            "left_paid": (bounds.left, int(h * 0.25), bounds.left + 115, int(h * 0.94)),
            "right_paid": (bounds.right - 115, int(h * 0.25), bounds.right, int(h * 0.94)),
            "bottom_paid": (bounds.left, int(h * 0.88), bounds.right, h),
        }
        features = {
            name: {
                "pink": self.ratio(img, rect, "pink"),
                "orange": self.ratio(img, rect, "orange"),
                "blue": self.ratio(img, rect, "bluebutton"),
            }
            for name, rect in rois.items()
        }
        hit_names = [
            name
            for name, values in features.items()
            if values["pink"] > 0.18 or (values["orange"] > 0.16 and values["blue"] > 0.05)
        ]
        hard_names = [name for name in hit_names if name not in {"left_paid", "right_paid", "bottom_paid"}]
        soft_names = [name for name in hit_names if name in {"left_paid", "right_paid", "bottom_paid"}]
        return bool(hard_names), hard_names, soft_names, features, rois

    def make_payment_detection(self, hit_names, features, rois):
        hit_rois = tuple((name, *rois[name]) for name in hit_names)
        confidence = max((features[name]["pink"] + features[name]["orange"] for name in hit_names), default=0.0)
        return Detection(
            "payment_guard",
            confidence=min(1.0, confidence),
            reason="payment-like side/bottom ROI detected",
            rois=hit_rois,
            meta={"hit_rois": hit_names, "features": features, "timestamp": datetime.now().isoformat(timespec="milliseconds")},
        )

    def detect(self, img):
        h, _ = img.shape[:2]
        bounds = self.get_game_bounds(img)

        bottom_blue = self.ratio(img, (bounds.left + 110, h * 0.90, bounds.right - 55, h * 0.995), "mainblue")
        auto_gold = self.ratio(img, (bounds.left + 150, h * 0.82, bounds.left + 330, h * 0.995), "orange")
        side_red = self.ratio(img, (bounds.left + 10, h * 0.24, bounds.left + 105, h * 0.90), "red")
        side_blue = self.ratio(img, (bounds.left + 10, h * 0.24, bounds.left + 105, h * 0.90), "bluebutton")
        side_orange = self.ratio(img, (bounds.right - 105, h * 0.22, bounds.right - 5, h * 0.90), "orange")
        has_main_hud = (bottom_blue > 0.050 and auto_gold > 0.030) or (side_red + side_blue + side_orange) > 0.055

        self.current_soft_payment_warning = None
        payment_hit, payment_names, soft_payment_names, payment_features, payment_rois = self.detect_payment_guard(img, bounds)
        if payment_hit:
            return self.make_payment_detection(payment_names, payment_features, payment_rois)
        if soft_payment_names:
            soft_reason = "right_paid_roi_only" if soft_payment_names == ["right_paid"] else "payment-like color/layout without hard payment evidence"
            suspicious_roi = soft_payment_names[0] if len(soft_payment_names) == 1 else soft_payment_names
            self.current_soft_payment_warning = {
                "soft_payment_warning": True,
                "soft_payment_reason": soft_reason,
                "suspicious_roi": suspicious_roi,
                "features": {name: payment_features[name] for name in soft_payment_names},
                "rois": tuple((name, *payment_rois[name]) for name in soft_payment_names),
            }

        white_modal = self.ratio(img, (bounds.left + 70, h * 0.45, bounds.right - 45, h * 0.76), "white")
        modal_close = self.ratio(img, (bounds.right - 96, h * 0.59, bounds.right - 52, h * 0.68), "dark")
        if white_modal > 0.30 and modal_close > 0.055:
            return Detection(
                "facebook_popup",
                confidence=min(1.0, white_modal + modal_close),
                actions=(
                    ("click", int(bounds.right - 74), int(h * 0.635), "close_popup"),
                    ("click", int(bounds.left + bounds.width * 0.52), int(h * 0.22), "facebook_blank"),
                ),
                reason="white share modal with dark close mark",
                rois=(
                    ("close_x", bounds.right - 96, int(h * 0.59), bounds.right - 52, int(h * 0.68)),
                    ("safe_blank", bounds.left + int(bounds.width * 0.35), int(h * 0.12), bounds.left + int(bounds.width * 0.70), int(h * 0.28)),
                ),
            )

        beige = self.ratio(img, (bounds.left + 30, h * 0.22, bounds.right - 25, h * 0.52), "beige")
        shelf = self.ratio(img, (bounds.left + 25, h * 0.54, bounds.right - 25, h * 0.96), "shelf")
        pink_boxes = self.ratio(img, (bounds.left + 10, h * 0.56, bounds.right - 10, h * 0.99), "pink")
        if (not has_main_hud) and ((beige > 0.20 and shelf > 0.08) or (beige > 0.13 and pink_boxes > 0.055)):
            matches = self.match_blind_box_templates(img, bounds)
            visual_matches = []
            if not matches and pink_boxes > 0.105 and shelf > 0.055:
                visual_matches = self.visual_blind_box_matches(img, bounds)
                if len(visual_matches) < 4:
                    visual_matches = []
            if visual_matches:
                matches = visual_matches
            actions = tuple(("click", match["x"], match["y"], "blind_box") for match in matches)
            matched_templates = [{"x": match["x"], "y": match["y"], "score": match["score"], "template": match["template"]} for match in matches]
            return Detection(
                "blind_box",
                confidence=max([max(pink_boxes, beige)] + [match["score"] for match in matches]),
                actions=actions,
                reason=f"beige={beige:.3f} shelf={shelf:.3f} pink={pink_boxes:.3f}",
                rois=(("box_area", bounds.left + 10, int(h * 0.56), bounds.right - 10, int(h * 0.99)),),
                meta={
                    "blind_box_candidate": True,
                    "blind_box_candidate_only": True,
                    "planned_click": bool(actions),
                    "blocked_reason": "" if actions else "blind_box_positive_template_not_confirmed",
                    "template_count": len(self.blind_box_templates),
                    "matched_templates": matched_templates,
                    "blind_box_visual_match": bool(visual_matches),
                },
            )

        yellow_candidates, yellow_roi = self.yellow_ring_candidates(img, bounds)
        prank_test_enabled = bool(self.args.supervised_live and (self.args.enable_prank_live or self.args.auto_supervised_live))
        if yellow_candidates and not has_main_hud:
            valid_candidates = [cand for cand in yellow_candidates if not cand.get("blocked_roi") and not cand.get("blocked_clicked_area")]
            valid_count = len(valid_candidates)
            rejected_count = len(yellow_candidates) - valid_count
            selected = valid_candidates[0] if valid_candidates else None
            if selected is None:
                blocked = yellow_candidates[0]
                debug_path = self.save_prank_debug(img, yellow_candidates, blocked, yellow_roi, "yellow_ring_candidate_blocked")
                blocked_reason = "same_prank_area_already_clicked" if blocked.get("blocked_clicked_area") else self.prank_blocked_reason(blocked.get("blocked_roi"))
                if debug_path:
                    self.log({
                        "event": "prank_building_candidate",
                        "prank_building_test": True,
                        "matched_yellow_ring": True,
                        "yellow_ring_candidates_count": len(yellow_candidates),
                        "valid_yellow_ring_candidates_count": valid_count,
                        "rejected_ui_candidates_count": rejected_count,
                        "selected_yellow_ring_bbox": blocked["bbox"],
                        "selected_yellow_ring_center": [blocked["x"], blocked["y"]],
                        "confidence": blocked["confidence"],
                        "prank_detect_reason": "yellow_ring_candidate_filtered_out",
                        "blocked_reason": blocked_reason,
                        "blocked_roi": blocked.get("blocked_roi"),
                        "previous_clicked_coordinate": blocked.get("blocked_clicked_area"),
                        "candidate_coordinate": [blocked["x"], blocked["y"]],
                        "path": str(debug_path),
                    })
                return Detection("unknown", reason=f"yellow ring candidate blocked: {blocked_reason}")
            debug_path = self.save_prank_debug(img, yellow_candidates, selected, yellow_roi, "yellow_ring_candidate")
            reason = f"yellow_ring hsv candidates={len(yellow_candidates)} area={selected['area']} bbox={selected['bbox']}"
            ring_actions = tuple(("click", cand["x"], cand["y"], "yellow_ring") for cand in valid_candidates[:6])
            if debug_path:
                self.log({
                    "event": "prank_building_candidate",
                    "prank_building_test": True,
                    "matched_yellow_ring": True,
                    "yellow_ring_candidates_count": len(yellow_candidates),
                    "valid_yellow_ring_candidates_count": valid_count,
                    "rejected_ui_candidates_count": rejected_count,
                    "selected_yellow_ring_bbox": selected["bbox"],
                    "selected_yellow_ring_center": [selected["x"], selected["y"]],
                    "confidence": selected["confidence"],
                    "prank_detect_reason": reason,
                    "blocked_reason": "",
                    "blocked_roi": None,
                    "path": str(debug_path),
                })
            return Detection(
                "prank_building",
                confidence=selected["confidence"],
                actions=ring_actions,
                reason=reason,
                rois=(("yellow_ring_area", *yellow_roi),),
                meta={
                    "prank_building_test": True,
                    "matched_yellow_ring": True,
                    "yellow_ring_candidates_count": len(yellow_candidates),
                    "valid_yellow_ring_candidates_count": valid_count,
                    "rejected_ui_candidates_count": rejected_count,
                    "selected_yellow_ring_bbox": selected["bbox"],
                    "selected_yellow_ring_center": [selected["x"], selected["y"]],
                    "confidence": selected["confidence"],
                    "prank_detect_reason": reason,
                    "prank_burst_candidate_count": len(ring_actions),
                    "blocked_reason": "",
                    "blocked_roi": None,
                    "debug_path": str(debug_path) if debug_path else None,
                },
            )
        if prank_test_enabled:
            debug_path = self.save_prank_debug(img, (), None, yellow_roi, "no_yellow_ring_candidate")
            if debug_path:
                self.log({
                    "event": "prank_building_candidate",
                    "prank_building_test": True,
                    "matched_yellow_ring": False,
                    "yellow_ring_candidates_count": 0,
                    "selected_yellow_ring_bbox": None,
                    "selected_yellow_ring_center": None,
                    "confidence": 0.0,
                    "prank_detect_reason": "no_yellow_ring_candidate",
                    "blocked_reason": "yellow_ring_not_detected",
                    "path": str(debug_path),
                })

        blue = self.center_of_color(img, (bounds.left + 145, h * 0.46, bounds.right - 95, h * 0.80), "bluebutton", 48)
        reward_white = self.ratio(img, (bounds.left + 65, h * 0.28, bounds.right - 55, h * 0.82), "white")
        reward_roi = (bounds.left + 145, int(h * 0.46), bounds.right - 95, int(h * 0.80))
        blue_ratio = self.ratio(img, reward_roi, "bluebutton")
        payment_risk = bool(payment_hit)
        if reward_white > 0.20 and blue and blue_ratio > 0.035 and not payment_risk:
            bbox = (max(reward_roi[0], blue[0] - 90), max(reward_roi[1], blue[1] - 35), min(reward_roi[2], blue[0] + 90), min(reward_roi[3], blue[1] + 35))
            meta = {
                "blue_ratio": blue_ratio,
                "bbox": bbox,
                "confidence": min(1.0, reward_white + blue_ratio),
                "consecutive_frames": self.state_streak if self.last_state == "free_reward" else 1,
                "ocr_text": "",
                "payment_risk_detected": payment_risk,
                "planned_click": (blue[0], blue[1]),
                "rejected_reason": "",
            }
            return Detection(
                "free_reward",
                confidence=meta["confidence"],
                actions=(("click", blue[0], blue[1], "free_reward"),),
                reason=f"white={reward_white:.3f} blue_hits={blue[2]}",
                rois=(("free_reward_button", *bbox),),
                meta=meta,
            )

        if has_main_hud:
            return Detection(
                "safe_idle",
                confidence=max(bottom_blue + auto_gold, side_red + side_blue + side_orange),
                reason="main screen HUD/AUTO detected",
            )

        return Detection("unknown", reason="no rule matched")

    def is_blacklisted(self, detection, action):
        _, _, _, label = action
        paid_label = any(token in label.lower() for token in ("paid", "nt", "shop", "gift"))
        return paid_label

    def is_soft_payment_rejected(self, action):
        warning = self.current_soft_payment_warning
        _, x, y, _ = action
        img_h = self.current_shape[0]
        bounds = self.current_bounds
        right_blacklist = (bounds.right - 115 <= x <= bounds.right) and int(img_h * 0.20) <= y <= int(img_h * 0.95)
        if right_blacklist:
            return True
        if not warning:
            return False
        return any(self.point_in_rect(x, y, roi[1:5]) for roi in warning.get("rois", ()))

    def has_blind_box_template_match(self, detection):
        meta = detection.meta or {}
        return bool(meta.get("matched_templates")) and (bool(self.blind_box_templates) or bool(meta.get("blind_box_visual_match")))

    def soft_warning_allows_supervised_blind_box(self, detection):
        warning = self.current_soft_payment_warning
        if not warning:
            return False
        return (
            detection.state == "blind_box"
            and self.has_blind_box_template_match(detection)
            and warning.get("soft_payment_reason") == "right_paid_roi_only"
            and warning.get("suspicious_roi") == "right_paid"
        )

    def supervised_live_state(self):
        if self.args.auto_supervised_live:
            return "auto"
        if self.args.enable_prank_live and self.args.enable_blind_box_live:
            raise SystemExit("Choose only one supervised mode: --enable-prank-live or --enable-blind-box-live")
        return "prank_building" if self.args.enable_prank_live else "blind_box"

    def supervised_live_states(self):
        if self.args.auto_supervised_live:
            return {"prank_building", "blind_box"}
        return {self.supervised_live_state()}

    def point_in_rect(self, x, y, rect):
        return int(rect[0]) <= int(x) <= int(rect[2]) and int(rect[1]) <= int(y) <= int(rect[3])

    def whitelist_rects(self, detection):
        return [tuple(roi[1:5]) for roi in (detection.rois or ())]

    def is_whitelisted(self, detection, action):
        if detection.state in {"safe_idle", "unknown", "payment_guard"}:
            return False
        _, x, y, _ = action
        return any(self.point_in_rect(x, y, rect) for rect in self.whitelist_rects(detection))

    def save_marked_frame(self, img, detection, actions, frame_hash, prefix="candidate"):
        primary = actions[0] if actions else ("click", 0, 0, "none")
        _, x, y, _ = primary
        now = time.perf_counter()
        dedupe_key = (prefix, detection.state, int(x), int(y), frame_hash)
        last = self.candidate_hashes.get(dedupe_key, 0.0)
        if now - last < 2.0:
            return None
        self.candidate_hashes[dedupe_key] = now
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        conf = f"{detection.confidence:.2f}".replace(".", "p")
        name = f"{stamp}_{detection.state}_x{int(x)}_y{int(y)}_conf{conf}.png"
        if prefix == "candidate":
            out_dir = self.candidate_dir
        elif prefix == "blind_box_candidate":
            out_dir = self.log_dir / "blind_box_candidates"
        else:
            out_dir = self.log_dir / f"{prefix}_frames"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / name
        canvas = Image.fromarray(img).convert("RGB")
        draw = ImageDraw.Draw(canvas)
        for roi in detection.rois or ():
            label, x1, y1, x2, y2 = roi[:5]
            draw.rectangle((int(x1), int(y1), int(x2), int(y2)), outline=(255, 220, 0), width=3)
            draw.text((int(x1) + 3, int(y1) + 3), str(label), fill=(255, 255, 255))
        for _, ax, ay, label in actions:
            ax, ay = int(ax), int(ay)
            draw.ellipse((ax - 10, ay - 10, ax + 10, ay + 10), outline=(255, 0, 0), width=4)
            draw.line((ax - 16, ay, ax + 16, ay), fill=(255, 0, 0), width=2)
            draw.line((ax, ay - 16, ax, ay + 16), fill=(255, 0, 0), width=2)
            draw.text((ax + 12, ay + 8), str(label), fill=(255, 255, 255))
        header = f"{datetime.now().isoformat(timespec='milliseconds')} state={detection.state} conf={detection.confidence:.3f} size={img.shape[1]}x{img.shape[0]}"
        draw.rectangle((0, 0, min(img.shape[1], 760), 28), fill=(0, 0, 0))
        draw.text((6, 6), header, fill=(255, 255, 255))
        canvas.save(path)
        if prefix == "candidate":
            self.candidate_count += 1
        return path

    def save_supervised_live_frame(self, img, phase, detection, action):
        out_dir = self.log_dir / ("prank_building_test" if detection.state == "prank_building" else "supervised_live")
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        _, x, y, label = action
        path = out_dir / f"{stamp}_{phase}_{detection.state}_x{int(x)}_y{int(y)}.png"
        canvas = Image.fromarray(img).convert("RGB")
        draw = ImageDraw.Draw(canvas)
        for roi in detection.rois or ():
            roi_label, x1, y1, x2, y2 = roi[:5]
            draw.rectangle((int(x1), int(y1), int(x2), int(y2)), outline=(255, 220, 0), width=3)
            draw.text((int(x1) + 3, int(y1) + 3), str(roi_label), fill=(255, 255, 255))
        x, y = int(x), int(y)
        draw.ellipse((x - 12, y - 12, x + 12, y + 12), outline=(255, 0, 0), width=4)
        draw.text((x + 14, y + 8), str(label), fill=(255, 255, 255))
        canvas.save(path)
        return path

    def perform_click(self, action, detection):
        _, x, y, label = action
        USER32.SetForegroundWindow(self.window.hwnd)
        time.sleep(0.010)
        screen_x = self.window.left + int(x)
        screen_y = self.window.top + int(y)
        cursor_ok = bool(USER32.SetCursorPos(screen_x, screen_y))
        time.sleep(0.020)
        USER32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, None)
        time.sleep(0.035)
        USER32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, None)
        self.click_count += 1
        self.log({
            "event": "click",
            "state": detection.state,
            "x": int(x),
            "y": int(y),
            "screen_x": int(screen_x),
            "screen_y": int(screen_y),
            "cursor_set_ok": cursor_ok,
            "label": label,
        })

    def auto_button_roi(self, img, bounds):
        h = img.shape[0]
        cx = int(bounds.left + bounds.width * 0.48)
        return (
            max(bounds.left + 90, cx - 95),
            int(h * 0.72),
            min(bounds.right - 105, cx + 95),
            int(h * 0.91),
        )

    def detect_auto_button_state(self, img, bounds):
        roi = self.auto_button_roi(img, bounds)
        region = self.crop(img, *roi)
        if region.size == 0:
            return "unknown", roi, (int((roi[0] + roi[2]) / 2), int((roi[1] + roi[3]) / 2)), {"reason": "empty_roi"}
        rh, rw = region.shape[:2]
        text_rect = (int(rw * 0.12), int(rh * 0.28), int(rw * 0.88), int(rh * 0.68))
        text = region[text_rect[1]:text_rect[3], text_rect[0]:text_rect[2]]
        r = text[:, :, 0].astype(np.int16)
        g = text[:, :, 1].astype(np.int16)
        b = text[:, :, 2].astype(np.int16)
        rr = region[:, :, 0].astype(np.int16)
        rg = region[:, :, 1].astype(np.int16)
        rb = region[:, :, 2].astype(np.int16)
        go_red_ratio = float(((rr > 175) & (rg < 135) & (rb < 135)).mean())
        auto_gold_ratio = float(((rr > 185) & (rg > 120) & (rg < 220) & (rb < 140)).mean())
        white = (r > 210) & (g > 205) & (b > 170) & (np.abs(r - g) < 55)
        ys, xs = np.nonzero(white)
        center = (int((roi[0] + roi[2]) / 2), int((roi[1] + roi[3]) / 2))
        if len(xs) < 35:
            if go_red_ratio > 0.10:
                return "GO", roi, center, {"white_pixels": int(len(xs)), "go_red_ratio": go_red_ratio, "auto_gold_ratio": auto_gold_ratio, "reason": "red_go_button"}
            return "unknown", roi, center, {"white_pixels": int(len(xs)), "go_red_ratio": go_red_ratio, "auto_gold_ratio": auto_gold_ratio, "reason": "too_few_text_pixels"}
        width = int(xs.max() - xs.min() + 1)
        height = int(ys.max() - ys.min() + 1)
        white_ratio = float(white.mean())
        metrics = {
            "white_pixels": int(len(xs)),
            "text_width": width,
            "text_height": height,
            "white_ratio": white_ratio,
            "go_red_ratio": go_red_ratio,
            "auto_gold_ratio": auto_gold_ratio,
        }
        if width >= 74 and height >= 14:
            return "AUTO", roi, center, metrics
        if go_red_ratio > 0.10 and width <= 92 and height >= 12:
            return "GO", roi, center, metrics
        if 22 <= width <= 70 and height >= 14:
            return "GO", roi, center, metrics
        metrics["reason"] = "text_bbox_out_of_range"
        return "unknown", roi, center, metrics

    def save_auto_mode_debug(self, img, roi, center, state, metrics):
        out_dir = self.log_dir / "auto_mode_debug"
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        path = out_dir / f"{stamp}_{state}.png"
        canvas = Image.fromarray(img).convert("RGB")
        draw = ImageDraw.Draw(canvas)
        draw.rectangle(tuple(map(int, roi)), outline=(0, 220, 255), width=3)
        x, y = center
        draw.ellipse((x - 8, y - 8, x + 8, y + 8), outline=(255, 0, 0), width=3)
        draw.text((int(roi[0]) + 4, int(roi[1]) + 4), f"auto={state} {metrics}", fill=(255, 255, 255))
        canvas.save(path)
        return path

    def ensure_auto_mode(self, img=None):
        if img is None:
            img = self.capture_window()
        bounds = self.get_game_bounds(img)
        state, roi, center, metrics = self.detect_auto_button_state(img, bounds)
        debug_path = self.save_auto_mode_debug(img, roi, center, state, metrics)
        event = {
            "event": "auto_mode_check",
            "auto_mode_check": True,
            "auto_button_state": state,
            "auto_state_confirm_count": self.auto_go_confirm_count,
            "auto_long_press_performed": False,
            "auto_long_press_blocked_reason": "",
            "auto_button_center": [int(center[0]), int(center[1])],
            "auto_button_roi": list(map(int, roi)),
            "blocked_reason": "",
            "metrics": metrics,
            "path": str(debug_path),
        }
        if self.safe_mode:
            event["blocked_reason"] = "safe_mode"
            event["auto_long_press_blocked_reason"] = "safe_mode"
            self.log(event)
            return state
        payment_hit, payment_names, _, payment_features, payment_rois = self.detect_payment_guard(img, bounds)
        if payment_hit:
            event["blocked_reason"] = "payment_guard"
            event["auto_long_press_blocked_reason"] = "payment_guard"
            event["payment_guard"] = {"hit_rois": payment_names, "features": payment_features, "rois": payment_rois}
            self.log(event)
            return state
        if state == "AUTO":
            self.auto_go_confirm_count = 0
            event["auto_state_confirm_count"] = self.auto_go_confirm_count
            event["auto_long_press_blocked_reason"] = "already_auto"
            self.log(event)
            return state
        if state == "unknown":
            self.auto_go_confirm_count = 0
            event["auto_state_confirm_count"] = self.auto_go_confirm_count
            event["blocked_reason"] = "auto_button_state_unknown"
            event["auto_long_press_blocked_reason"] = "auto_button_state_unknown"
            self.log(event)
            return state
        self.auto_go_confirm_count += 1
        event["auto_state_confirm_count"] = self.auto_go_confirm_count
        if self.auto_go_confirm_count < 2:
            event["blocked_reason"] = "go_state_needs_second_confirmation"
            event["auto_long_press_blocked_reason"] = "go_state_needs_second_confirmation"
            self.log(event)
            return state
        now = time.perf_counter()
        if now - self.last_auto_long_press_at < 10.0:
            event["blocked_reason"] = "auto_long_press_cooldown"
            event["auto_long_press_blocked_reason"] = "auto_long_press_cooldown"
            event["cooldown_remaining_ms"] = int((10.0 - (now - self.last_auto_long_press_at)) * 1000)
            self.log(event)
            return state
        USER32.SetForegroundWindow(self.window.hwnd)
        time.sleep(0.010)
        USER32.SetCursorPos(self.window.left + int(center[0]), self.window.top + int(center[1]))
        time.sleep(0.030)
        USER32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, None)
        time.sleep(2.0)
        USER32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, None)
        self.last_auto_long_press_at = time.perf_counter()
        event["auto_long_press_performed"] = True
        self.log(event)
        time.sleep(0.8)
        try:
            post_img = self.capture_window()
            post_state, post_roi, post_center, post_metrics = self.detect_auto_button_state(post_img, self.get_game_bounds(post_img))
            post_path = self.save_auto_mode_debug(post_img, post_roi, post_center, post_state, post_metrics)
            self.log({
                "event": "auto_mode_check",
                "auto_mode_check": True,
                "auto_button_state": post_state,
                "auto_state_confirm_count": self.auto_go_confirm_count,
                "auto_long_press_performed": False,
                "auto_long_press_blocked_reason": "post_long_press_recheck",
                "auto_button_center": [int(post_center[0]), int(post_center[1])],
                "auto_button_roi": list(map(int, post_roi)),
                "blocked_reason": "",
                "metrics": post_metrics,
                "path": str(post_path),
            })
            if post_state == "AUTO":
                self.auto_go_confirm_count = 0
        except Exception as exc:
            self.log({"event": "auto_mode_check_error", "auto_mode_check": True, "blocked_reason": str(exc)})
        return state

    def action_cooldown_ms(self, state):
        return {
            "facebook_popup": 450,
            "blind_box": 260,
            "free_reward": 700,
            "prank_building": 700,
        }.get(state, 420)

    def should_act(self, detection, frame_hash):
        if self.mode == "dry-run":
            return True
        if self.args.supervised_live and self.mode == "live" and detection.state not in self.supervised_live_states():
            return False
        if detection.state not in {"facebook_popup", "blind_box", "prank_building", "free_reward"}:
            return False
        if self.state_streak < 2 and detection.state not in {"blind_box", "prank_building"}:
            return False
        now = time.perf_counter()
        if (
            self.args.supervised_live
            and (self.args.enable_prank_live or self.args.auto_supervised_live)
            and self.mode == "live"
            and detection.state == "prank_building"
            and now < self.prank_click_cooldown_until
        ):
            remaining_ms = int((self.prank_click_cooldown_until - now) * 1000)
            self.log({
                "event": "prank_click_cooldown",
                "state": detection.state,
                "prank_building_test": True,
                "prank_click_cooldown_active": True,
                "cooldown_remaining_ms": max(0, remaining_ms),
                "blocked_reason": "prank_click_cooldown_active",
            })
            return False
        if now < self.cooldown_until:
            return False
        primary = detection.actions[0] if detection.actions else None
        action_key = (detection.state, primary[1] if primary else None, primary[2] if primary else None, frame_hash)
        if self.last_action_key == action_key and now - self.last_action_at < 1.5:
            return False
        return True

    def execute_actions(self, detection, frame_hash):
        if not detection.actions:
            return 0
        if self.safe_mode:
            self.log({"event": "safe_mode_block", "state": detection.state, "reasons": self.safe_mode_reasons})
            return 0
        if detection.state == "payment_guard":
            self.payment_blocks += 1
            self.log({"event": "payment_guard", "state": detection.state, "meta": detection.meta, "rois": detection.rois})
            return 0
        actions = list(detection.actions)
        if detection.state == "blind_box":
            actions = actions[:8]
        self.planned_counts[detection.state] += len(actions)
        blocked = [a for a in actions if self.is_blacklisted(detection, a)]
        if blocked:
            self.payment_blocks += len(blocked)
            path = self.save_marked_frame(self.current_img, detection, blocked, frame_hash, prefix="payment_guard")
            self.log({"event": "payment_guard_block", "state": detection.state, "blocked": blocked, "path": str(path) if path else None})
            return 0

        if self.args.supervised_live and self.mode == "live":
            allowed_states = self.supervised_live_states()
            allowed_state = detection.state
            if self.click_count >= max(1, int(self.args.max_clicks)):
                self.stop_after_action = True
                self.log({
                    "event": "supervised_live_action_blocked",
                    "supervised_live": True,
                    "auto_supervised_live": self.args.auto_supervised_live,
                    "prank_building_test": detection.state == "prank_building",
                    "state": detection.state,
                    "actions": actions,
                    "blocked_reason": "max_clicks_reached",
                    "actual_click_count": self.click_count,
                    "stopped_after_max_clicks": True,
                })
                return 0
            if detection.state not in allowed_states:
                self.log({
                    "event": "supervised_live_action_blocked",
                    "supervised_live": True,
                    "auto_supervised_live": self.args.auto_supervised_live,
                    "prank_building_test": detection.state == "prank_building",
                    "state": detection.state,
                    "actions": actions,
                    "blocked_reason": f"supervised_live_allows_only_{sorted(allowed_states)}",
                })
                return 0
            action = actions[0]
            meta = detection.meta or {}
            if allowed_state == "blind_box" and not self.has_blind_box_template_match(detection):
                self.log({
                    "event": "supervised_live_action_blocked",
                    "supervised_live": True,
                    "state": detection.state,
                    "actions": actions,
                    "blocked_reason": "blind_box_positive_template_not_confirmed",
                    "actual_click_count": self.click_count,
                })
                return 0
            if allowed_state == "blind_box":
                valid_actions = [a for a in actions if self.is_whitelisted(detection, a) and not self.is_blacklisted(detection, a)]
                remaining = max(0, int(self.args.max_clicks) - self.click_count)
                valid_actions = valid_actions[: min(6, remaining)]
                if not valid_actions:
                    self.log({
                        "event": "supervised_live_action_blocked",
                        "supervised_live": True,
                        "auto_supervised_live": self.args.auto_supervised_live,
                        "state": detection.state,
                        "actions": actions,
                        "blocked_reason": "blind_box_no_valid_template_clicks",
                        "actual_click_count": self.click_count,
                    })
                    return 0
                before_path = self.save_supervised_live_frame(self.current_img, "before", detection, valid_actions[0])
                done = 0
                for action_item in valid_actions:
                    if self.stop_requested() or self.click_count >= int(self.args.max_clicks):
                        break
                    self.perform_click(action_item, detection)
                    done += 1
                    time.sleep(0.045)
                after_img = self.capture_window()
                after_path = self.save_supervised_live_frame(after_img, "after", detection, valid_actions[min(done, len(valid_actions)) - 1])
                now = time.perf_counter()
                primary = valid_actions[0]
                self.last_action_key = (detection.state, primary[1], primary[2], frame_hash)
                self.last_action_at = now
                self.cooldown_until = now + 0.20
                stopped = self.click_count >= max(1, int(self.args.max_clicks))
                self.stop_after_action = stopped
                self.log({
                    "event": "blind_box_burst_click",
                    "supervised_live": True,
                    "auto_supervised_live": self.args.auto_supervised_live,
                    "actual_click": done > 0,
                    "actual_click_count": self.click_count,
                    "clicked_state": detection.state,
                    "clicked_coordinates": [[int(a[1]), int(a[2])] for a in valid_actions[:done]],
                    "matched_templates": (detection.meta or {}).get("matched_templates", []),
                    "confidence": detection.confidence,
                    "blocked_reason": "",
                    "stopped_after_max_clicks": stopped,
                    "before_path": str(before_path),
                    "after_path": str(after_path),
                })
                return done
            if allowed_state == "prank_building" and not meta.get("matched_yellow_ring"):
                self.log({
                    "event": "supervised_live_action_blocked",
                    "supervised_live": True,
                    "prank_building_test": True,
                    "state": detection.state,
                    "actions": actions,
                    "matched_yellow_ring": False,
                    "blocked_reason": "yellow_ring_not_confirmed",
                    "actual_click_count": self.click_count,
                    "actual_click": False,
                })
                return 0
            if allowed_state == "prank_building":
                now = time.perf_counter()
                if self.last_prank_click_frame_hash == frame_hash:
                    self.log({
                        "event": "supervised_live_action_blocked",
                        "supervised_live": True,
                        "prank_building_test": True,
                        "state": detection.state,
                        "actions": actions,
                        "matched_yellow_ring": True,
                        "actual_click": False,
                        "actual_click_count": self.click_count,
                        "blocked_reason": "same_frame_after_prank_click",
                        "yellow_ring_candidates_count": meta.get("yellow_ring_candidates_count"),
                        "valid_yellow_ring_candidates_count": meta.get("valid_yellow_ring_candidates_count"),
                        "rejected_ui_candidates_count": meta.get("rejected_ui_candidates_count"),
                        "selected_yellow_ring_bbox": meta.get("selected_yellow_ring_bbox"),
                        "selected_yellow_ring_center": meta.get("selected_yellow_ring_center"),
                        "confidence": meta.get("confidence", detection.confidence),
                        "prank_detect_reason": meta.get("prank_detect_reason"),
                    })
                    return 0
                remaining = max(0, int(self.args.max_clicks) - self.click_count)
                valid_actions = []
                rejected_details = []
                for action_item in actions:
                    _, x, y, _ = action_item
                    x = int(x)
                    y = int(y)
                    blocked_roi = self.prank_candidate_blocked_roi(x, y, self.current_img, self.current_bounds)
                    if blocked_roi:
                        rejected_details.append({
                            "coordinate": [x, y],
                            "blocked_reason": self.prank_blocked_reason(blocked_roi),
                            "blocked_roi": blocked_roi,
                        })
                        continue
                    previous_clicked = self.previously_clicked_prank_area(x, y)
                    if previous_clicked:
                        rejected_details.append({
                            "coordinate": [x, y],
                            "blocked_reason": "same_prank_area_already_clicked",
                            "previous_clicked_coordinate": previous_clicked,
                        })
                        continue
                    previous_selected = next(
                        ([int(a[1]), int(a[2])] for a in valid_actions if math.hypot(x - int(a[1]), y - int(a[2])) < 80.0),
                        None,
                    )
                    if previous_selected:
                        rejected_details.append({
                            "coordinate": [x, y],
                            "blocked_reason": "same_prank_area_already_clicked",
                            "previous_clicked_coordinate": previous_selected,
                        })
                        continue
                    if self.is_soft_payment_rejected(action_item):
                        rejected_details.append({
                            "coordinate": [x, y],
                            "blocked_reason": "soft_payment_warning_not_overridable",
                        })
                        continue
                    if not self.is_whitelisted(detection, action_item):
                        rejected_details.append({
                            "coordinate": [x, y],
                            "blocked_reason": "outside_prank_building_whitelist",
                        })
                        continue
                    if self.last_prank_click_coord is not None and now - self.last_prank_click_at < 3.0:
                        last_x, last_y = self.last_prank_click_coord
                        dist = math.hypot(x - last_x, y - last_y)
                        if dist < 35.0:
                            rejected_details.append({
                                "coordinate": [x, y],
                                "blocked_reason": "same_prank_target_recently_clicked",
                                "distance_from_last_click": dist,
                                "milliseconds_since_last_click": int((now - self.last_prank_click_at) * 1000),
                            })
                            continue
                    valid_actions.append(action_item)
                    if len(valid_actions) >= min(6, remaining):
                        break
                if not valid_actions:
                    first_reject = rejected_details[0] if rejected_details else {"blocked_reason": "no_valid_prank_yellow_ring"}
                    self.log({
                        "event": "supervised_live_action_blocked",
                        "supervised_live": True,
                        "prank_building_test": True,
                        "state": detection.state,
                        "actions": actions,
                        "matched_yellow_ring": True,
                        "actual_click": False,
                        "actual_click_count": self.click_count,
                        "blocked_reason": first_reject.get("blocked_reason"),
                        "blocked_roi": first_reject.get("blocked_roi"),
                        "previous_clicked_coordinate": first_reject.get("previous_clicked_coordinate"),
                        "candidate_coordinate": first_reject.get("coordinate"),
                        "rejected_prank_candidates": rejected_details,
                        "yellow_ring_candidates_count": meta.get("yellow_ring_candidates_count"),
                        "valid_yellow_ring_candidates_count": meta.get("valid_yellow_ring_candidates_count"),
                        "rejected_ui_candidates_count": meta.get("rejected_ui_candidates_count"),
                        "selected_yellow_ring_bbox": meta.get("selected_yellow_ring_bbox"),
                        "selected_yellow_ring_center": meta.get("selected_yellow_ring_center"),
                        "confidence": meta.get("confidence", detection.confidence),
                        "prank_detect_reason": meta.get("prank_detect_reason"),
                    })
                    return 0
                before_path = self.save_supervised_live_frame(self.current_img, "before", detection, valid_actions[0])
                done = 0
                for action_item in valid_actions:
                    if self.stop_requested() or self.click_count >= int(self.args.max_clicks):
                        break
                    self.perform_click(action_item, detection)
                    _, x, y, _ = action_item
                    now = time.perf_counter()
                    self.last_prank_click_at = now
                    self.last_prank_click_coord = (int(x), int(y))
                    self.prank_clicked_areas.append((int(x), int(y)))
                    done += 1
                    time.sleep(0.045)
                after_img = self.capture_window()
                after_path = self.save_supervised_live_frame(after_img, "after", detection, valid_actions[min(done, len(valid_actions)) - 1])
                now = time.perf_counter()
                primary = valid_actions[0]
                self.last_action_key = (detection.state, int(primary[1]), int(primary[2]), frame_hash)
                self.last_action_at = now
                self.last_prank_click_frame_hash = frame_hash
                self.prank_click_cooldown_until = now + 0.35
                self.cooldown_until = max(now + 0.20, self.prank_click_cooldown_until)
                stopped = self.click_count >= max(1, int(self.args.max_clicks))
                self.stop_after_action = stopped
                self.log({
                    "event": "prank_building_burst_click",
                    "supervised_live": True,
                    "auto_supervised_live": self.args.auto_supervised_live,
                    "prank_building_test": True,
                    "matched_yellow_ring": True,
                    "actual_click": done > 0,
                    "actual_click_count": self.click_count,
                    "clicked_state": detection.state,
                    "clicked_coordinates": [[int(a[1]), int(a[2])] for a in valid_actions[:done]],
                    "confidence": meta.get("confidence", detection.confidence),
                    "blocked_reason": "",
                    "rejected_prank_candidates": rejected_details,
                    "yellow_ring_candidates_count": meta.get("yellow_ring_candidates_count"),
                    "valid_yellow_ring_candidates_count": meta.get("valid_yellow_ring_candidates_count"),
                    "rejected_ui_candidates_count": meta.get("rejected_ui_candidates_count"),
                    "selected_yellow_ring_bbox": meta.get("selected_yellow_ring_bbox"),
                    "selected_yellow_ring_center": meta.get("selected_yellow_ring_center"),
                    "prank_burst_candidate_count": meta.get("prank_burst_candidate_count"),
                    "prank_detect_reason": meta.get("prank_detect_reason"),
                    "stopped_after_max_clicks": stopped,
                    "before_path": str(before_path),
                    "after_path": str(after_path),
                })
                if not stopped:
                    self.ensure_auto_mode(after_img)
                return done
            soft_rejected_action = self.is_soft_payment_rejected(action)
            soft_override = bool(allowed_state == "blind_box" and soft_rejected_action and self.soft_warning_allows_supervised_blind_box(detection))
            if soft_rejected_action and not soft_override:
                self.rejected_count += 1
                path = self.save_marked_frame(self.current_img, detection, [action], frame_hash, prefix="soft_payment_rejected")
                self.log({
                    "event": "rejected_by_soft_payment_warning",
                    "supervised_live": True,
                    "prank_building_test": allowed_state == "prank_building",
                    "state": detection.state,
                    "rejected": [action],
                    "soft_payment_warning": True,
                    "rejected_by_soft_payment_warning": True,
                    "blocked_reason": "soft_payment_warning_not_overridable",
                    "warning": self.current_soft_payment_warning,
                    "path": str(path) if path else None,
                    "actual_click_count": self.click_count,
                    "actual_click": False,
                    "matched_yellow_ring": bool(meta.get("matched_yellow_ring")) if allowed_state == "prank_building" else None,
                    "yellow_ring_candidates_count": meta.get("yellow_ring_candidates_count"),
                    "selected_yellow_ring_bbox": meta.get("selected_yellow_ring_bbox"),
                    "selected_yellow_ring_center": meta.get("selected_yellow_ring_center"),
                    "confidence": meta.get("confidence", detection.confidence),
                    "prank_detect_reason": meta.get("prank_detect_reason"),
                })
                return 0
            if not self.is_whitelisted(detection, action):
                self.whitelist_rejects += 1
                self.rejected_count += 1
                path = self.save_marked_frame(self.current_img, detection, [action], frame_hash, prefix="rejected")
                self.log({
                    "event": "rejected_by_whitelist",
                    "supervised_live": True,
                    "prank_building_test": allowed_state == "prank_building",
                    "state": detection.state,
                    "rejected": [action],
                    "rois": detection.rois,
                    "path": str(path) if path else None,
                    "blocked_reason": f"outside_{allowed_state}_whitelist",
                    "actual_click_count": self.click_count,
                    "actual_click": False,
                    "matched_yellow_ring": bool(meta.get("matched_yellow_ring")) if allowed_state == "prank_building" else None,
                    "yellow_ring_candidates_count": meta.get("yellow_ring_candidates_count"),
                    "selected_yellow_ring_bbox": meta.get("selected_yellow_ring_bbox"),
                    "selected_yellow_ring_center": meta.get("selected_yellow_ring_center"),
                    "confidence": meta.get("confidence", detection.confidence),
                    "prank_detect_reason": meta.get("prank_detect_reason"),
                })
                return 0
            before_path = self.save_supervised_live_frame(self.current_img, "before", detection, action)
            self.perform_click(action, detection)
            after_img = self.capture_window()
            after_path = self.save_supervised_live_frame(after_img, "after", detection, action)
            matched = meta.get("matched_templates", [])
            stopped = self.click_count >= max(1, int(self.args.max_clicks))
            self.stop_after_action = stopped
            _, x, y, _ = action
            now = time.perf_counter()
            self.last_action_key = (detection.state, int(x), int(y), frame_hash)
            self.last_action_at = now
            self.cooldown_until = now + self.action_cooldown_ms(detection.state) / 1000.0
            if allowed_state == "prank_building":
                self.last_prank_click_at = now
                self.last_prank_click_coord = (int(x), int(y))
                self.last_prank_click_frame_hash = frame_hash
                self.prank_clicked_areas.append((int(x), int(y)))
                self.prank_click_cooldown_until = now + 0.35
                self.cooldown_until = max(self.cooldown_until, self.prank_click_cooldown_until)
            self.log({
                "event": "supervised_live_click",
                "supervised_live": True,
                "prank_building_test": allowed_state == "prank_building",
                "matched_yellow_ring": bool(meta.get("matched_yellow_ring")) if allowed_state == "prank_building" else None,
                "actual_click_count": self.click_count,
                "actual_click": True,
                "clicked_state": detection.state,
                "clicked_coordinate": [int(x), int(y)],
                "matched_template": matched[0] if matched else None,
                "confidence": detection.confidence,
                "blocked_reason": "",
                "yellow_ring_candidates_count": meta.get("yellow_ring_candidates_count"),
                "valid_yellow_ring_candidates_count": meta.get("valid_yellow_ring_candidates_count"),
                "rejected_ui_candidates_count": meta.get("rejected_ui_candidates_count"),
                "selected_yellow_ring_bbox": meta.get("selected_yellow_ring_bbox"),
                "selected_yellow_ring_center": meta.get("selected_yellow_ring_center"),
                "prank_detect_reason": meta.get("prank_detect_reason"),
                "soft_warning_override_for_blind_box": soft_override,
                "stopped_after_max_clicks": stopped,
                "before_path": str(before_path),
                "after_path": str(after_path),
            })
            if allowed_state == "prank_building" and not stopped:
                self.ensure_auto_mode(after_img)
            return 1

        soft_rejected = [a for a in actions if self.is_soft_payment_rejected(a)]
        if soft_rejected:
            self.rejected_count += len(soft_rejected)
            path = self.save_marked_frame(self.current_img, detection, soft_rejected, frame_hash, prefix="soft_payment_rejected")
            self.log({
                "event": "rejected_by_soft_payment_warning",
                "state": detection.state,
                "rejected": soft_rejected,
                "soft_payment_warning": True,
                "rejected_by_soft_payment_warning": True,
                "blocked_reason": "planned_click_intersects_right_paid_roi",
                "warning": self.current_soft_payment_warning,
                "path": str(path) if path else None,
            })
            return 0
        rejected = [a for a in actions if not self.is_whitelisted(detection, a)]
        if rejected:
            self.whitelist_rejects += len(rejected)
            self.rejected_count += len(rejected)
            path = self.save_marked_frame(self.current_img, detection, rejected, frame_hash, prefix="rejected")
            if detection.state == "free_reward" and detection.meta:
                detection.meta["rejected_reason"] = "outside_whitelist"
            self.log({"event": "rejected_by_whitelist", "state": detection.state, "rejected": rejected, "rois": detection.rois, "path": str(path) if path else None})
            return 0
        if self.mode == "dry-run":
            path = self.save_marked_frame(self.current_img, detection, actions, frame_hash, prefix="candidate") if self.args.save_candidates else None
            event = {"event": "dry_run_action", "state": detection.state, "actions": actions, "reason": detection.reason, "path": str(path) if path else None}
            if detection.state == "free_reward" and detection.meta:
                event.update({"free_reward": detection.meta})
                self.free_reward_candidates.append({"actions": actions, "path": str(path) if path else None, **detection.meta})
            self.log(event)
            return 0

        if detection.state == "free_reward":
            self.log({
                "event": "live_action_blocked",
                "state": detection.state,
                "actions": actions,
                "free_reward_click_blocked": True,
                "blocked_reason": "free_reward_live_temporarily_disabled",
            })
            return 0

        if detection.state == "blind_box":
            self.log({
                "event": "live_action_blocked",
                "state": detection.state,
                "actions": actions,
                "blind_box_click_blocked": True,
                "blocked_reason": "blind_box_live_temporarily_disabled",
            })
            return 0

        USER32.SetForegroundWindow(self.window.hwnd)
        time.sleep(0.010)
        done = 0
        for _, x, y, label in actions:
            if self.stop_requested():
                break
            USER32.SetCursorPos(self.window.left + int(x), self.window.top + int(y))
            time.sleep(0.020)
            USER32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, None)
            time.sleep(0.035)
            USER32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, None)
            done += 1
            self.click_count += 1
            self.log({"event": "click", "state": detection.state, "x": int(x), "y": int(y), "label": label})
            time.sleep(0.055 if detection.state == "blind_box" else 0.080)
        now = time.perf_counter()
        primary = detection.actions[0]
        self.last_action_key = (detection.state, primary[1], primary[2], frame_hash)
        self.last_action_at = now
        self.cooldown_until = now + self.action_cooldown_ms(detection.state) / 1000.0
        return done

    def save_unknown(self, img, detection, frame_hash):
        if frame_hash in self.unknown_hashes:
            return
        self.unknown_hashes.add(frame_hash)
        self.unknown_count += 1
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        name = f"{stamp}_{img.shape[1]}x{img.shape[0]}_{detection.state}_{frame_hash}.png"
        path = self.unknown_dir / name
        Image.fromarray(img).save(path)
        self.log({"event": "unknown_frame", "state": detection.state, "hash": frame_hash, "path": str(path), "reason": detection.reason})

    def print_second_summary(self, started_at, last_detection):
        elapsed = time.perf_counter() - started_at
        last = {k: (v[-1] if v else 0.0) for k, v in self.timing.values.items()}
        print(
            f"t={elapsed:6.1f}s state={last_detection.state:<15} "
            f"clicks={self.click_count:<3} unknown={self.unknown_count:<3} "
            f"cap={last.get('capture_ms', 0):6.1f}ms det={last.get('detect_ms', 0):6.1f}ms "
            f"act={last.get('action_ms', 0):6.1f}ms loop={last.get('loop_ms', 0):6.1f}ms"
        )

    def run(self):
        if self.args.commander_live:
            return self.run_commander()
        self.window = self.find_window()
        if not self.window:
            raise SystemExit("NO_GAME_WINDOW: no Chrome window title matched G123/shinchan/h5.g123.jp")
        self.calibrate_startup()

        print(f"target={self.window.title!r} rect={self.window.left},{self.window.top},{self.window.right},{self.window.bottom} mode={self.mode} safe_mode={self.safe_mode}")
        if self.safe_mode:
            print("SAFE_MODE: clicks disabled; reasons=" + "; ".join(self.safe_mode_reasons))
        if self.args.supervised_live and self.mode == "live":
            try:
                self.ensure_auto_mode()
            except Exception as exc:
                self.log({"event": "auto_mode_check_error", "auto_mode_check": True, "blocked_reason": str(exc)})
        start = time.perf_counter()
        end = start + self.args.seconds
        next_summary = start + 1.0
        last_detection = Detection("startup")

        while time.perf_counter() < end:
            if self.stop_requested():
                print("STOPPED_BY_ESC")
                break
            self.update_window_rect()
            if not self.window:
                print("WINDOW_LOST: stopping")
                break
            if not self.window_size_ok():
                self.safe_mode = True
                reason = f"window size changed to {self.window.width}x{self.window.height}"
                if reason not in self.safe_mode_reasons:
                    self.safe_mode_reasons.append(reason)
                    self.log({"event": "safe_mode_entered", "reasons": self.safe_mode_reasons})

            loop_start = time.perf_counter()
            capture_start = time.perf_counter()
            img = self.capture_window()
            self.current_img = img
            capture_ms = (time.perf_counter() - capture_start) * 1000.0
            self.maybe_capture_manual_sample(img)

            detect_start = time.perf_counter()
            self.current_bounds = self.get_game_bounds(img)
            self.current_shape = img.shape
            detection = self.detect(img)
            detect_ms = (time.perf_counter() - detect_start) * 1000.0
            self.state_counts[detection.state] += 1
            if detection.state == self.last_state:
                self.state_streak += 1
            else:
                self.last_state = detection.state
                self.state_streak = 1
            if detection.state in {"safe_idle", "blind_box", "free_reward"} and self.prank_clicked_areas:
                self.log({
                    "event": "prank_clicked_areas_reset",
                    "state": detection.state,
                    "cleared_count": len(self.prank_clicked_areas),
                    "reason": "left_prank_building_screen",
                })
                self.prank_clicked_areas.clear()

            frame_hash = self.dhash(img)
            if detection.state == "unknown":
                self.save_unknown(img, detection, frame_hash)
            if detection.state == "payment_guard":
                self.payment_blocks += 1
                path = self.save_marked_frame(img, detection, detection.actions, frame_hash, prefix="payment_guard")
                self.log({"event": "payment_guard", "state": detection.state, "meta": detection.meta, "rois": detection.rois, "path": str(path) if path else None})
            if detection.state == "blind_box":
                path = self.save_marked_frame(img, detection, (), frame_hash, prefix="blind_box_candidate")
                if path:
                    meta = detection.meta or {}
                    self.log({
                        "event": "blind_box_candidate",
                        "state": detection.state,
                        "blind_box_candidate": True,
                        "blind_box_candidate_only": True,
                        "planned_click": bool(meta.get("planned_click")),
                        "blocked_reason": meta.get("blocked_reason", ""),
                        "template_count": meta.get("template_count", 0),
                        "matched_templates": meta.get("matched_templates", []),
                        "reason": detection.reason,
                        "rois": detection.rois,
                        "path": str(path),
                    })
            if self.current_soft_payment_warning:
                soft_detection = Detection(
                    "soft_payment_warning",
                    confidence=0.0,
                    reason=self.current_soft_payment_warning["soft_payment_reason"],
                    rois=self.current_soft_payment_warning["rois"],
                    meta=self.current_soft_payment_warning,
                )
                path = self.save_marked_frame(img, soft_detection, (), frame_hash, prefix="soft_payment_warning")
                self.log({
                    "event": "soft_payment_warning",
                    "soft_payment_warning": True,
                    "soft_payment_reason": self.current_soft_payment_warning["soft_payment_reason"],
                    "suspicious_roi": self.current_soft_payment_warning["suspicious_roi"],
                    "features": self.current_soft_payment_warning["features"],
                    "path": str(path) if path else None,
                })

            if self.args.supervised_live and self.mode == "live" and detection.state == "safe_idle":
                now_auto = time.perf_counter()
                if now_auto - self.last_auto_check_at >= 1.0:
                    self.last_auto_check_at = now_auto
                    try:
                        self.ensure_auto_mode(img)
                    except Exception as exc:
                        self.log({"event": "auto_mode_check_error", "auto_mode_check": True, "blocked_reason": str(exc)})

            action_start = time.perf_counter()
            if self.should_act(detection, frame_hash):
                self.execute_actions(detection, frame_hash)
                if self.stop_after_action:
                    print("STOPPED_AFTER_MAX_CLICKS")
                    break
            action_ms = (time.perf_counter() - action_start) * 1000.0
            loop_ms = (time.perf_counter() - loop_start) * 1000.0
            self.timing.add(capture_ms=capture_ms, detect_ms=detect_ms, action_ms=action_ms, loop_ms=loop_ms)
            if loop_ms > self.loop_budget_ms:
                slowest = max(
                    (("capture_ms", capture_ms), ("detect_ms", detect_ms), ("action_ms", action_ms)),
                    key=lambda item: item[1],
                )
                self.timing.slow_loops.append({"loop_ms": loop_ms, "slowest": slowest[0], "slowest_ms": slowest[1], "state": detection.state})

            now = time.perf_counter()
            if now >= next_summary:
                self.print_second_summary(start, detection)
                next_summary = now + 1.0

            last_detection = detection
            target_ms = self.active_ms if detection.state in {"facebook_popup", "blind_box", "prank_building", "free_reward"} else self.idle_ms
            sleep_s = max(0.0, target_ms / 1000.0 - (time.perf_counter() - loop_start))
            if sleep_s:
                time.sleep(min(sleep_s, 0.250))

        self.print_final_summary()

    def print_final_summary(self):
        print("=== summary ===")
        print("states=" + json.dumps(dict(self.state_counts), ensure_ascii=False, sort_keys=True))
        print(f"clicks={self.click_count}")
        print(f"payment_blocks={self.payment_blocks}")
        print(f"whitelist_rejects={self.whitelist_rejects}")
        print(f"unknown_frames={self.unknown_count}")
        print(f"dry_run_candidates={self.candidate_count}")
        for key, data in sorted(self.timing.summary().items()):
            print(
                f"{key}: avg={data['avg']:.2f}ms max={data['max']:.2f}ms "
                f"p50={data['p50']:.2f}ms p95={data['p95']:.2f}ms"
            )
        if self.timing.slow_loops:
            print(f"slow_loops_over_{self.loop_budget_ms:.0f}ms={len(self.timing.slow_loops)}")
            for item in self.timing.slow_loops[:10]:
                print(
                    f"slow_loop state={item['state']} loop={item['loop_ms']:.1f}ms "
                    f"bottleneck={item['slowest']}:{item['slowest_ms']:.1f}ms"
                )
        else:
            print(f"slow_loops_over_{self.loop_budget_ms:.0f}ms=0")
        print(f"unknown_dir={self.unknown_dir}")
        print(f"candidate_dir={self.candidate_dir}")
        print(f"jsonl={self.jsonl_path}")
        self.write_report()

    def write_report(self):
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.log_dir / f"dry_run_report_{stamp}.txt"
        timing = self.timing.summary().get("loop_ms", {})
        lines = [
            "Shinchan dry-run/live validation report",
            f"timestamp={datetime.now().isoformat(timespec='seconds')}",
            f"mode={self.mode}",
            f"safe_mode={self.safe_mode}",
            f"safe_mode_reasons={self.safe_mode_reasons}",
            "states=" + json.dumps(dict(self.state_counts), ensure_ascii=False, sort_keys=True),
            "planned_clicks=" + json.dumps(dict(self.planned_counts), ensure_ascii=False, sort_keys=True),
            f"actual_clicks={self.click_count}",
            f"payment_guard_blocks={self.payment_blocks}",
            f"whitelist_rejects={self.whitelist_rejects}",
            f"unknown_unique_frames={self.unknown_count}",
            f"dry_run_candidates={self.candidate_count}",
            f"loop_ms_avg={timing.get('avg', 0):.2f}",
            f"loop_ms_p50={timing.get('p50', 0):.2f}",
            f"loop_ms_p95={timing.get('p95', 0):.2f}",
            f"loop_ms_max={timing.get('max', 0):.2f}",
            f"slow_loops_over_{self.loop_budget_ms:.0f}ms={len(self.timing.slow_loops)}",
            "free_reward_candidates=" + json.dumps(self.free_reward_candidates[-100:], ensure_ascii=False, default=str),
            f"candidate_dir={self.candidate_dir}",
            f"unknown_dir={self.unknown_dir}",
            f"jsonl={self.jsonl_path}",
        ]
        paths = sorted(self.candidate_dir.glob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]
        lines.append("suggested_manual_review=")
        lines.extend(str(p) for p in paths)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"report={path}")


def parse_args():
    parser = argparse.ArgumentParser(description="Local rule-based Shinchan G123 semi-auto controller.")
    parser.add_argument("--mode", choices=("dry-run", "live"), default="dry-run")
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument("--idle-ms", type=int, default=420)
    parser.add_argument("--active-ms", type=int, default=80)
    parser.add_argument("--loop-budget-ms", type=float, default=420.0)
    parser.add_argument("--min-width", type=int, default=700)
    parser.add_argument("--min-height", type=int, default=700)
    parser.add_argument("--max-width", type=int, default=2200)
    parser.add_argument("--max-height", type=int, default=1600)
    parser.add_argument("--log-dir", default="logs")
    parser.add_argument("--safe-mode", action="store_true", help="Force no-click mode even in live.")
    parser.add_argument("--expected-width", type=int, default=0)
    parser.add_argument("--expected-height", type=int, default=0)
    parser.add_argument("--save-candidates", action="store_true")
    parser.add_argument("--candidate-dir", default="logs/dry_run_candidates")
    parser.add_argument("--supervised-live", action="store_true", help="Allow one supervised blind_box live click only.")
    parser.add_argument("--enable-prank-live", action="store_true", help="In supervised live, allow one prank_building yellow-ring click instead of blind_box.")
    parser.add_argument("--enable-blind-box-live", action="store_true", help="In supervised live, allow blind_box template-matched clicks only.")
    parser.add_argument("--auto-supervised-live", action="store_true", help="In supervised live, automatically allow prank_building or blind_box based on detected screen.")
    parser.add_argument("--max-clicks", type=int, default=1, help="Maximum actual clicks in supervised live mode.")
    parser.add_argument("--commander-live", action="store_true", help="Run continuously with the safe scene dispatcher until ESC is held.")
    parser.add_argument("--test-seconds", type=float, default=0.0, help="Commander validation limit; 0 means persistent.")
    return parser.parse_args()


if __name__ == "__main__":
    ShinchanBot(parse_args()).run()
