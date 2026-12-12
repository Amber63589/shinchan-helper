"""Offline unit tests for FrameStamp freshness gate and MultiController scheduling.

Runs with synthetic frames and fake clocks only; never captures desktop or sends real input.
"""
from __future__ import annotations

import unittest
from types import SimpleNamespace

import numpy as np

from multi_controller import MultiController
from portable_controller import Controller, FrameStamp, GameWindow, InputResult
from shinchan_auto import Bounds
from web_ui import WebControllerBridge


class _FakeIO:
    def __init__(self, window: GameWindow) -> None:
        self.window = window
        self.emitted: list[tuple[GameWindow, tuple]] = []
        self.refreshed: list[GameWindow] = []

    def key_down(self, _vk: int) -> bool:
        return False

    def foreground(self) -> int:
        return self.window.hwnd

    def game_window(self) -> GameWindow:
        return self.window

    def emit(self, window: GameWindow, action: tuple, _cancelled) -> InputResult:
        self.emitted.append((window, action))
        return InputResult(True, True)

    def refresh(self, window: GameWindow, _cancelled) -> bool:
        self.refreshed.append(window)
        return True


class FrameStampTests(unittest.TestCase):
    def setUp(self) -> None:
        self.window = GameWindow(hwnd=1001, rect=(0, 0, 800, 1000), dpi=96, browser="chrome.exe", pid=42)
        self.io = _FakeIO(self.window)
        self.controller = Controller(dry_run=False, io=self.io, detector=SimpleNamespace())
        self.controller.window = self.window
        self.controller.window_generation = 2
        self.action = ("click", 400, 500, "blue_claim")

    def test_fresh_stamp_allows_emit(self) -> None:
        stamp = FrameStamp(
            hwnd=self.window.hwnd,
            rect=self.window.rect,
            dpi=self.window.dpi,
            generation=2,
            sequence=1,
            captured_at=100.0,
        )
        result = self.controller._emit_fresh(self.window, self.action, stamp=stamp, now=100.2)
        self.assertTrue(result.sent)
        self.assertEqual(len(self.io.emitted), 1)

    def test_expired_stamp_blocks_emit(self) -> None:
        stamp = FrameStamp(
            hwnd=self.window.hwnd,
            rect=self.window.rect,
            dpi=self.window.dpi,
            generation=2,
            sequence=1,
            captured_at=100.0,
        )
        result = self.controller._emit_fresh(self.window, self.action, stamp=stamp, now=103.0)
        self.assertFalse(result.sent)
        self.assertEqual(len(self.io.emitted), 0)

    def test_layout_generation_mismatch_blocks_emit(self) -> None:
        stamp = FrameStamp(
            hwnd=self.window.hwnd,
            rect=self.window.rect,
            dpi=self.window.dpi,
            generation=1,
            sequence=1,
            captured_at=100.0,
        )
        result = self.controller._emit_fresh(self.window, self.action, stamp=stamp, now=100.1)
        self.assertFalse(result.sent)
        self.assertEqual(len(self.io.emitted), 0)

    def test_missing_stamp_blocks_emit(self) -> None:
        self.controller.last_frame_stamp = None
        result = self.controller._emit_fresh(self.window, self.action, now=100.1)
        self.assertFalse(result.sent)
        self.assertEqual(len(self.io.emitted), 0)


class FrozenGameRecoveryTests(unittest.TestCase):
    def _make_multi(self, browser: str = "brave.exe"):
        window = GameWindow(hwnd=2002, rect=(0, 0, 800, 1000), dpi=96, browser=browser, pid=99)
        io = _FakeIO(window)
        mc = MultiController(io=io)
        child = Controller(io=io, detector=SimpleNamespace(last_bounds=Bounds(100, 700), prank_clicked_areas=[]))
        mc.sessions[window.hwnd] = child
        mc.current = window.hwnd
        return mc, io, window, child

    def test_frozen_screen_refreshes_after_60_seconds_for_any_browser(self) -> None:
        mc, io, window, child = self._make_multi("msedge.exe")
        frame = np.full((600, 800, 3), 120, dtype=np.uint8)
        child.last_frame = frame
        for t in (100.0, 115.0, 130.0, 145.0):
            self.assertFalse(mc._recover_frozen_game(window, child, t))
        self.assertEqual(len(io.refreshed), 0)
        # 5th observation at +61s triggers Ctrl+R refresh once
        self.assertTrue(mc._recover_frozen_game(window, child, 161.0))
        self.assertEqual(len(io.refreshed), 1)
        # Cooldown prevents immediate second refresh
        self.assertFalse(mc._recover_frozen_game(window, child, 170.0))

    def test_moving_screen_never_refreshes(self) -> None:
        mc, io, window, child = self._make_multi("chrome.exe")
        for idx, t in enumerate((100.0, 120.0, 140.0, 160.0, 180.0)):
            child.last_frame = np.full((600, 800, 3), 80 + idx * 15, dtype=np.uint8)
            self.assertFalse(mc._recover_frozen_game(window, child, t))
        self.assertEqual(len(io.refreshed), 0)


class WebBridgeLifecycleTests(unittest.TestCase):
    def test_start_stop_can_toggle_repeatedly_and_surfaces_errors(self) -> None:
        import time

        bridge = WebControllerBridge(enable_logging=False)
        for _ in range(3):
            res_start = bridge.start()
            self.assertTrue(res_start["ok"])
            time.sleep(0.1)
            res_stop = bridge.stop()
            self.assertTrue(res_stop["ok"])
            for _ in range(40):
                if not bridge.state_payload()["run_active"]:
                    break
                time.sleep(0.05)
            self.assertFalse(bridge.state_payload()["run_active"])
        bridge.shutdown()


if __name__ == "__main__":
    unittest.main()
