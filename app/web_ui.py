"""Modern 60fps local Web UI shell (Edge --app mode) for Shinchan Helper.

Uses only Python standard library + existing MultiController backend.
Zero external packages required; game automation logic is untouched.
"""
from __future__ import annotations

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import mimetypes
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import threading
import time
from typing import Any
from urllib.parse import parse_qs, urlparse
import webbrowser

from browser_registry import SUPPORTED_BROWSERS
from share_app import STATE_LABELS, _make_logger

KIT_DIR = Path(__file__).parent / "assets" / "mint-cookie-kit"
HTML_PATH = KIT_DIR / "control_room.html"


def _fmt_ms(value: Any) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return f"{value:.1f}"
    return "—"


def _fmt_elapsed(seconds: int) -> str:
    return f"{seconds // 3600:02d}:{(seconds // 60) % 60:02d}:{seconds % 60:02d}"


def _controller_log_path() -> Path:
    local_data = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local_data) / "ShinchanHelper" / "controller.jsonl"


def _read_recent_logs(path: Path, limit: int = 30) -> list[str]:
    try:
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-80:]
    except OSError:
        return []
    out: list[str] = []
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
            detail = (
                messages.get(event)
                or item.get("detail")
                or item.get("message")
                or item.get("state")
                or str(event).replace("_", " ")
            )
            prefix = f"{browser} · " if browser else ""
            out.append(f"{time_part}  {prefix}{detail}".strip())
        except (json.JSONDecodeError, TypeError):
            continue
    return out[-limit:]


class WebControllerBridge:
    """Thread-safe bridge between local HTTP UI and MultiController."""

    def __init__(self, *, mode: str = "general", enable_logging: bool = True) -> None:
        if mode not in {"general", "ninja"}:
            raise ValueError("Unknown operation mode")
        self.selected_mode = mode
        self.lock = threading.Lock()
        self.controller: Any = None
        self.worker: threading.Thread | None = None
        self.stop_requested = threading.Event()
        self.run_active = False
        self.closing = False
        self.started_at: float | None = None
        self.last_error: str | None = None
        self.last_snapshot: dict[str, Any] = {}
        self.log_file = _controller_log_path()
        if enable_logging:
            self.logger, self.log_dir = _make_logger()
        else:
            self.logger, self.log_dir = None, None

    def start(self) -> dict[str, Any]:
        worker_to_join: threading.Thread | None = None
        with self.lock:
            if self.run_active and not self.closing and not self.stop_requested.is_set():
                if self.controller is not None and self.controller.pause_event.is_set():
                    if hasattr(self.controller, "resume"):
                        self.controller.resume()
                    else:
                        self.controller.resume_requested.set()
                    return {"ok": True, "action": "resumed"}
                return {"ok": True, "action": "already_running"}
            if self.closing or self.run_active:
                return {"ok": False, "reason": "stopping" if self.stop_requested.is_set() else "busy"}
            if self.worker is not None and self.worker.is_alive():
                worker_to_join = self.worker
        if worker_to_join is not None:
            worker_to_join.join(timeout=2.5)
        with self.lock:
            if self.closing or self.run_active or (self.worker is not None and self.worker.is_alive()):
                return {"ok": False, "reason": "busy"}
            self.controller = None
            self.last_error = None
            self.stop_requested.clear()
            self.run_active = True
            self.started_at = time.monotonic()
            self.worker = threading.Thread(
                target=self._run_controller, name="ShinchanWebController", daemon=False
            )
            self.worker.start()
            return {"ok": True, "action": "started"}

    def _run_controller(self) -> None:
        try:
            from multi_controller import MultiController

            controller = MultiController(mode="ninja") if self.selected_mode == "ninja" else MultiController()
            with self.lock:
                self.controller = controller
                if self.stop_requested.is_set():
                    controller.stop_event.set()
            if self.logger:
                self.logger.info("WebUI controller starting; mode=%s", self.selected_mode)
            controller.run()
        except BaseException as error:
            with self.lock:
                self.last_error = f"{type(error).__name__}：{error}"
            if self.logger:
                self.logger.exception("WebUI controller failed")
        finally:
            with self.lock:
                if self.controller is not None:
                    try:
                        self.last_snapshot = self.controller.snapshot()
                        if self.last_snapshot.get("state") == "error" and not self.last_error:
                            self.last_error = str(self.last_snapshot.get("detail") or "控制器執行發生錯誤")
                    except Exception:
                        pass
                self.run_active = False
                self.stop_requested.clear()
                self.started_at = None
                if self.worker is threading.current_thread():
                    self.worker = None

    def stop(self) -> dict[str, Any]:
        with self.lock:
            if not self.run_active:
                return {"ok": True, "action": "already_stopped"}
            self.stop_requested.set()
            if self.controller is not None:
                self.controller.stop_event.set()
            return {"ok": True, "action": "stopping"}

    def toggle_pause(self) -> dict[str, Any]:
        with self.lock:
            controller = self.controller
            if controller is None or not self.run_active:
                return {"ok": False, "paused": None}
            if controller.pause_event.is_set():
                if hasattr(controller, "resume"):
                    controller.resume()
                else:
                    controller.resume_requested.set()
                return {"ok": True, "paused": False}
            if hasattr(controller, "pause_all"):
                controller.pause_all("已由薄荷餅乾控制室暫停")
            else:
                controller.pause_event.set()
            return {"ok": True, "paused": True}

    def open_logs(self) -> dict[str, Any]:
        target = self.log_dir or self.log_file.parent
        try:
            target.mkdir(parents=True, exist_ok=True)
            os.startfile(str(target))
            return {"ok": True}
        except OSError as error:
            return {"ok": False, "error": str(error)}

    def shutdown(self) -> None:
        with self.lock:
            self.closing = True
            self.stop_requested.set()
            if self.controller is not None:
                self.controller.stop_event.set()
            worker = self.worker
        if worker is not None and worker.is_alive():
            worker.join(timeout=4.0)

    def state_payload(self) -> dict[str, Any]:
        with self.lock:
            run_active = self.run_active
            stopping = run_active and self.stop_requested.is_set()
            controller = self.controller
            started_at = self.started_at
            last_error = self.last_error
            snapshot = self.last_snapshot

        if controller is not None:
            try:
                snapshot = controller.snapshot()
                with self.lock:
                    self.last_snapshot = snapshot
            except Exception as error:
                last_error = f"無法讀取控制器狀態：{error}"

        if not last_error and snapshot and snapshot.get("state") == "error":
            last_error = str(snapshot.get("detail") or "控制器執行發生錯誤")

        paused = bool(controller is not None and controller.pause_event.is_set())
        if last_error:
            raw_state = "error"
            state_label = "執行發生錯誤"
            detail = last_error
        elif stopping:
            raw_state = "stopping"
            state_label = "正在停止"
            detail = "正在等待控制器安全結束。"
        elif run_active:
            raw_state = str(snapshot.get("state") or "starting")
            state_label = STATE_LABELS.get(raw_state, raw_state)
            detail = str(snapshot.get("detail") or "請切回遊戲視窗，控制器正在確認畫面。")
        else:
            raw_state = "stopped"
            state_label = "已停止"
            detail = "先開啟遊戲，按開始後 3 秒內切回遊戲視窗。"

        browsers_snap = snapshot.get("browsers", {}) if snapshot else {}
        browsers_out: dict[str, dict[str, Any]] = {}
        active_browsers = 0
        for key in SUPPORTED_BROWSERS:
            entry = browsers_snap.get(key)
            clicks = int(entry.get("clicks", 0) or 0) if entry else 0
            raw = entry.get("state", "wait") if entry else ("waiting_chrome" if run_active else "stopped")
            if not run_active:
                label = "已停止" if snapshot else "尚未開始"
                tone = "idle"
            else:
                label = STATE_LABELS.get(raw, raw)
                if raw == "error":
                    tone = "error"
                elif raw not in {"stopped", "wait", "waiting_chrome", "ready"}:
                    tone = "active"
                    active_browsers += 1
                else:
                    tone = "wait"
            browsers_out[key] = {"label": label, "clicks": clicks, "tone": tone}

        elapsed = _fmt_elapsed(int(time.monotonic() - started_at)) if (run_active and started_at) else "00:00:00"
        return {
            "run_active": run_active,
            "stopping": stopping,
            "paused": paused,
            "controller_ready": controller is not None,
            "raw_state": raw_state,
            "state_label": state_label,
            "detail": detail,
            "elapsed": elapsed,
            "clicks": int(snapshot.get("clicks", 0) or 0) if snapshot else 0,
            "active_browsers": active_browsers,
            "capture_ms": _fmt_ms(snapshot.get("capture_ms") if snapshot else None),
            "detect_ms": _fmt_ms(snapshot.get("detect_ms") if snapshot else None),
            "loop_ms": _fmt_ms(snapshot.get("loop_ms") if snapshot else None),
            "browsers": browsers_out,
            "logs": _read_recent_logs(self.log_file),
        }


def _find_app_browser() -> str | None:
    candidates = [
        Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("PROGRAMFILES", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("PROGRAMFILES", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("PROGRAMFILES", "")) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    for exe in ("msedge.exe", "chrome.exe", "brave.exe"):
        found = shutil.which(exe)
        if found:
            return found
    return None


def _make_server(bridge: WebControllerBridge, token: str, close_event: threading.Event, heartbeat: dict[str, float]) -> ThreadingHTTPServer:
    html_template = HTML_PATH.read_text(encoding="utf-8")
    injected_html = html_template.replace(
        "</head>",
        f"<script>window.__SHINCHAN_TOKEN__ = {json.dumps(token)};</script>\n</head>",
        1,
    ).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _authorized(self, query_token: str | None = None) -> bool:
            header_token = self.headers.get("X-Session-Token")
            return secrets.compare_digest(header_token or query_token or "", token)

        def _send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path in ("/", "/index.html"):
                close_event.clear()
                heartbeat["last"] = time.monotonic()
                heartbeat["seen"] = 1.0
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(injected_html)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(injected_html)
                return

            if parsed.path == "/api/state":
                if not self._authorized():
                    self._send_json({"error": "unauthorized"}, HTTPStatus.FORBIDDEN)
                    return
                close_event.clear()
                heartbeat["last"] = time.monotonic()
                heartbeat["seen"] = 1.0
                self._send_json(bridge.state_payload())
                return

            if parsed.path.startswith("/assets/"):
                rel = parsed.path[len("/assets/"):].lstrip("/")
                target = (KIT_DIR / rel).resolve()
                try:
                    target.relative_to(KIT_DIR.resolve())
                except ValueError:
                    self.send_error(HTTPStatus.FORBIDDEN)
                    return
                if not target.is_file():
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                data = target.read_bytes()
                ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "public, max-age=3600")
                self.end_headers()
                self.wfile.write(data)
                return

            self.send_error(HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            qtoken = qs.get("token", [None])[0]
            if not self._authorized(qtoken):
                self._send_json({"error": "unauthorized"}, HTTPStatus.FORBIDDEN)
                return

            if parsed.path == "/api/start":
                self._send_json(bridge.start())
            elif parsed.path == "/api/stop":
                self._send_json(bridge.stop())
            elif parsed.path == "/api/pause":
                self._send_json(bridge.toggle_pause())
            elif parsed.path == "/api/open-logs":
                self._send_json(bridge.open_logs())
            elif parsed.path == "/api/ping":
                heartbeat["last"] = time.monotonic()
                heartbeat["seen"] = 1.0
                self._send_json({"ok": True})
            elif parsed.path == "/api/close":
                close_event.set()
                self._send_json({"ok": True})
            else:
                self._send_json({"error": "not_found"}, HTTPStatus.NOT_FOUND)

    return ThreadingHTTPServer(("127.0.0.1", 0), Handler)


def _run_web_smoke(mode: str) -> dict[str, Any]:
    import urllib.request

    token = secrets.token_hex(16)
    close_event = threading.Event()
    heartbeat = {"last": time.monotonic(), "seen": 0.0}
    bridge = WebControllerBridge(mode=mode, enable_logging=False)
    server = _make_server(bridge, token, close_event, heartbeat)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"{base}/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
            html_ok = resp.status == 200 and "小新小幫手" in html and token in html
        req = urllib.request.Request(f"{base}/api/state", headers={"X-Session-Token": token})
        with opener.open(req, timeout=5) as resp:
            state = json.loads(resp.read().decode("utf-8"))
            state_ok = resp.status == 200 and state.get("raw_state") == "stopped" and len(state.get("browsers", {})) == 4
        with opener.open(f"{base}/assets/shinchan_helper.ico", timeout=5) as resp:
            ico_ok = resp.status == 200 and len(resp.read()) > 1000
        checks = {
            "html_loaded": html_ok,
            "state_api_ok": state_ok,
            "icon_asset_ok": ico_ok,
            "controller_not_imported": "portable_controller" not in sys.modules and "multi_controller" not in sys.modules,
            "window_title_safe_from_game_detector": "shinchan" not in html.lower().split("<title>")[1].split("</title>")[0],
        }
        return {"ok": all(checks.values()), "test": "web-smoke", "checks": checks, "port": port}
    finally:
        server.shutdown()
        server.server_close()
        bridge.shutdown()


def main(argv: list[str] | None = None, *, mode: str = "general") -> int:
    parser = argparse.ArgumentParser(description="小新小幫手 — 薄荷餅乾控制室（現代獨立視窗版）")
    parser.add_argument("--web-smoke", metavar="PATH", help="離線檢查現代介面伺服器與 API，不開啟視窗、不操作遊戲。")
    parser.add_argument("--classic", action="store_true", help="改用舊版 Tkinter 介面啟動。")
    args = parser.parse_args(argv)

    if args.classic:
        import share_app
        return share_app.main([], mode=mode)

    if args.web_smoke:
        report = _run_web_smoke(mode)
        Path(args.web_smoke).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return 0 if report.get("ok") else 1

    token = secrets.token_hex(16)
    close_event = threading.Event()
    heartbeat = {"last": time.monotonic(), "seen": 0.0}
    bridge = WebControllerBridge(mode=mode, enable_logging=True)
    server = _make_server(bridge, token, close_event, heartbeat)
    server_thread = threading.Thread(target=server.serve_forever, name="ShinchanWebUI", daemon=True)
    server_thread.start()

    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    browser_exe = _find_app_browser()
    proc: subprocess.Popen | None = None

    if browser_exe:
        local_data = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        profile_dir = Path(local_data) / "ShinchanHelper" / "webui-profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            browser_exe,
            f"--app={url}",
            f"--user-data-dir={profile_dir}",
            "--window-size=1100,760",
            "--new-window",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-background-timer-throttling",
            "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows",
        ]
        try:
            proc = subprocess.Popen(cmd)
        except OSError:
            webbrowser.open(url)
    else:
        webbrowser.open(url)

    launched_at = time.monotonic()
    close_since: float | None = None
    try:
        while True:
            if close_event.is_set():
                if close_since is None:
                    close_since = time.monotonic()
                elif time.monotonic() - close_since >= 2.0:
                    break
            else:
                close_since = None

            proc_running = proc is not None and proc.poll() is None
            # Only treat process exit as window closure if Edge actually stayed open
            # for >3s (otherwise it merely handed off to an existing profile process).
            proc_owned_window = proc is not None and not proc_running and (time.monotonic() - launched_at > 3.0)
            if proc_owned_window and heartbeat["seen"] > 0 and (time.monotonic() - heartbeat["last"] > 3.0):
                if bridge.logger:
                    bridge.logger.info("WebUI closing: app window process exited")
                break
            if not proc_running and heartbeat["seen"] > 0 and (time.monotonic() - heartbeat["last"] > 120.0):
                if bridge.logger:
                    bridge.logger.info("WebUI closing: heartbeat timeout without live app process")
                break
            time.sleep(0.35)
    except KeyboardInterrupt:
        pass
    finally:
        if close_event.is_set() and bridge.logger:
            bridge.logger.info("WebUI closing: window close event received")
        bridge.shutdown()
        server.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
