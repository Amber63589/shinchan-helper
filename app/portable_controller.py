"""Portable local controller. No model, network, credentials, or game client API."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass, replace
from datetime import datetime
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import threading
import time
from types import SimpleNamespace

import numpy as np
from PIL import Image

from fast_detector import FastDetector
from event_screens import EventDetector, NinjaDetector, EVENT_ACTIONS
from browser_registry import matches_browser
from shinchan_auto import (
    BITMAPINFO, RECT, Bounds, Detection, GDI32, USER32,
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP,
)

KEYEVENTF_KEYUP = 0x0002
VK_CONTROL = 0x11
VK_R = 0x52


ALLOWED = {
    "event_popup": "event_close",
    "main_go": "go_hold", "main_auto": "auto_stop", "blind_box": "blind_box",
    "prank_building": "yellow_ring", "jail_dice": "jail_die",
    "brown_dice": "brown_die", "purple_collection": "purple_collect",
    "reward_claim": "blue_claim", "profile_popup": "profile_close",
    "target_switch_popup": "target_switch_close",
    "target_switch_open": "target_switch_open",
    "activity_next_page": "activity_next_page",
    "reward_card_popup": "reward_card", "safe_close_popup": "safe_close",
    "confirm_popup": "confirm",
    "firework_continue": "firework_continue",
    "firework_close": "firework_close",
    "fruit_box": "fruit_box",
}
ALLOWED.update(EVENT_ACTIONS)
ACTIVE_INTERVAL = 0.10
IDLE_INTERVAL = 0.50
MAX_IDLE_INTERVAL = 1.00
PRANK_RETRY_INTERVAL = 8.0
BLIND_RETRY_INTERVAL = 3.0
CONFIRM_NOTICE_INTERVAL = 10.0
MAX_FRAME_AGE = 2.50


@dataclass(frozen=True)
class FrameStamp:
    hwnd: int
    rect: tuple[int, int, int, int]
    dpi: int
    generation: int
    sequence: int
    captured_at: float


@dataclass(frozen=True)
class InputResult:
    sent: bool
    completed: bool


@dataclass(frozen=True)
class GameWindow:
    hwnd: int
    rect: tuple[int, int, int, int]
    dpi: int = 96
    browser: str = ""
    pid: int = 0
    title: str = ""

    @property
    def scale(self):
        return self.dpi / 96.0

    @property
    def logical_size(self):
        left, top, right, bottom = self.rect
        return round((right - left) / self.scale), round((bottom - top) / self.scale)


class WindowsIO:
    """Foreground-only desktop boundary, with one reusable GDI capture buffer."""

    def __init__(self):
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        USER32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        USER32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        if not USER32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4)):
            raise RuntimeError("此 Windows 不支援必要的螢幕縮放辨識，請使用更新的 Windows 10／11")
        USER32.GetForegroundWindow.restype = wintypes.HWND
        USER32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        USER32.GetClassNameW.restype = ctypes.c_int
        USER32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        USER32.GetWindowThreadProcessId.restype = wintypes.DWORD
        USER32.IsIconic.argtypes = [wintypes.HWND]
        USER32.IsIconic.restype = wintypes.BOOL
        USER32.IsWindow.argtypes = [wintypes.HWND]
        USER32.IsWindow.restype = wintypes.BOOL
        USER32.WindowFromPoint.argtypes = [wintypes.POINT]
        USER32.WindowFromPoint.restype = wintypes.HWND
        USER32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        USER32.GetAncestor.restype = wintypes.HWND
        self.kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        self.kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.CloseHandle.restype = wintypes.BOOL
        USER32.GetDpiForWindow.argtypes = [wintypes.HWND]
        USER32.GetDpiForWindow.restype = wintypes.UINT
        USER32.SetForegroundWindow.argtypes = [wintypes.HWND]
        USER32.SetForegroundWindow.restype = wintypes.BOOL
        USER32.IsWindowVisible.argtypes = [wintypes.HWND]
        USER32.IsWindowVisible.restype = wintypes.BOOL
        # ULONG_PTR is missing from some Python wintypes builds; c_size_t is
        # the ABI-equivalent pointer-sized fourth parameter on Windows.
        USER32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
        USER32.keybd_event.restype = None
        self.enum_callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        USER32.EnumWindows.argtypes = [self.enum_callback, wintypes.LPARAM]
        USER32.EnumWindows.restype = wintypes.BOOL
        GDI32.GdiFlush.argtypes = []
        GDI32.GdiFlush.restype = wintypes.BOOL
        self.screen_dc = self.mem_dc = self.bitmap = self.old_bitmap = None
        self.bits = ctypes.c_void_p()
        self.size = None

    def game_window(self):
        return self.inspect_window(self.foreground())

    def foreground(self):
        return int(USER32.GetForegroundWindow() or 0)

    def session_exists(self, window):
        if not USER32.IsWindow(window.hwnd):
            return False
        pid = wintypes.DWORD()
        USER32.GetWindowThreadProcessId(window.hwnd, ctypes.byref(pid))
        return pid.value == window.pid

    def game_windows(self):
        windows = []
        @self.enum_callback
        def collect(hwnd, _):
            if USER32.IsWindowVisible(hwnd):
                window = self.inspect_window(hwnd)
                if window:
                    windows.append(window)
            return True
        if not USER32.EnumWindows(collect, 0):
            raise RuntimeError("無法列出遊戲視窗")
        return windows

    def activate(self, window, expected_foreground):
        # Never send shortcut keys or force focus via another process/thread.
        before = self.foreground()
        fresh = self.inspect_window(window.hwnd)
        self.last_activation = dict(target=window.hwnd, before=before, expected=expected_foreground)
        if before != expected_foreground or fresh is None or fresh.browser != window.browser or fresh.pid != window.pid:
            self.last_activation.update(result=False, reason="focus_or_target_changed")
            return False
        accepted = bool(USER32.SetForegroundWindow(window.hwnd))
        after = self.foreground()
        self.last_activation.update(result=accepted, after=after, reason="requested")
        actual = self.game_window()
        return actual is not None and actual.hwnd == window.hwnd and actual.browser == window.browser and actual.pid == window.pid

    def inspect_window(self, hwnd):
        if not hwnd or USER32.IsIconic(hwnd):
            return None
        title = ctypes.create_unicode_buffer(512)
        name = ctypes.create_unicode_buffer(128)
        USER32.GetWindowTextW(hwnd, title, len(title))
        USER32.GetClassNameW(hwnd, name, len(name))
        lowered_title = title.value.lower()
        has_game_name = any(s in lowered_title for s in ("shinchan", "蠟筆小新", "クレヨンしんちゃん"))
        has_game_host = "g123" in lowered_title or "h5.g123.jp" in lowered_title
        if not has_game_name or not has_game_host:
            return None
        pid = wintypes.DWORD()
        USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        handle = self.kernel.OpenProcess(0x1000, False, pid.value)
        if not handle:
            return None
        try:
            path = ctypes.create_unicode_buffer(32768)
            length = wintypes.DWORD(len(path))
            if not self.kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(length)):
                return None
            browser = Path(path.value).name.lower()
            if not matches_browser(browser, name.value):
                return None
        finally:
            self.kernel.CloseHandle(handle)
        rect = RECT()
        if not USER32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        return GameWindow(int(hwnd), (rect.left, rect.top, rect.right, rect.bottom),
                          USER32.GetDpiForWindow(hwnd) or 96, browser, pid.value, title.value)

    def key_down(self, key):
        return bool(USER32.GetAsyncKeyState(key) & 0x8000)

    def capture(self, window):
        left, top, right, bottom = window.rect
        width, height = right - left, bottom - top
        if width <= 0 or height <= 0 or width * height > 16_000_000:
            raise ValueError("遊戲視窗尺寸超出可處理範圍")
        if self.size != (width, height):
            self.close()
            self.screen_dc = USER32.GetDC(0)
            self.mem_dc = GDI32.CreateCompatibleDC(self.screen_dc)
            info = BITMAPINFO()
            info.bmiHeader.biSize = ctypes.sizeof(info.bmiHeader)
            info.bmiHeader.biWidth = width
            info.bmiHeader.biHeight = -height
            info.bmiHeader.biPlanes = 1
            info.bmiHeader.biBitCount = 32
            self.bitmap = GDI32.CreateDIBSection(self.screen_dc, ctypes.byref(info), 0,
                                                ctypes.byref(self.bits), None, 0)
            if not self.screen_dc or not self.mem_dc or not self.bitmap or not self.bits.value:
                self.close()
                raise RuntimeError("無法建立畫面擷取緩衝區")
            self.old_bitmap = GDI32.SelectObject(self.mem_dc, self.bitmap)
            if not self.old_bitmap or self.old_bitmap == ctypes.c_void_p(-1).value:
                self.old_bitmap = None
                self.close()
                raise RuntimeError("無法選取畫面擷取緩衝區")
            self.size = (width, height)
        if not GDI32.BitBlt(self.mem_dc, 0, 0, width, height, self.screen_dc, left, top, 0x00CC0020):
            raise RuntimeError("無法讀取遊戲畫面")
        if not GDI32.GdiFlush():
            raise RuntimeError("畫面擷取未完成，已停止讀取")
        data = (ctypes.c_ubyte * (width * height * 4)).from_address(self.bits.value)
        frame = np.ctypeslib.as_array(data).reshape(height, width, 4)[:, :, 2::-1].copy()
        if window.dpi != 96:
            frame = np.asarray(Image.fromarray(frame).resize(window.logical_size, Image.Resampling.BILINEAR))
        return frame

    def emit(self, window, action, cancelled):
        if cancelled() or self.game_window() != window:
            return InputResult(False, False)
        kind, x, y, _ = action
        point = wintypes.POINT(window.rect[0] + round(x * window.scale),
                               window.rect[1] + round(y * window.scale))
        hit = USER32.WindowFromPoint(point)
        if not hit or USER32.GetAncestor(hit, 2) != window.hwnd:
            return InputResult(False, False)
        if not USER32.SetCursorPos(point.x, point.y):
            return InputResult(False, False)
        if cancelled() or self.game_window() != window:
            return InputResult(False, False)
        USER32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, None)
        try:
            deadline = time.perf_counter() + (2.0 if kind == "hold" else 0.035)
            while time.perf_counter() < deadline:
                if cancelled() or self.game_window() != window:
                    return InputResult(True, False)
                time.sleep(0.01)
        finally:
            USER32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, None)
        return InputResult(True, True)

    def refresh(self, window, cancelled):
        """Refresh only the verified foreground browser window."""
        if cancelled() or self.game_window() != window:
            return False
        USER32.keybd_event(VK_CONTROL, 0, 0, 0)
        try:
            if cancelled() or self.game_window() != window:
                return False
            USER32.keybd_event(VK_R, 0, 0, 0)
        finally:
            USER32.keybd_event(VK_R, 0, KEYEVENTF_KEYUP, 0)
            USER32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
        return True

    def close(self):
        if self.old_bitmap and self.mem_dc:
            GDI32.SelectObject(self.mem_dc, self.old_bitmap)
        if self.bitmap:
            GDI32.DeleteObject(self.bitmap)
        if self.mem_dc:
            GDI32.DeleteDC(self.mem_dc)
        if self.screen_dc:
            USER32.ReleaseDC(0, self.screen_dc)
        self.screen_dc = self.mem_dc = self.bitmap = self.old_bitmap = None
        self.size = None


def data_directory():
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        base = str(Path.home() / "AppData" / "Local")
    return Path(base) / "ShinchanHelper"


def detector_for(directory, mode='general'):
    if mode not in {'general','ninja'}:
        raise ValueError('Unknown operation mode')
    detector_class = NinjaDetector if mode == 'ninja' else EventDetector
    return detector_class(SimpleNamespace(
        mode="dry-run", idle_ms=500, active_ms=100, loop_budget_ms=100,
        safe_mode=True, log_dir=str(directory), candidate_dir=str(directory / "candidates"),
    ))


def allowed_action(detection, action, bounds, shape):
    """Fail closed for unknown scenes, labels, coordinates, and mismatched ROIs."""
    target_action = (detection.state == "target_switch_popup"
                     and action[3] in {"target_random_select", "target_random_refresh"}
                     and any(name == action[3] for name, *_ in detection.rois))
    if bounds.width <= 0 or (ALLOWED.get(detection.state) != action[3] and not target_action):
        return False
    kind, x, y, _ = action
    if kind != ("hold" if detection.state == "main_go" else "click"):
        return False
    h, w = shape[:2]
    if not (bounds.left < x < bounds.right and 0 <= x < w and h * 0.20 < y < h):
        return False
    if not any(x1 <= x <= x2 and y1 <= y <= y2 for _, x1, y1, x2, y2 in detection.rois):
        return False
    if detection.state in EVENT_ACTIONS:
        if detection.state == 'known_promo_decline':
            # Right-side decline only. Never authorize the adjacent price button.
            return (action in detection.actions and bounds.left+bounds.width*.60 < x < bounds.left+bounds.width*.83
                    and h*.80 < y < h*.94)
        if detection.state == 'known_promo_abandon_confirm':
            # The second confirmation has both a blue return button and a red
            # abandon button. Authorize only the matched right-side red button.
            return (action in detection.actions
                    and bounds.left+bounds.width*.515 < x < bounds.left+bounds.width*.78
                    and h*.696 < y < h*.753)
        if detection.state == 'known_share_close':
            if any(name == 'share_close_compact' for name, *_ in detection.rois):
                return (action in detection.actions and bounds.left+bounds.width*.74 < x < bounds.left+bounds.width*.79
                        and h*.49 < y < h*.54)
            return (action in detection.actions and bounds.left+bounds.width*.80 < x < bounds.left+bounds.width*.90
                    and h*.48 < y < h*.55)
        if detection.state == 'known_facebook_dismiss':
            return (action in detection.actions and bounds.left+bounds.width*.46 < x < bounds.left+bounds.width*.54
                    and h*.98 < y < h*.995)
        return (action in detection.actions and bounds.left+bounds.width*.30 < x < bounds.left+bounds.width*.70
                and h*.76 < y < h*.995)
    if detection.state == "blind_box":
        return bounds.left + 10 < x < bounds.right - 10 and h * 0.54 <= y < h * 0.98
    if detection.state == "main_auto":
        return (bool((detection.meta or {}).get('auto_stalled'))
                and action in detection.actions
                and bounds.left+bounds.width*.30 < x < bounds.left+bounds.width*.70
                and h*.72 < y < h*.94)
    if detection.state == "event_popup":
        top_right=(bounds.left+bounds.width*.70 < x < bounds.right-bounds.width*.025
                   and h*.22 < y < h*.48)
        bottom_center=(bounds.left+bounds.width*.40 < x < bounds.left+bounds.width*.60
                       and h*.78 < y < h*.98)
        return action in detection.actions and (top_right or bottom_center)
    if detection.state == "target_switch_open":
        return (bounds.left + bounds.width*.20 < x < bounds.right - bounds.width*.20
                and h*.90 < y < h*.98 and action in detection.actions)
    if detection.state == "target_switch_popup":
        if action[3] == "target_random_refresh":
            return (bounds.left + bounds.width*.81 < x < bounds.left + bounds.width*.94
                    and h*.375 < y < h*.46
                    and any(name == "target_random_refresh" and x1 <= x <= x2 and y1 <= y <= y2
                            for name, x1, y1, x2, y2 in detection.rois))
        if action[3] == "target_random_select":
            return (bounds.left + bounds.width*.20 < x < bounds.left + bounds.width*.78
                    and h*.365 < y < h*.465 and action in detection.actions)
        return action[3] == "target_switch_close"
    if detection.state == "reward_claim":
        if (detection.meta or {}).get("reward_layout") in {"single", "dimmed_reward"}:
            return (bounds.left + bounds.width * .40 <= x <= bounds.left + bounds.width * .60
                    and y >= h * .84 and action in detection.actions)
        return x >= bounds.left + bounds.width * 0.50 and y >= h * 0.84
    if detection.state == "confirm_popup":
        return (bounds.left+bounds.width*.46 < x < bounds.left+bounds.width*.54
                and h*.72 < y < h*.84 and action in detection.actions)
    if detection.state == "firework_continue":
        return (bounds.left+bounds.width*.50 < x < bounds.left+bounds.width*.78
                and h*.74 < y < h*.86 and action in detection.actions)
    if detection.state == "firework_close":
        return (bounds.left+bounds.width*.80 < x < bounds.left+bounds.width*.96
                and h*.15 < y < h*.27 and action in detection.actions)
    if detection.state == "fruit_box":
        return (bounds.left+bounds.width*.08 < x < bounds.left+bounds.width*.92
                and h*.70 < y < h*.86 and action in detection.actions
                and any(name == "fruit_box" and x1 <= x <= x2 and y1 <= y <= y2
                        for name, x1, y1, x2, y2 in detection.rois))
    if detection.state == "reward_card_popup":
        if any(name == 'get_dismiss_side' for name, *_ in detection.rois):
            return (action in detection.actions
                    and bounds.left+bounds.width*.83 < x < bounds.left+bounds.width*.89
                    and h*.70 < y < h*.79)
        return (bounds.left + bounds.width*.25 < x < bounds.left + bounds.width*.75
                and h*.25 < y < h*.82 and action in detection.actions)
    if detection.state == "safe_close_popup":
        return (bounds.left + bounds.width*.40 < x < bounds.left + bounds.width*.60
                and h*.87 < y < h*.995 and action in detection.actions)
    if detection.state == "prank_building":
        meta = detection.meta or {}
        if meta.get("ring_geometry"):
            return (bounds.left + 30 < x < bounds.right - 30 and h * 0.24 < y < h * 0.82
                    and (x, y) in meta.get("rings", ()))
        return bounds.left + 150 < x < bounds.right - 150 and h * 0.24 < y < h * 0.70
    if detection.state in {"brown_dice", "purple_collection"}:
        return (bounds.left + bounds.width * .30 < x < bounds.right - bounds.width * .30
                and h * .74 < y < h * .95 and action in detection.actions)
    return bounds.left + 45 < x < bounds.right - 45


def target_patch(img, action):
    _, x, y, _ = action
    return FastDetector.crop(img, x - 48, y - 48, x + 48, y + 48).copy()


def target_changed(before, after, blind_box=False):
    if before.size == 0 or before.shape != after.shape:
        return False
    delta = np.abs(before.astype(np.int16) - after.astype(np.int16))
    changed = float(delta.mean()) >= 8 and float(np.any(delta >= 18, axis=2).mean()) >= 0.08
    if blind_box:
        pink_before = float(FastDetector.color_mask(before, "pink").mean())
        pink_after = float(FastDetector.color_mask(after, "pink").mean())
        return changed and pink_before >= 0.08 and pink_after < pink_before * 0.6
    return changed


def target_proximity(state, bounds):
    """Return a logical-pixel exclusion radius for the current game column."""
    if state == "prank_building":
        # A 48px square is too large after a 200% monitor scale: adjacent
        # candy rings can be closer than that. Keep enough room for detector
        # jitter while using the game's actual logical width.
        return max(14.0, min(32.0, bounds.width * 0.06))
    if state == "blind_box":
        return max(16.0, min(28.0, bounds.width * 0.05))
    return max(16.0, min(48.0, bounds.width * 0.095))


class Controller:
    def __init__(self, dry_run=False, *, io=None, detector=None):
        self.dry_run = dry_run
        self.io = io
        self.detector = detector
        self.stop_event = threading.Event()
        self.pause_event = threading.Event()
        self._lock = threading.Lock()
        self._status = dict(state="ready", detail="準備啟動", clicks=0, running=False,
                            capture_ms=0.0, detect_ms=0.0, loop_ms=0.0)
        self._logged_state = None
        self.window = None
        self.selected_hwnd = None
        self.rect_streak = 0
        self.scene = None
        self.scene_streak = 0
        self.pending = None
        self.target_switch_phase = None
        self.target_switch_phase_at = 0.0
        self.target_switch_close_attempts = 0
        self.target_switch_completed = False
        self.target_switch_repeat_after = 0.0
        self.completed_rounds = 0
        self.last_f8 = False
        self.logger = None
        self._last_throttled_key = None
        self._throttled_count = 0
        self._last_throttled_at = 0.0
        self.previous_scene = None
        self.last_detection_reason = ""
        self.last_action = None
        self.last_frame = None
        self.frame_sequence = 0
        self.window_generation = 0
        self.last_frame_stamp = None
        self.max_frame_age = MAX_FRAME_AGE
        self.fresh_rings = ()
        self.prank_active = False
        self.prank_interrupted = False
        self.auto_observation = None
        from ninja_flow import NinjaFlow
        self.ninja = NinjaFlow(lambda event: self.record(event)) if isinstance(detector, NinjaDetector) else None

    def auto_stalled(self, now, detection, frame, bounds, window):
        """User-approved periodic AUTO restart, not pawn-motion detection.

        Browser round trips and animation do not erase elapsed time. A fresh
        AUTO detection is still required; unknown/event scenes reset the timer.
        """
        if (detection.state != 'main_auto' or self.pending is not None
                or bounds.width <= 0 or not (detection.meta or {}).get('center')):
            self.auto_observation = None
            return False
        layout=(window.logical_size,window.dpi,bounds.left,bounds.right)
        old=self.auto_observation
        changed=(old is None or old['layout'] != layout or now < old['last'])
        if changed:
            self.auto_observation=dict(layout=layout,since=now,last=now)
            return False
        old['last']=now
        return now-old['since'] >= 120

    def snapshot(self):
        with self._lock:
            return self._status.copy()

    def status(self, state, detail, **values):
        changed = False
        with self._lock:
            changed = state != self._logged_state
            self._logged_state = state
            self._status.update(state=state, detail=detail, **values)
        if changed:
            self.record({"event": "status_changed", "state": state, "detail": detail})

    def cancelled(self):
        # F8 pressed during a hold must pause immediately, even before next tick.
        if self.io.key_down(0x77) and not self.last_f8:
            self.pause_event.set()
            self.last_f8 = True
        if self.io.key_down(0x1B):
            self.stop_event.set()
        return self.stop_event.is_set() or self.pause_event.is_set()

    def wait_for_start(self, seconds=3.0):
        deadline = time.perf_counter() + seconds
        while time.perf_counter() < deadline:
            self.cancelled()
            if self.stop_event.is_set():
                return False
            self.stop_event.wait(min(0.05, max(0, deadline - time.perf_counter())))
        return not self.stop_event.is_set()

    def record(self, event):
        if not self.logger:
            return
        name = event.get("event")
        now = time.perf_counter()
        if name in {"unknown_scene", "stalled_confirmation"}:
            key = (name, event.get("state"), event.get("reason"))
            if key == self._last_throttled_key and now - self._last_throttled_at < 15.0:
                self._throttled_count += 1
                return
            if self._throttled_count > 0:
                event = {**event, "suppressed_count": self._throttled_count}
            self._last_throttled_key = key
            self._throttled_count = 0
            self._last_throttled_at = now
        elif self._throttled_count > 0:
            self.logger.info(json.dumps({
                "time": datetime.now().isoformat(),
                "event": "throttled_events_summary",
                "suppressed_count": self._throttled_count,
            }, ensure_ascii=False))
            self._last_throttled_key = None
            self._throttled_count = 0
        self.logger.info(json.dumps({"time": datetime.now().isoformat(), **event}, ensure_ascii=False))

    def scene_event(self, event, detection, action=None):
        self.record({'event':event, 'state':detection.state,
                     'x':None if action is None else action[1],
                     'y':None if action is None else action[2],
                     'pending':(self.pending or {}).get('state'),
                     'reason':detection.reason})

    def break_confirmation(self):
        self.last_frame_stamp = None
        if self.target_switch_phase:
            self.record({"event": "target_switch_sequence_revalidated", "reason": "focus_or_pause"})
            self.target_switch_phase_at = time.perf_counter()
            self.scene_streak = 0
        if self.ninja is not None:
            self.ninja.suspend()
        if self.pending:
            self.pending["candidate"] = None
            self.pending["retry_patch"] = None

    def _emit_fresh(self, window, action, stamp=None, *, now=None):
        """Reject stale or layout-mismatched frames before emitting input."""
        active_stamp = self.last_frame_stamp if stamp is None else stamp
        if active_stamp is None:
            self.record({"event": "stale_frame_blocked", "reason": "missing_stamp",
                         "action": action[3] if len(action) >= 4 else None})
            return InputResult(False, False)
        if (active_stamp.generation != self.window_generation
                or active_stamp.hwnd != window.hwnd
                or active_stamp.rect != window.rect
                or active_stamp.dpi != window.dpi):
            self.record({"event": "stale_frame_blocked", "reason": "window_layout_changed",
                         "sequence": active_stamp.sequence,
                         "action": action[3] if len(action) >= 4 else None})
            return InputResult(False, False)
        check_now = time.perf_counter() if now is None else now
        age = check_now - active_stamp.captured_at
        if age < 0 or age > self.max_frame_age:
            self.record({"event": "stale_frame_blocked", "reason": "frame_expired",
                         "sequence": active_stamp.sequence,
                         "age_ms": round(age * 1000, 1),
                         "action": action[3] if len(action) >= 4 else None})
            return InputResult(False, False)
        return self.io.emit(window, action, self.cancelled)

    def retry_unconfirmed(self, now, measurements, detection=None, bounds=None, frame=None):
        """Retry only after the same target is freshly re-detected and stable."""
        pending = self.pending
        retry_states = {"blind_box", "prank_building", "brown_dice", "purple_collection",
                        "profile_popup", "target_switch_popup", "event_popup",
                        "target_switch_open", "activity_next_page", "reward_claim", "reward_card_popup",
                        "main_go", "jail_dice", "safe_close_popup", "confirm_popup",
                        "firework_continue", "firework_close", "fruit_box"}
        retry_states.update(set(EVENT_ACTIONS)-{'known_flight_start'})
        if not pending or pending["state"] not in retry_states:
            return False
        state = pending["state"]
        if (state == 'reward_card_popup' and
                (detection is None or not any(name == 'get_dismiss_side'
                 for name, *_ in detection.rois))):
            return False # Only the verified blank-side GET prompts may retry.
        is_blind = state == "blind_box"
        is_prank = state == "prank_building"
        is_special = state in {"brown_dice", "purple_collection"}
        names = {
            "blind_box": "盲盒", "prank_building": "搗蛋黃圈",
            "brown_dice": "褐色骰子", "purple_collection": "紫色收集按鈕",
            "profile_popup": "人物資訊關閉", "target_switch_popup": "目標清單關閉",
            "target_switch_open": "切換目標",
            "event_popup": "活動關閉", "activity_next_page": "下一頁",
            "reward_claim": "領取", "main_go": "GO", "jail_dice": "監獄骰子",
            "safe_close_popup": "表情視窗關閉", "confirm_popup": "確定",
            "firework_continue": "煙火挑戰繼續", "firework_close": "煙火挑戰關閉",
            "fruit_box": "水果箱子",
        }
        name = names.get(state, '已確認活動按鈕')
        interval = (BLIND_RETRY_INTERVAL if is_blind else
                    PRANK_RETRY_INTERVAL if is_prank else 3.0 if is_special else 15.0)
        if state == "target_switch_open":
            interval = 5.0
        elapsed = now - pending["at"]
        attempts = pending.get("attempts", 1)
        # A dismiss can be ignored during its entrance animation. Revalidate
        # the same safe target and back off instead of rapid clicks or giving
        # up forever on a still-visible approved popup.
        if state in {'reward_card_popup','known_wheel_start'}:
            interval = 15.0 if attempts == 1 else 30.0 if attempts == 2 else 60.0
        retry_action = None
        if detection is not None and detection.state == state and bounds is not None and frame is not None:
            meta = detection.meta or {}
            if is_blind:
                points = meta.get("boxes", ())
                candidates = [("click", x, y, ALLOWED[state]) for x, y in points]
            elif is_prank and meta.get("ring_geometry"):
                points = meta.get("rings", ())
                candidates = [("click", x, y, ALLOWED[state]) for x, y in points]
            elif state == "main_go" and meta.get("center"):
                candidates = [("hold", *meta["center"], ALLOWED[state])]
            elif not is_blind and not is_prank:
                candidates = [a for a in detection.actions if len(a) == 4 and a[3] == ALLOWED[state]]
            else:
                candidates = []
            proximity = target_proximity(state, bounds)
            proposed = next((a for a in candidates
                             if np.hypot(a[1] - pending["action"][1],
                                         a[2] - pending["action"][2]) < proximity), None)
            if proposed is not None and pending["game_bounds"] == (bounds.left, bounds.right):
                patch = target_patch(frame, proposed)
                if allowed_action(detection, proposed, bounds, frame.shape) and patch.size:
                    previous = pending.get("retry_patch")
                    previous_action = pending.get("retry_action")
                    stable = (previous is not None and previous.shape == patch.shape
                              and previous_action is not None
                              and abs(previous_action[1] - proposed[1]) <= 4
                              and abs(previous_action[2] - proposed[2]) <= 4
                              and (is_prank or
                                   float(np.abs(previous.astype(np.int16)
                                                - patch.astype(np.int16)).mean()) <= 3.5))
                    if not (is_blind or is_prank or is_special):
                        fresh_gap = max(1.0, measurements.get('loop_ms',0)/1000*2 + IDLE_INTERVAL)
                        stable = stable and now - pending.get('retry_observed_at', -999) <= fresh_gap
                    pending['retry_observed_at'] = now
                    if not stable:
                        pending["retry_stable_at"] = now
                    pending["retry_patch"] = patch
                    pending["retry_action"] = proposed
                    if stable and now - pending.get("retry_stable_at", now) >= .5:
                        retry_action = proposed
                else:
                    pending["retry_patch"] = None
            else:
                pending["retry_patch"] = None
        else:
            pending["retry_patch"] = None

        if retry_action is not None and elapsed >= interval:
            result = self._emit_fresh(self.window, retry_action)
            if result.sent:
                clicks = self.snapshot()["clicks"] + 1
                pending.update(action=retry_action, before=target_patch(frame, retry_action),
                               at=now, attempts=attempts + 1, candidate=None, candidate_at=now,
                               retry_patch=None, retry_action=None, wait_reported=False)
                event = ("blind_box_retry" if is_blind else
                         "prank_retry" if is_prank else
                         "target_switch_open_retry" if state == "target_switch_open" else
                         "special_control_retry")
                self.record({"event": event, "state": state, "attempt": attempts + 1,
                             "x": int(retry_action[1]), "y": int(retry_action[2]), "clicks": clicks})
                self.status("waiting_change",
                            f"{name}尚未完成；重新確認同一目標後重試（第 {attempts + 1} 次）",
                            clicks=clicks, **measurements)
            if not result.completed:
                self.status("waiting_change",
                            "操作中斷或目標被遮住；回到遊戲後會重新確認並自動繼續",
                            **measurements)
            return True
        if elapsed >= CONFIRM_NOTICE_INTERVAL:
            self.status("waiting_change", f"{name}尚未確認，持續辨識中；找到可靠目標後自動繼續",
                        **measurements)
            if not pending.get("wait_reported"):
                self.record({"event": "confirmation_wait", "state": state,
                             "attempts": attempts, "scene": detection.state if detection else "unrecognized"})
                pending["wait_reported"] = True
            return True
        return False

    def complete_target_switch(self, now):
        self.target_switch_completed = True
        # The self-cloud screen may remain visible between target cycles. Keep
        # a cooldown to avoid a tight loop, then let the normal detector and
        # its stable-scene/action guards confirm a fresh cycle.
        self.target_switch_repeat_after = now + 15.0

    def relocate_pending(self, now, window, detection, bounds, frame, measurements):
        """Reacquire from fresh geometry after layout changes, never old pixels."""
        pending = self.pending
        if not pending or (pending["window_layout"] == (window.logical_size, window.dpi)
                           and pending["game_bounds"] == (bounds.left, bounds.right)):
            return False
        self.break_confirmation()
        self.detector.prank_clicked_areas.clear()
        self.status("stabilizing", "螢幕或遊戲尺寸改變，正在重新定位；確認後自動繼續", **measurements)
        if self.scene_streak < 3:
            return True
        meta = detection.meta or {}
        # Non-ring actions have no `boxes`/`rings` list. Rebase their current
        # same-scene action after three fresh frames so a resize cannot make
        # the controller emit the old action twice.
        if pending["state"] not in {"blind_box", "prank_building"}:
            if self.scene_streak < 3:
                return True
            current_action = None
            if detection.state == pending["state"]:
                if detection.state == "main_go" and meta.get("center"):
                    current_action = ("hold", *meta["center"], ALLOWED["main_go"])
                else:
                    current_action = next((action for action in detection.actions
                                           if len(action) == 4 and action[3] == ALLOWED[pending["state"]]), None)
            if current_action is not None and allowed_action(detection, current_action, bounds, frame.shape):
                pending.update(action=current_action, before=target_patch(frame, current_action),
                               window_layout=(window.logical_size, window.dpi),
                               frame_size=(frame.shape[1], frame.shape[0]),
                               game_bounds=(bounds.left, bounds.right), candidate=None,
                               candidate_at=now, retry_patch=None, retry_action=None,
                               wait_reported=False)
                self.record({"event": "target_relocated", "state": pending["state"],
                             "x": int(current_action[1]), "y": int(current_action[2]),
                             "dpi": window.dpi})
                return True
            successors = {
                "main_auto": {"main_go", "blind_box", "prank_building", "jail_dice", "reward_claim",
                              "brown_dice", "purple_collection"},
                "main_go": {"main_auto", "blind_box", "prank_building", "jail_dice", "reward_claim",
                            "brown_dice", "purple_collection"},
                "reward_claim": {"main_auto", "main_go", "blind_box", "prank_building", "jail_dice",
                                 "brown_dice", "purple_collection"},
                "jail_dice": {"main_auto", "main_go", "blind_box", "prank_building", "reward_claim",
                              "brown_dice", "purple_collection"},
                "brown_dice": {"main_auto", "main_go", "blind_box", "prank_building",
                               "jail_dice", "reward_claim", "purple_collection"},
                "purple_collection": {"main_auto", "main_go", "blind_box", "prank_building",
                                      "jail_dice", "reward_claim", "brown_dice"},
            }
            for popup_state in ('reward_card_popup','safe_close_popup','confirm_popup','profile_popup',
                                'event_popup','target_switch_popup','activity_next_page', *EVENT_ACTIONS):
                successors[popup_state] = (set(ALLOWED) | {'main_auto'}) - {popup_state}
            if self.scene_streak >= 3 and detection.state in successors.get(pending["state"], set()):
                self.pending = None
                self.record({"event": "target_change_observed", "state": pending["state"],
                             "reason": "layout_reacquired_successor"})
            return True
        points = (meta.get("boxes", ()) if detection.state == "blind_box" else
                  meta.get("rings", ()) if detection.state == "prank_building" and meta.get("ring_geometry") else ())
        old_left, old_right = pending["game_bounds"]
        old_height = pending["frame_size"][1]
        expected_x = bounds.left + (pending["action"][1] - old_left) * bounds.width / (old_right - old_left)
        expected_y = pending["action"][2] * frame.shape[0] / old_height
        tolerance = max(10, bounds.width * .08)
        matches = [(x,y) for x,y in points if detection.state == pending["state"]
                   and abs(x-expected_x) <= tolerance and abs(y-expected_y) <= tolerance]
        if len(matches) == 1:
            action = ("click", *matches[0], ALLOWED[detection.state])
            if not allowed_action(detection, action, bounds, frame.shape):
                return True
            # This only changes the baseline. It is NOT a successful click or
            # permission to emit immediately; the usual stable retry checks run next.
            pending.update(action=action, before=target_patch(frame, action),
                           window_layout=(window.logical_size, window.dpi),
                           frame_size=(frame.shape[1], frame.shape[0]),
                           game_bounds=(bounds.left, bounds.right), wait_reported=False)
            self.record({"event": "target_relocated", "state": pending["state"],
                         "x": int(action[1]), "y": int(action[2]), "dpi": window.dpi})
            return True
        if (pending["state"] in {"blind_box", "prank_building"}
                and detection.state == pending["state"] and points
                and not matches and self.scene_streak >= 3):
            # The old target is absent from a stable, fresh target list. This
            # is visual completion evidence after a monitor move, not a click
            # success assumption; release the stale layout lock and let the
            # next tick choose a fresh target in the new coordinates.
            self.pending = None
            self.record({"event": "target_change_observed", "state": pending["state"],
                         "reason": "old_target_absent_after_layout_change"})
            return True
        interval = (BLIND_RETRY_INTERVAL if pending["state"] == "blind_box" else
                    PRANK_RETRY_INTERVAL if pending["state"] == "prank_building" else 2.0)
        # The old box may have opened while moving. Once a supported successor
        # is stable, discard stale coordinates without claiming click success.
        supported = (detection.state in {"main_auto", "main_go", "reward_claim", "jail_dice"}
                     or (detection.state in {"blind_box", "prank_building"}
                         and detection.state != pending["state"]))
        if not matches and supported and now - pending["at"] >= interval:
            self.pending = None
            self.record({"event": "layout_reacquired", "scene": detection.state,
                         "reason": "old_target_not_present_in_new_layout"})
        return True

    def ninja_tick(self, now, detection, bounds, frame, window, measurements):
        """Exclusive ninja route; never enters board confirmation/recovery."""
        self.scene_streak = self.scene_streak + 1 if self.scene == detection.state else 1
        self.previous_scene, self.scene = self.scene, detection.state
        action = detection.actions[0] if detection.actions else None
        if bounds.width <= 0 or (action is not None and
                not allowed_action(detection, action, bounds, frame.shape)):
            action = None
        plan = self.ninja.observe(detection.state, action, now)
        if self.ninja.state != 'NINJA_WAIT_START':
            self.pending = None
        self.status('ninja_running' if self.ninja.state == 'NINJA_PLAYING' else 'waiting_change',
                    self.ninja.state, **measurements)
        if plan is None or self.dry_run or self.cancelled() or not self.ninja.valid(plan):
            return IDLE_INTERVAL
        result = self._emit_fresh(window, plan[2])
        if result.sent and self.ninja.sent(plan, now):
            self.last_action = plan[2]
            clicks = self.snapshot()['clicks'] + 1
            if self.ninja.state == 'NINJA_WAIT_START':
                self.pending = dict(state='known_wheel_start', action=plan[2], at=now,
                                    attempts=self.ninja.retries + 1, token=self.ninja.token,
                                    candidate=None, retry_patch=None)
            self.status('waiting_change', self.ninja.state, clicks=clicks, **measurements)
        return ACTIVE_INTERVAL

    def tick(self, now=None):
        now = time.perf_counter() if now is None else now
        if self.io.key_down(0x1B):
            self.stop_event.set()
        f8 = self.io.key_down(0x77)
        if f8 and not self.last_f8:
            if self.pause_event.is_set():
                self.pause_event.clear()
            else:
                self.pause_event.set()
        self.last_f8 = f8
        if self.cancelled():
            self.auto_observation = None
            self.break_confirmation()
            self.status("paused", "已暫停；按繼續或 F8 恢復")
            return IDLE_INTERVAL
        window = self.io.game_window()
        if window is None or (self.selected_hwnd is not None and window.hwnd != self.selected_hwnd):
            self.auto_observation = None
            self.break_confirmation()
            self.rect_streak = self.scene_streak = 0
            self.status("waiting_chrome", "請切回小新 Chrome／Brave 遊戲分頁；切到其他視窗會等待")
            return IDLE_INTERVAL
        width, height = window.logical_size
        if not (400 <= width <= 2200 and 480 <= height <= 1600):
            self.break_confirmation()
            self.status("window_size", "Chrome／Brave 視窗太小或過大；請保持完整遊戲畫面，網頁縮放設為 100%")
            return IDLE_INTERVAL
        if self.selected_hwnd is None:
            self.selected_hwnd = window.hwnd
        same_layout = (
            self.window is not None
            and self.window.hwnd == window.hwnd
            and self.window.rect == window.rect
            and self.window.dpi == window.dpi
            and self.window.browser == window.browser
            and self.window.pid == window.pid
        )
        if not same_layout:
            self.window_generation += 1
            self.last_frame_stamp = None
            if self.pending:
                self.break_confirmation()
                self.status("stabilizing", "視窗移動了，位置穩定後會重新確認並自動繼續")
            self.window = window
            self.rect_streak = self.scene_streak = 0
        else:
            self.window = window
        self.rect_streak += 1
        if self.rect_streak < 3 or self.pause_event.is_set():
            if not self.pause_event.is_set():
                self.status("stabilizing", "確認視窗位置中")
            return ACTIVE_INTERVAL
        started = time.perf_counter()
        frame = self.io.capture(window)
        captured = time.perf_counter()
        self.frame_sequence += 1
        self.last_frame_stamp = FrameStamp(
            hwnd=window.hwnd,
            rect=window.rect,
            dpi=window.dpi,
            generation=self.window_generation,
            sequence=self.frame_sequence,
            captured_at=captured,
        )
        if self.io.game_window() != window:
            self.break_confirmation()
            self.rect_streak = self.scene_streak = 0
            self.status("waiting_chrome", "視窗已切換，等待回到遊戲")
            return IDLE_INTERVAL
        detection = self.detector.commander_detect(frame)
        bounds = self.detector.last_bounds
        cached_self_cloud = getattr(self.detector, "_last_self_cloud_board", None)
        if cached_self_cloud is not None:
            self_cloud_board = bool(cached_self_cloud)
        else:
            self_cloud_match = getattr(self.detector, "_is_self_cloud_board", None)
            self_cloud_board = bool(self_cloud_match and self_cloud_match(frame, bounds))
        if (self_cloud_board and self.target_switch_completed
                and now >= self.target_switch_repeat_after):
            self.target_switch_completed = False
            self.target_switch_repeat_after = 0.0
            if self.target_switch_phase == "done":
                self.target_switch_phase = None
            self.record({"event": "target_switch_rearmed", "reason": "self_cloud_repeat_interval"})
        if not self_cloud_board and self.target_switch_completed:
            # Completion applies only to this visible self-cloud board
            # occurrence. Re-arm as soon as the board itself has left view,
            # even if another detector branch labels the new screen as a
            # target-list popup.
            self.target_switch_completed = False
            self.target_switch_repeat_after = 0.0
            if self.target_switch_phase == "done":
                self.target_switch_phase = None
            self.record({"event": "target_switch_rearmed", "reason": "self_cloud_board_left"})
        if self.target_switch_completed and self_cloud_board:
            detection = self.detector.commander_detect(frame, skip_target_switch=True)
        self.last_frame = frame
        previous_rings = self.fresh_rings
        self.fresh_rings = (tuple((detection.meta or {}).get('rings', ()))
                            if detection.state == 'prank_building'
                            and (detection.meta or {}).get('ring_geometry') else ())
        self.previous_scene = self.scene
        self.last_detection_reason = detection.reason
        bounds = self.detector.last_bounds
        detected = time.perf_counter()
        measurements = dict(capture_ms=round((captured - started) * 1000, 1),
                            detect_ms=round((detected - captured) * 1000, 1),
                            loop_ms=round((detected - started) * 1000, 1))
        if self.ninja is not None:
            return self.ninja_tick(now, detection, bounds, frame, window, measurements)
        # A sent stop is not proof that AUTO stopped. If it remains visible,
        # abandon the confirmation lock and require a NEW full observation
        # period before another stop attempt (also after a layout change).
        if (self.pending and self.pending['state'] == 'main_auto'
                and detection.state == self.scene == 'main_auto'
                and self.scene_streak >= 3 and now-self.pending['at'] >= 15):
            self.record({'event':'auto_stop_unconfirmed','reason':'restart_120_second_observation'})
            self.pending = None
            self.auto_observation = None
        if self.auto_stalled(now,detection,frame,bounds,window):
            x,y=detection.meta['center']
            detection=replace(detection,actions=(('click',x,y,'auto_stop'),),
                              meta={**detection.meta,'auto_stalled':True})
        self.scene_streak = self.scene_streak + 1 if self.scene == detection.state else 1
        self.scene = detection.state
        if self.scene_streak == 2:
            names={'reward_card_popup':'reward_card_detected', 'safe_close_popup':'safe_popup_detected',
                   'reward_claim':'reward_claim_detected', 'prank_building':'prank_target_detected',
                   'main_go':'main_go_detected', 'main_auto':'auto_enabled', 'wait':'unknown_scene'}
            if detection.state in names:
                self.scene_event(names[detection.state],detection,
                                 detection.actions[0] if detection.actions else None)
            if detection.state == 'prank_building':
                self.prank_active = True
                if self.prank_interrupted:
                    self.scene_event('prank_resumed',detection)
                    self.prank_interrupted = False
            if detection.state == 'main_auto' and self.prank_active:
                self.scene_event('prank_completed',detection)
                self.prank_active = self.prank_interrupted = False
        if bounds.width <= 0:
            self.break_confirmation()
            if self.retry_unconfirmed(now, measurements):
                return IDLE_INTERVAL
            self.status("unrecognized", "尚未找到可信的遊戲範圍；請檢查 100% 縮放及完整畫面", **measurements)
            return IDLE_INTERVAL
        # The self-cloud flow is an ordered sequence. Every retry requires a
        # fresh stable target-list frame; never reuse the previous coordinates.
        if self.target_switch_phase == "random_wait":
            refresh_point = (detection.meta or {}).get("random_refresh")
            if detection.state != "target_switch_popup":
                self.record({"event": "target_random_selection_advanced", "state": detection.state})
                self.target_switch_phase = "done"
                self.complete_target_switch(now)
                self.pending = None
                return IDLE_INTERVAL
            elif refresh_point is None:
                self.status("waiting_change", "等待重新辨識隨機選擇與刷新按鈕", **measurements)
                return IDLE_INTERVAL
            else:
                attempts = getattr(self, "target_random_attempts", 1)
                retry_delay = 1.5 if attempts == 1 else 3.0
                if attempts >= 3:
                    self.target_switch_phase = "refresh_ready"
                    self.target_switch_phase_at = now
                elif (self.scene_streak < 3 or now - self.target_switch_phase_at < retry_delay):
                    self.status("confirming", "尚未離開目標名單；重新確認隨機選擇", **measurements)
                    return ACTIVE_INTERVAL
                else:
                    retry_action = detection.actions[0] if detection.actions else None
                    if (retry_action is None or retry_action[3] != "target_random_select"
                            or not allowed_action(detection, retry_action, bounds, frame.shape)):
                        self.status("waiting_change", "隨機選擇按鈕未通過重新辨識，暫不點擊", **measurements)
                        return IDLE_INTERVAL
                    result = self._emit_fresh(window, retry_action)
                    if result.sent:
                        self.target_random_attempts = attempts + 1
                        self.target_switch_phase_at = now
                        self.pending = None
                        self.record({"event": "target_random_select_retry", "attempt": attempts + 1,
                                     "x": retry_action[1], "y": retry_action[2]})
                        self.status("waiting_change", f"重新點擊隨機選擇（第 {attempts + 1} 次）", **measurements)
                    return ACTIVE_INTERVAL
        if self.target_switch_phase == "refresh_ready":
            refresh_point = (detection.meta or {}).get("random_refresh")
            if detection.state != "target_switch_popup" or refresh_point is None:
                self.record({"event": "target_switch_sequence_cancelled", "reason": "list_changed_before_refresh"})
                self.target_switch_phase = "done"
                self.complete_target_switch(now)
                self.pending = None
                return IDLE_INTERVAL
            elif self.scene_streak < 3 or now - self.target_switch_phase_at < .30:
                self.status("waiting_change", "隨機目標已選取，重新確認刷新按鈕", **measurements)
                return ACTIVE_INTERVAL
            else:
                refresh_action = ("click", *refresh_point, "target_random_refresh")
                if not allowed_action(detection, refresh_action, bounds, frame.shape):
                    self.record({"event": "target_switch_sequence_cancelled", "reason": "refresh_not_validated"})
                    self.target_switch_phase = "done"
                    self.complete_target_switch(now)
                    self.pending = None
                elif self.dry_run:
                    self.status("dry_run", f"預覽模式：找到隨機刷新按鈕（位置 {refresh_point[0]}, {refresh_point[1]}）", **measurements)
                    return ACTIVE_INTERVAL
                else:
                    result = self._emit_fresh(window, refresh_action)
                    if result.sent:
                        self.target_switch_phase = "close_ready"
                        self.target_switch_phase_at = now
                        self.target_switch_close_attempts = 0
                        self.pending = None
                        self.record({"event": "target_random_refresh_clicked", "x": refresh_point[0],
                                     "y": refresh_point[1], "reason": "fresh_self_cloud_target_list"})
                        self.status("waiting_change", "已重新整理隨機目標，準備關閉名單", **measurements)
                    return ACTIVE_INTERVAL
        if self.target_switch_phase == "close_ready":
            close_point = (detection.meta or {}).get("target_close")
            if detection.state != "target_switch_popup":
                self.record({"event": "target_switch_list_closed_after_refresh", "state": detection.state})
                self.target_switch_phase = "done"
                self.complete_target_switch(now)
                return IDLE_INTERVAL
            elif close_point is None:
                self.status("waiting_change", "已重新整理；等待辨識名單底部關閉按鈕", **measurements)
                return IDLE_INTERVAL
            elif self.scene_streak < 3 or now - self.target_switch_phase_at < .30:
                self.status("confirming", "重新確認名單底部叉叉", **measurements)
                return ACTIVE_INTERVAL
            else:
                close_action = ("click", *close_point, "target_switch_close")
                if not allowed_action(detection, close_action, bounds, frame.shape):
                    self.record({"event": "target_switch_close_rejected", "reason": "close_not_validated"})
                    self.status("waiting_change", "關閉按鈕未通過畫面驗證，停止點擊", **measurements)
                    return IDLE_INTERVAL
                elif self.dry_run:
                    self.status("dry_run", "預覽模式：已完成隨機刷新，辨識到名單底部叉叉", **measurements)
                    return ACTIVE_INTERVAL
                else:
                    result = self._emit_fresh(window, close_action)
                    if result.sent:
                        self.target_switch_close_attempts = 1
                        self.target_switch_phase = "wait_close"
                        self.target_switch_phase_at = now
                        self.record({"event": "target_switch_close_clicked", "attempt": 1,
                                     "x": close_point[0], "y": close_point[1]})
                        self.status("waiting_change", "已按名單底部叉叉，確認返回棋盤", **measurements)
                    return ACTIVE_INTERVAL
        if self.target_switch_phase == "wait_close":
            if detection.state != "target_switch_popup" and self.scene_streak >= 2:
                self.record({"event": "target_switch_sequence_complete", "state": detection.state})
                self.target_switch_phase = "done"
                self.complete_target_switch(now)
                return IDLE_INTERVAL
            else:
                close_point = (detection.meta or {}).get("target_close")
                if (detection.state == "target_switch_popup" and close_point is not None
                        and self.scene_streak >= 3 and now - self.target_switch_phase_at >= 2.0
                        and self.target_switch_close_attempts < 3):
                    close_action = ("click", *close_point, "target_switch_close")
                    if allowed_action(detection, close_action, bounds, frame.shape):
                        result = self._emit_fresh(window, close_action)
                        if result.sent:
                            self.target_switch_close_attempts += 1
                            self.target_switch_phase_at = now
                            self.record({"event": "target_switch_close_retry",
                                         "attempt": self.target_switch_close_attempts,
                                         "x": close_point[0], "y": close_point[1]})
                self.status("waiting_change", "已完成隨機刷新；等待名單關閉後返回棋盤", **measurements)
                return IDLE_INTERVAL
        if self.target_switch_phase == "done":
            if detection.state == "target_switch_popup":
                self.status("waiting_change", "隨機目標流程已結束；等待名單關閉", **measurements)
                return IDLE_INTERVAL
            elif detection.state == "target_switch_open":
                detection = replace(detection, actions=())
            else:
                self.target_switch_phase = None
        if detection.state == "blind_box_complete":
            if self.scene_streak == 1:
                self.completed_rounds += 1
                self.record({"event": "blind_box_complete", "round": self.completed_rounds,
                             **(detection.meta or {})})
            # This is a successful round, not a request to terminate. Clear
            # only a preceding blind-box verification lock and keep polling.
            if self.pending and self.pending["state"] == "blind_box":
                self.record({"event": "target_change_observed", "state": "blind_box",
                             "reason": "collection_complete"})
                self.pending = None
            self.status("blind_box_complete",
                        f"本輪已湊齊三個相同圖案；等待下一個關卡（已完成 {self.completed_rounds} 輪，按停止或 ESC 才會結束）",
                        **measurements)
            return IDLE_INTERVAL
        dialogs = {'event_popup', 'profile_popup', 'target_switch_popup', 'activity_next_page',
                   'reward_card_popup', 'safe_close_popup', 'confirm_popup',
                   'firework_continue', 'firework_close', 'fruit_box'}
        dialogs.update(EVENT_ACTIONS)
        # Flight input is one start tap, not board AUTO or repeated flight taps.
        # Until its approved reward appears, even incidental colors stay inert.
        if (self.pending and self.pending['state']=='known_flight_start'
                and detection.state != 'known_flight_claim'):
            self.status('waiting_change', '紙飛機已開始，等待結束及領取金幣', **measurements)
            return IDLE_INTERVAL
        dialog_action = detection.actions[0] if detection.actions else None
        if (detection.state in dialogs and dialog_action is not None
                and allowed_action(detection, dialog_action, bounds, frame.shape)
                and self.pending and self.pending['state'] != detection.state):
            if self.scene_streak < 2:
                self.status("confirming", "再次確認活動關閉按鈕", **measurements)
                return ACTIVE_INTERVAL
            self.record({"event": "confirmation_interrupted_by_event", "state": self.pending["state"],
                         "scene": detection.state, "pending": self.pending['action'],
                         "x": dialog_action[1], "y": dialog_action[2], "reason": detection.reason})
            if self.pending['state'] == 'prank_building':
                self.prank_interrupted = True
                self.scene_event('prank_interrupted_by_popup',detection,dialog_action)
            self.pending = None
        if (self.pending and self.pending['state'] == 'known_wheel_start'
                and detection.state == 'ninja_running' and self.scene_streak >= 3):
            self.record({'event': 'target_change_observed', 'state': 'known_wheel_start'})
            self.pending = None
        if self.pending and now - self.pending['at'] >= 15:
            pending = self.pending
            if now - pending.get('diagnostic_at', -999) >= 15:
                self.record({'event': 'stalled_confirmation', 'state': pending['state'],
                             'scene': detection.state, 'reason': detection.reason,
                             'seconds': round(now-pending['at'],1),
                             'actions': detection.actions, 'evidence': detection.meta})
                pending['diagnostic_at'] = now
            # Keep the confirmation lock: a still-visible button must not be
            # clicked again merely because the wait exceeded the diagnostic
            # interval. Dialogs above are the only safe interruption path.
        if self.relocate_pending(now, window, detection, bounds, frame, measurements):
            return ACTIVE_INTERVAL
        if self.pending:
            pending = self.pending
            patch = target_patch(frame, pending["action"])
            recognized = detection.state in ALLOWED or detection.state == "main_auto"
            changed = recognized and target_changed(pending["before"], patch, pending["state"] == "blind_box")
            blind_geometry = False
            if pending["state"] == "blind_box":
                meta = detection.meta or {}
                if detection.state == "blind_box" and "boxes" in meta:
                    blind_geometry = True
                    # The revealed figure may be visually static (or may have
                    # been clicked once already).  A stable fresh box list is
                    # stronger completion evidence than requiring another
                    # pixel delta from the old unopened-box patch.
                    changed = not any(
                        abs(x - pending["action"][1]) < 24 and abs(y - pending["action"][2]) < 24
                        for x, y in meta["boxes"])
                elif detection.state in {"main_auto", "main_go", "prank_building", "jail_dice", "reward_claim"}:
                    blind_geometry = True
                    changed = target_changed(pending["before"], patch)
                elif detection.state != "blind_box":
                    changed = False
            elif pending["state"] == "main_auto":
                # A stop tap is not successful until a fresh successor appears.
                changed = self.scene_streak >= 3 and detection.state in {"main_go", "blind_box", "prank_building", "reward_claim", "jail_dice", "brown_dice", "purple_collection"}
            elif pending["state"] == "main_go":
                # The GO label itself may animate; only a confirmed successor counts.
                changed = self.scene_streak >= 3 and detection.state in {"main_auto", "blind_box", "prank_building", "jail_dice", "reward_claim", "brown_dice", "purple_collection"}
            elif pending["state"] == "prank_building" and detection.state == "prank_building":
                meta = detection.meta or {}
                proximity = target_proximity("prank_building", bounds)
                changed = bool(meta.get("ring_geometry")) and not any(
                    np.hypot(x - pending["action"][1], y - pending["action"][2]) < proximity
                    for x, y in meta.get("rings", ()))
            elif pending["state"] == "prank_building":
                changed = changed and detection.state in {"main_auto", "main_go", "reward_claim", "blind_box", "jail_dice", "brown_dice", "purple_collection"}
            elif pending["state"] != "blind_box" and detection.state == pending["state"]:
                # Retain the lock while the original target is still a candidate.
                proximity = target_proximity(pending["state"], bounds)
                changed = changed and not any(abs(a[1] - pending["action"][1]) < proximity and
                                              abs(a[2] - pending["action"][2]) < proximity
                                              for a in detection.actions)
            reward_successor = (pending['state'] == 'reward_claim'
                                and detection.state in {'main_auto', 'main_go', 'prank_building', 'blind_box', 'jail_dice', 'brown_dice', 'purple_collection'}
                                and self.scene_streak >= 3)
            if reward_successor:
                changed = True
            dialog_successor = (pending['state'] in dialogs
                                and detection.state != pending['state']
                                and recognized and self.scene_streak >= 3)
            if dialog_successor:
                changed = True
            event_successor = (pending['state'] in {'prank_building','brown_dice','purple_collection','jail_dice'}
                               and detection.state in {'main_go','main_auto','reward_claim','blind_box'}
                               and detection.state != pending['state'] and self.scene_streak >= 3)
            if event_successor:
                changed = True
            signature = (detection.meta or {}).get('popup_signature')
            original_signature = pending.get('popup_signature')
            panel_changed = False
            if (pending['state'] == detection.state and detection.state == 'reward_claim'
                    and original_signature is not None and signature is not None):
                old = np.asarray(original_signature, dtype=np.int16)
                fresh = np.asarray(signature, dtype=np.int16)
                if old.shape == fresh.shape and old.size:
                    delta = np.abs(old - fresh)
                    panel_changed = float(delta.mean()) >= 8 and float((delta >= 18).mean()) >= .08
                changed = panel_changed
            if pending['state'] == detection.state == 'reward_card_popup':
                # Character/card animation is not a new event. Tap once until
                # an independently recognized successor has actually appeared.
                changed = False
            previous = pending.get("candidate")
            stable = (previous is not None and previous.shape == patch.shape and
                      float(np.abs(previous.astype(np.int16) - patch.astype(np.int16)).mean()) <= 3.5)
            if pending["state"] == "prank_building" or blind_geometry or reward_successor or dialog_successor or event_successor:
                # Ring disappearance across successive frames is the evidence.
                # The building's reward animation need not become pixel-still.
                stable = previous is not None and pending.get("candidate_scene") == detection.state
            if pending['state'] in {'main_go','main_auto'} and detection.state != pending['state']:
                stable = previous is not None and pending.get('candidate_scene') == detection.state
            if panel_changed:
                previous_signature = pending.get('candidate_signature')
                stable = (previous_signature is not None
                          and np.asarray(previous_signature).shape == np.asarray(signature).shape
                          and float(np.abs(np.asarray(previous_signature,dtype=np.int16)
                                           - np.asarray(signature,dtype=np.int16)).mean()) <= 3.5)
            if now - pending["at"] >= 0.2 and changed and stable and now - pending["candidate_at"] >= 0.12:
                self.record({"event": "target_change_observed", "state": pending["state"]})
                if pending['state'] == 'safe_close_popup':
                    self.scene_event('safe_popup_closed',detection,pending['action'])
                self.pending = None
                if pending["state"] == "prank_building":
                    self.detector.prank_clicked_areas.append(tuple(pending["action"][1:3]))
            else:
                pending["candidate"] = patch if changed else None
                pending['candidate_signature'] = signature if panel_changed else None
                pending["candidate_scene"] = detection.state
                if not stable or not changed:
                    pending["candidate_at"] = now
                if self.retry_unconfirmed(now, measurements, detection, bounds, frame):
                    return ACTIVE_INTERVAL
                detail = ("確認黃圈消失中；仍可見的黃圈會重新確認後自動重試"
                          if pending["state"] == "prank_building" else
                          f"盲盒確認中（第 {pending.get('attempts', 1)} 次）；未開啟且畫面穩定才會重試"
                          if pending["state"] == "blind_box" else
                          "已操作，等待目標畫面確實改變；尚未確認時不會重複點擊")
                self.status("waiting_change", detail, **measurements)
                return IDLE_INTERVAL if now - pending["at"] >= 2.0 else ACTIVE_INTERVAL
        if detection.state in {"main_auto", "main_go", "blind_box", "reward_claim", "jail_dice", "brown_dice", "purple_collection"}:
            self.detector.prank_clicked_areas.clear()
        action = detection.actions[0] if detection.actions else None
        if (action is None and detection.state == 'prank_building' and self.fresh_rings
                and self.fresh_rings == previous_rings and self.scene_streak >= 3):
            x, y = self.fresh_rings[0]
            action = ('click', x, y, 'yellow_ring')
            proximity = target_proximity('prank_building', bounds)
            self.detector.prank_clicked_areas[:] = [
                point for point in self.detector.prank_clicked_areas
                if np.hypot(point[0] - x, point[1] - y) >= proximity]
            self.record({'event':'prank_history_reacquired', 'x':x, 'y':y,
                         'pending':None, 'reason':'same_visible_ring_geometry_on_successive_frames'})
        if detection.state == "main_go" and (detection.meta or {}).get("center"):
            x, y = detection.meta["center"]
            action = ("hold", x, y, "go_hold")
        if action is None:
            self.status(detection.state, "遊戲 AUTO 運作中" if detection.state == "main_auto" else "畫面尚未確認，等待中", **measurements)
            return IDLE_INTERVAL
        if not allowed_action(detection, action, bounds, frame.shape):
            self.status("blocked", "此目標不在允許操作範圍內，等待中", **measurements)
            return IDLE_INTERVAL
        if self.dry_run:
            self.status("dry_run", f"預覽模式：已找到可操作目標，但不會點擊（位置 {int(action[1])}, {int(action[2])}）；要自動玩請停止後取消勾選", **measurements)
            return ACTIVE_INTERVAL
        if self.scene_streak < 2:
            self.status("confirming", "再次確認場景", **measurements)
            return ACTIVE_INTERVAL
        # emit() rechecks focus, game identity, rectangle, occlusion and stop.
        result = self._emit_fresh(window, action)
        if result.sent:
            self.last_action = action
            if detection.state == "target_switch_popup" and action[3] == "target_random_select":
                self.target_switch_phase = "random_wait"
                self.target_switch_phase_at = now
                self.target_random_attempts = 1
                self.record({"event": "target_random_selected", "x": action[1], "y": action[2],
                             "reason": "first_random_row_only"})
            click_names={'reward_card_popup':'reward_card_clicked', 'reward_claim':'reward_claim_clicked',
                         'prank_building':'prank_target_clicked'}
            if detection.state in click_names:
                self.scene_event(click_names[detection.state],detection,action)
            clicks = self.snapshot()["clicks"] + 1
            self.pending = dict(state=detection.state, action=action,
                                popup_signature=(detection.meta or {}).get('popup_signature'),
                                before=target_patch(frame, action), at=now,
                                window_layout=(window.logical_size, window.dpi),
                                frame_size=(frame.shape[1], frame.shape[0]),
                                game_bounds=(bounds.left, bounds.right), attempts=1,
                                candidate=None, candidate_at=now)
            self.record({"event": "input_sent", "state": detection.state,
                         "x": int(action[1]), "y": int(action[2]), "clicks": clicks})
            self.status("waiting_change", "已送出操作，等待畫面確認", clicks=clicks, **measurements)
        if not result.completed:
            self.status("waiting_change", "操作中斷或目標被遮住；回到遊戲後會重新確認並自動繼續", **measurements)
        return ACTIVE_INTERVAL

    def run(self):
        mutex = None
        handlers = []
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        kernel.CreateMutexW.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL
        try:
            mutex = kernel.CreateMutexW(None, False, "Local\\ShinchanHelperPortableController")
            if not mutex:
                raise RuntimeError("無法建立控制器鎖")
            if ctypes.get_last_error() == 183:
                self.status("error", "已有另一個分享版正在執行，請先將它停止")
                return
            directory = data_directory()
            directory.mkdir(parents=True, exist_ok=True)
            self.logger = logging.getLogger(f"shinchan_portable.{id(self)}")
            self.logger.setLevel(logging.INFO)
            self.logger.propagate = False
            handler = RotatingFileHandler(directory / "controller.jsonl", maxBytes=2_000_000,
                                          backupCount=2, encoding="utf-8")
            handlers.append(handler)
            self.logger.addHandler(handler)
            self.record({"event": "task_started", "mode": getattr(self, "mode", "general")})
            self.io = self.io or WindowsIO()
            self.detector = self.detector or detector_for(directory)
            self.status("starting", "3 秒後開始，請切回小新 Chrome／Brave 遊戲", running=True)
            if not self.wait_for_start():
                return
            idle_streak = 0
            while not self.stop_event.is_set():
                started = time.perf_counter()
                interval = self.tick()
                multi_active = len(getattr(self, "sessions", ())) > 1
                if not multi_active and interval >= IDLE_INTERVAL and self.pending is None:
                    idle_streak = min(idle_streak + 1, 5)
                    interval = min(MAX_IDLE_INTERVAL, interval + idle_streak * 0.10)
                else:
                    idle_streak = 0
                # At least 20 ms rest even on slow hardware; event wait stops promptly.
                self.stop_event.wait(max(0.02, interval - (time.perf_counter() - started)))
        except Exception as exc:
            self.status("error", f"已停止：{exc}")
            self.record({"event": "error", "type": type(exc).__name__, "message": str(exc)})
        finally:
            if self.io:
                self.io.close()
            if mutex:
                kernel.CloseHandle(mutex)
            if self._status.get("state") != "error":
                self.status("stopped", "已停止", running=False)
            for handler in handlers:
                self.record({"event": "task_finished", "state": self._status.get("state", "stopped")})
                self.logger.removeHandler(handler)
                handler.close()
            with self._lock:
                self._status["running"] = False
                if self._status["state"] != "error":
                    self._status.update(state="stopped", detail="已停止")


def run_self_test():
    """Packaged dependency and pure safety checks. Does not touch desktop or logs."""
    checks = {}
    image = np.zeros((100, 100, 3), np.uint8)
    image[10:90, 10:90] = (230, 110, 180)
    checks["unchanged_is_not_success"] = not target_changed(image, image.copy(), True)
    checks["pink_box_disappearance"] = target_changed(image, np.zeros_like(image), True)
    action = ("click", 240, 650, "paid")
    checks["paid_label_blocked"] = not allowed_action(Detection("blind_box", rois=(("box", 1, 500, 479, 799),)), action, Bounds(0, 480), (800, 900, 3))
    brown = Detection("brown_dice", actions=(("click", 240, 700, "brown_die"),),
                      rois=(("brown_die", 170, 620, 310, 780),))
    purple = Detection("purple_collection", actions=(("click", 240, 700, "purple_collect"),),
                       rois=(("purple_collect", 160, 610, 320, 790),))
    checks["brown_dice_guard"] = allowed_action(brown, brown.actions[0], Bounds(0, 480), (800, 900, 3))
    checks["purple_collection_guard"] = allowed_action(purple, purple.actions[0], Bounds(0, 480), (800, 900, 3))
    abandon = Detection("known_promo_abandon_confirm",
                        actions=(("click", 551, 733, "promo_abandon_confirm"),),
                        rois=(("promo_abandon_confirm", 490, 704, 614, 762),))
    checks["promo_abandon_confirm_red_button_only"] = (
        allowed_action(abandon, abandon.actions[0], Bounds(242, 720), (1012, 962, 3))
        and not allowed_action(abandon, ("click", 410, 733, "promo_abandon_confirm"),
                               Bounds(242, 720), (1012, 962, 3)))
    detector = FastDetector.__new__(FastDetector)
    detector.prank_clicked_areas = []
    blank = np.zeros((822, 900, 3), np.uint8)
    detection = detector.commander_detect(blank)
    checks["blank_frame_no_actions"] = not detection.actions and detection.state == "wait"
    checks["pillow_numpy_work"] = np.asarray(Image.fromarray(image)).shape == (100, 100, 3)
    from event_screens import references, SCREENS
    import hashlib
    packaged_references = references()
    checks["event_reference_keys"] = set(packaged_references) == set(SCREENS)
    checks["event_reference_arrays"] = all(len(v) >= 2 and all(a.shape == (32, 64, 3) and a.dtype == np.int16 for a in v) for v in packaged_references.values())
    checks["event_reference_integrity"] = hashlib.sha256((Path(__file__).parent / "assets/event-references.npz").read_bytes()).hexdigest() == '00717e4afcfcb0d9ad3587ea7edf8216eef3a921ac93ad0a386e84b1e0daaf13'

    return {"ok": all(checks.values()), "checks": checks, "desktop_access": False,
            "ai_calls": 0, "input_events": 0}
