"""Small, thread-safe Windows UI for the local Shinchan controller."""

from __future__ import annotations

import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
import math
import os
from pathlib import Path
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any
from PIL import Image, ImageTk


APP_TITLE = "小新小幫手 v0.1.59"
POLL_MS = 250
STATE_LABELS = {
    'ninja_running': '忍者遊戲進行中',
    "known_collection_close": "關閉動感卡收集計畫",
    "known_share_close": "關閉分享視窗",
    "known_facebook_dismiss": "點空白處關閉 Facebook 活動",
    "known_character_close": "關閉不理不理左衛門角色頁",
    "known_card_claim": "領取動感卡", "known_flight_intro": "紙飛機開場",
    "known_flight_start": "開始紙飛機遊戲", "known_flight_claim": "領取紙飛機金幣",
    "known_album_confirm": "關閉限定卡組公告", "known_album_help_close": "關閉活動說明",
    "known_album_close": "關閉限定卡組",
    "waiting_focus": "等待切回遊戲",
    "reward_card_popup": "獎勵卡片視窗",
    "safe_close_popup": "關閉已確認彈窗",
    "event_transition": "等待活動畫面穩定",
    "event_popup": "關閉活動彈窗",
    "ready": "準備就緒", "starting": "準備啟動", "paused": "已暫停",
    "stopped": "已停止", "error": "執行發生錯誤", "waiting_chrome": "等待遊戲視窗",
    "window_size": "請調整視窗", "stabilizing": "確認視窗位置",
    "unrecognized": "尚未辨識畫面", "waiting_change": "等待畫面變化",
    "main_auto": "遊戲 AUTO 運作中", "main_go": "準備啟用 AUTO",
    "blind_box": "盲盒", "blind_box_complete": "盲盒已湊齊三個", "prank_building": "搗蛋黃圈", "jail_dice": "監獄骰子",
    "brown_dice": "褐色骰子", "purple_collection": "紫色收集模式",
    "reward_claim": "領取獎勵", "blocked": "目標不在允許範圍",
    "dry_run": "只辨識，不點擊", "confirming": "確認場景", "wait": "等待辨識",
    "facebook_overlay": "等待關閉綁定提示", "profile_popup": "人物資訊視窗",
    "activity_next_page": "活動視窗下一頁",
    "target_switch_popup": "目標清單視窗",
    "firework_continue": "煙火挑戰：按繼續",
    "firework_close": "煙火挑戰：關閉視窗",
    "fruit_box": "水果三選一：隨機選箱",
}


def _ensure_standard_streams() -> None:
    """Windowed executables have no console; libraries may still print."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def _make_logger() -> tuple[logging.Logger, Path | None]:
    logger = logging.getLogger("ShinchanHelper.ui")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    local_data = os.environ.get("LOCALAPPDATA")
    log_dir = Path(local_data) / "ShinchanHelper" if local_data else None
    if log_dir is not None:
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            if not logger.handlers:
                handler = RotatingFileHandler(
                    log_dir / "ui.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
                )
                handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
                logger.addHandler(handler)
            return logger, log_dir
        except OSError:
            pass
    logger.addHandler(logging.NullHandler())
    return logger, None


def _error_text(error: BaseException) -> str:
    return f"{type(error).__name__}：{str(error).strip() or '沒有提供詳細訊息'}"


def _milliseconds(value: Any) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return f"{value:.1f}"
    return "—"


class HelperApp:
    """All Tk access stays on the UI thread; the worker only posts messages."""

    def __init__(self, root: tk.Tk, *, enable_logging: bool = True, mode: str = 'general') -> None:
        if mode not in {'general', 'ninja'}:
            raise ValueError('Unknown operation mode')
        self.app_title = '小新小幫手 v0.1.59 — 薄荷餅乾控制室'
        self.root = root
        self.controller: Any = None
        self.worker: threading.Thread | None = None
        self.messages: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.stop_requested = threading.Event()
        self.run_active = False
        self.selected_mode = mode
        self.closing = False
        self.last_error: str | None = None
        self.snapshot_error_reported = False
        self.started_at: float | None = None
        if enable_logging:
            self.logger, self.log_dir = _make_logger()
        else:
            self.logger = logging.getLogger("ShinchanHelper.ui.smoke")
            self.logger.addHandler(logging.NullHandler())
            self.logger.propagate = False
            self.log_dir = None

        from red_theme import build_ui
        build_ui(self, self.app_title)
        self._set_controls()
        root.after(POLL_MS, self._poll)

    def _set_controls(self) -> None:
        stopping = self.run_active and self.stop_requested.is_set()
        paused = self.controller is not None and self.controller.pause_event.is_set()
        self.start_button.configure(text="▶  開始")
        self.stop_button.configure(text="正在停止…" if stopping else "■  停止")
        self.start_button.configure(state="disabled" if (self.run_active and not paused) or stopping or self.closing else "normal")
        self.stop_button.configure(state="disabled" if (not self.run_active) or stopping or self.closing else "normal")
        if hasattr(self, "pause_button"):
            self.pause_button.configure(
                text="▶  繼續" if paused else "Ⅱ  暫停",
                state="normal" if self.run_active and self.controller is not None and not stopping and not self.closing else "disabled",
            )

    def toggle_run(self) -> None:
        """Backward-compatible helper; the v0.1.37 UI exposes separate buttons."""
        if self.run_active:
            self.stop()
        else:
            self.start()

    def open_log_folder(self) -> None:
        if self.log_dir is None:
            return
        try:
            os.startfile(str(self.log_dir))
        except OSError as error:
            self.logger.exception('Unable to open log directory')
            messagebox.showerror(APP_TITLE, '無法開啟紀錄資料夾：' + _error_text(error))

    def start(self) -> None:
        if self.run_active and not self.closing and not self.stop_requested.is_set():
            if self.controller is not None and self.controller.pause_event.is_set():
                self.controller.resume_requested.set()
            return
        if self.closing:
            return
        if not self.run_active and self.worker is not None and self.worker.is_alive():
            self.worker.join(timeout=1.5)
        if self.run_active or (self.worker is not None and self.worker.is_alive()):
            if self.worker is not None and not self.worker.is_alive():
                self.run_active = False
                self.worker = None
            else:
                self.detail_text.set("上一個控制器仍在結束中，請稍候 1 秒再按開始。")
                return
        self.controller = None
        self.last_error = None
        self.snapshot_error_reported = False
        self.stop_requested.clear()
        self.run_active = True
        self.started_at = time.monotonic()
        self.state_text.set("正在準備")
        self.detail_text.set("請回到小新 Chrome／Brave／Firefox／Edge 視窗；控制器啟動後有 3 秒準備時間。")
        self.metrics_text.set("點擊 0 次　擷取 — ms　辨識 — ms　每輪 — ms")
        self._set_controls()
        self.worker = threading.Thread(target=self._run_controller, name="ShinchanController", daemon=False)
        try:
            self.worker.start()
        except BaseException as error:
            self.run_active = False
            self.last_error = _error_text(error)
            self.logger.exception("Unable to start controller thread")
            self.state_text.set("無法啟動")
            self.detail_text.set(self.last_error)
            self._set_controls()

    def _run_controller(self) -> None:
        try:
            # Lazy import keeps --ui-smoke independent of desktop capture/input.
            from multi_controller import MultiController

            # The share build is direct-auto; there is no preview switch to
            # leave the user wondering why a target was not clicked.
            controller = MultiController(mode='ninja') if self.selected_mode == 'ninja' else MultiController()
            self.messages.put(("ready", controller))
            if self.stop_requested.is_set():
                controller.stop_event.set()
            self.logger.info("Controller starting; direct_auto=True mode=%s", self.selected_mode)
            controller.run()
        except BaseException as error:
            self.logger.exception("Controller failed")
            self.messages.put(("error", _error_text(error)))
        finally:
            self.messages.put(("finished", None))

    def stop(self) -> None:
        if not self.run_active:
            return
        self.stop_requested.set()
        if self.controller is not None:
            self.controller.stop_event.set()
        self.state_text.set("正在停止")
        self.detail_text.set("正在等待控制器結束。")
        self._set_controls()

    def close(self) -> None:
        if self.closing:
            return
        self.closing = True
        self.stop_requested.set()
        if self.controller is not None:
            self.controller.stop_event.set()
        self._set_controls()
        if self.worker is None or not self.worker.is_alive():
            self.root.destroy()
            return
        self.state_text.set("正在關閉")
        self.detail_text.set("已送出停止要求，等待控制器結束後關閉視窗。")

    def _render_snapshot(self) -> dict[str, Any]:
        if self.controller is None:
            return {}
        try:
            snapshot = self.controller.snapshot()
            self.metrics_text.set(
                f"點擊 {snapshot.get('clicks', 0)} 次　"
                f"擷取 {_milliseconds(snapshot.get('capture_ms'))} ms　"
                f"辨識 {_milliseconds(snapshot.get('detect_ms'))} ms　"
                f"每輪 {_milliseconds(snapshot.get('loop_ms'))} ms"
            )
            if not self.last_error and not self.stop_requested.is_set() and not self.closing:
                state = str(snapshot.get("state") or "執行中")
                self.state_text.set(STATE_LABELS.get(state, state))
                self.detail_text.set(str(snapshot.get("detail") or "正在確認遊戲畫面。"))
                if state == "error":
                    self.last_error = self.detail_text.get()
            return snapshot
        except Exception as error:
            if not self.snapshot_error_reported:
                self.logger.exception("Unable to read controller status")
                self.snapshot_error_reported = True
            self.last_error = "無法讀取控制器狀態；已要求停止。" + _error_text(error)
            self.stop_requested.set()
            self.controller.stop_event.set()
            return {}

    def _poll(self) -> None:
        try:
            while True:
                try:
                    kind, payload = self.messages.get_nowait()
                except queue.Empty:
                    break
                if kind == "ready":
                    self.controller = payload
                    if self.stop_requested.is_set():
                        self.controller.stop_event.set()
                elif kind == "error":
                    self.last_error = payload

            final_snapshot = self._render_snapshot()
            if self.run_active and self.worker is not None and not self.worker.is_alive():
                self.run_active = False
                self.worker = None
                if not self.last_error:
                    if final_snapshot.get("state") == "blind_box_complete":
                        self.state_text.set(STATE_LABELS["blind_box_complete"])
                        self.detail_text.set(str(final_snapshot.get("detail") or "已停止開盲盒。"))
                    else:
                        self.state_text.set("已停止")
                        if self.stop_requested.is_set():
                            self.detail_text.set("已停止；按開始即可重新啟動。")
                        elif self.controller is None:
                            self.detail_text.set("控制器已結束；按開始即可重新啟動。")
                self.stop_requested.clear()
                self.logger.info("Controller thread ended")
            if self.last_error and not self.closing:
                self.state_text.set("執行發生錯誤")
                self.detail_text.set(self.last_error)
            if self.closing:
                if self.worker is None or not self.worker.is_alive():
                    self.root.destroy()
                    return
            from red_theme import render_dashboard
            render_dashboard(self, final_snapshot)
            self._set_controls()
        except Exception:
            self.logger.exception("UI poll loop error")
        finally:
            if not self.closing and self.root.winfo_exists():
                self.root.after(POLL_MS, self._poll)


def _write_report(path: str, report: dict[str, Any]) -> None:
    target = Path(path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _run_ui_smoke(mode: str = 'general') -> dict[str, Any]:
    root: tk.Tk | None = None
    report: dict[str, Any] = {"ok": False, "test": "ui-smoke"}
    try:
        root = tk.Tk()
        app = HelperApp(root, enable_logging=False, mode=mode)
        root.withdraw()

        def inspect_widgets() -> None:
            try:
                root.deiconify()
                root.geometry("1040x720")
                root.update()
                narrow_main_width = app.browser_row_frames[next(iter(app.browser_row_frames))][0].winfo_width()
                root.geometry("1400x900")
                root.update()
                wide_main_width = app.browser_row_frames[next(iter(app.browser_row_frames))][0].winfo_width()
                root.withdraw()
                root.update_idletasks()
                buttons = [str(app.start_button.cget("text")), str(app.stop_button.cget("text"))]
                checks = {
                    "title": root.title() == app.app_title,
                    "button_labels": buttons == ["▶  開始", "■  停止"],
                    "start_enabled": app.start_button.cget("state") != "disabled",
                    "stop_disabled_before_start": app.stop_button.cget("state") == "disabled",
                    "pause_control_present": hasattr(app, "pause_button"),
                    "pause_disabled_before_start": app.pause_button.cget("state") == "disabled",
                    "dessert_control_ui": hasattr(app, "browser_rows") and hasattr(app, "total_clicks_text") and hasattr(app, "log_text") and hasattr(app, "dessert_banner"),
                    "window_resize_reflows_browser_rows": wide_main_width > narrow_main_width > 0,
                    "direct_auto": not hasattr(app, "dry_run_checkbox") and not hasattr(app, "dry_run"),
                    "no_controller_created": app.controller is None,
                    "no_worker_started": app.worker is None and not app.run_active,
                    "controller_not_imported": "portable_controller" not in sys.modules,
                    "window_withdrawn": root.state() == "withdrawn",
                    "layout_created": app.start_button.winfo_reqwidth() > 0,
                }
                report.update(
                    ok=all(checks.values()),
                    checks=checks,
                    tk_version=str(root.tk.call("info", "patchlevel")),
                    title=root.title(),
                    buttons=buttons,
                    requested_size=[root.winfo_reqwidth(), root.winfo_reqheight()],
                    browser_row_widths=[narrow_main_width, wide_main_width],
                    desktop_capture=False,
                    input_sent=False,
                )
            except BaseException as error:
                report["error"] = _error_text(error)
            finally:
                root.destroy()

        root.after(80, inspect_widgets)
        root.mainloop()
    except BaseException as error:
        report["error"] = _error_text(error)
        if root is not None:
            try:
                root.destroy()
            except tk.TclError:
                pass
    return report


def main(argv: list[str] | None = None, *, mode: str = 'general') -> int:
    _ensure_standard_streams()
    parser = argparse.ArgumentParser(description="小新本機小幫手：按開始後直接自動操作，直到停止或 ESC。")
    tests = parser.add_mutually_exclusive_group()
    tests.add_argument("--self-test", metavar="PATH", help="執行控制器離線自我檢查，將 JSON 報告寫到指定路徑。")
    tests.add_argument("--ui-smoke", metavar="PATH", help="只檢查介面，不建立控制器、不擷取桌面、不點擊。")
    args = parser.parse_args(argv)
    if args.self_test or args.ui_smoke:
        if args.ui_smoke:
            report = _run_ui_smoke(mode)
            report_path = args.ui_smoke
        else:
            report_path = args.self_test
            try:
                from portable_controller import run_self_test

                report = run_self_test()
                if not isinstance(report, dict):
                    raise TypeError("run_self_test 必須回傳 dict")
                if "ok" not in report:
                    report = {**report, "ok": False, "error": "自我檢查缺少頂層 ok 結果"}
            except BaseException as error:
                report = {"ok": False, "test": "self-test", "error": _error_text(error)}
        try:
            _write_report(report_path, report)
        except OSError as error:
            print(f"無法寫入測試報告：{_error_text(error)}", file=sys.stderr)
            return 2
        return 0 if report.get("ok") is True else 1
    try:
        root = tk.Tk()
        app = HelperApp(root, mode=mode)
        root.mainloop()
        return 0
    except BaseException as error:
        logger, _ = _make_logger()
        logger.exception("Unable to open application")
        try:
            messagebox.showerror(APP_TITLE, "無法開啟程式：\n" + _error_text(error))
        except Exception:
            print(_error_text(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

