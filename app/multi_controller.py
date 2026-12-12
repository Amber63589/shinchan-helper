"""One input owner; independent sessions and recoverable focus suspension."""
import threading
import time
import numpy as np
from PIL import Image

from portable_controller import Controller, ACTIVE_INTERVAL, IDLE_INTERVAL, data_directory, detector_for, allowed_action
from browser_registry import SUPPORTED_BROWSERS


class MultiController(Controller):
    UNKNOWN_OBSERVATIONS = 4
    FROZEN_REFRESH_SECONDS = 60.0
    FROZEN_DIFF_THRESHOLD = 2.0
    FROZEN_MIN_OBSERVATIONS = 5

    def __init__(self, *, io=None, detector_factory=None, mode='general'):
        super().__init__(io=io)
        if mode not in {'general','ninja'}:
            raise ValueError('Unknown operation mode')
        self.detector_factory = detector_factory or (lambda directory: detector_for(directory, mode=mode))
        self.sessions = {}
        self.current = None
        self.handoff_ready = False
        self.unknown_observations = {}
        self.resume_requested = threading.Event()
        self.pause_reason = "已暫停；按開始或 F8 恢復"
        self.focus_suspended = False
        self.switching = None
        self.retry_after = {}
        self.switch_notes = {}
        self.recovery = {}
        self.frozen_state = {}
        self.blind_progress = {}
        self.tick_now = 0.0
        self.completion_handed_off = set()
        self.mode = mode
        self.ninja_previews = {}
        self.ninja_scan_at = -999.0
        self.ninja_scan_index = 0
        self.ninja_scan_interval = 0.25
        self.ninja_poll_at = None

    def _ninja_target(self, windows, foreground, now):
        """Read-only previews prioritize ready windows; never authorize input."""
        if self.ninja_poll_at is None:
            self.ninja_poll_at = now
        if now-self.ninja_scan_at >= self.ninja_scan_interval:
            self.ninja_scan_at = now
            self.ninja_scan_index %= len(windows)
            window = None
            for _ in range(len(windows)):
                candidate = windows[self.ninja_scan_index]
                self.ninja_scan_index = (self.ninja_scan_index + 1) % len(windows)
                if now >= self.retry_after.get(candidate.hwnd, 0):
                    window = candidate
                    break
            if window is not None:
                if self.cancelled() or self.io.foreground() != foreground:
                    self.ninja_previews.clear()
                    return None
                child = self.sessions[window.hwnd]
                previous = self.ninja_previews.pop(window.hwnd, None)
                try:
                    frame = self.io.capture(window)
                    detection = child.detector.commander_detect(frame)
                    bounds = child.detector.last_bounds
                    action = detection.actions[0] if detection.actions else None
                    valid = (action is not None and
                             allowed_action(detection, action, bounds, frame.shape))
                    stable = (valid and previous is not None and previous['window'] == window
                              and now-previous['at'] <= 2.5
                              and previous['scene'] == detection.state
                              and previous['action'] is not None
                              and abs(previous['action'][1]-action[1]) <= 4
                              and abs(previous['action'][2]-action[2]) <= 4)
                    self.ninja_previews[window.hwnd] = dict(window=window, scene=detection.state,
                                                          action=action, stable=stable, at=now)
                except (OSError, ValueError, RuntimeError) as error:
                    self.record({'event':'ninja_preview_error','hwnd':window.hwnd,'message':str(error)})
                if self.cancelled() or self.io.foreground() != foreground:
                    self.ninja_previews.clear()
                    return None
        ready = []
        for window in windows:
            preview = self.ninja_previews.get(window.hwnd)
            flow = self.sessions[window.hwnd].ninja
            if (flow is None or preview is None or not preview['stable']
                    or preview['window'] != window or now-preview['at'] > 2.5
                    or now < self.retry_after.get(window.hwnd,0)):
                continue
            score = 0
            if preview['scene'] == 'reward_claim' and flow.state != 'NINJA_WAIT_NEXT':
                score = 2
            if (preview['scene'] == 'known_wheel_start' and
                    (flow.state != 'NINJA_WAIT_START' or
                     (flow.deadline is not None and now >= flow.deadline))):
                score = 1
            if score:
                ready.append((score,window.hwnd))
        if not ready:
            return self.current
        # Equal priorities rotate from the current account, avoiding starvation.
        ids = [window.hwnd for window in windows]
        offset = ids.index(self.current)
        chosen = max(ready,key=lambda item:(item[0],-((ids.index(item[1])-offset-1)%len(ids))))[1]
        if chosen != self.current:
            self.record({'event':'ninja_ready_browser','hwnd':chosen,
                         'scene':self.ninja_previews[chosen]['scene']})
        return chosen

    def _child_event(self, window, event):
        if event.get('state') == 'blind_box' and event.get('event') == 'target_change_observed':
            self.blind_progress[window.hwnd] = self.tick_now
        self.record({**event, 'browser': window.browser, 'hwnd': window.hwnd})

    def resume(self):
        # UI thread requests; only worker thread changes scheduler state.
        self.resume_requested.set()

    def pause_all(self, reason):
        self.ninja_previews.clear()
        self.ninja_scan_at = -999.0
        self.frozen_state.clear()
        if not self.pause_event.is_set():
            self.record({"event": "all_paused", "reason": reason})
        self.pause_reason = reason
        self.pause_event.set()
        self.switching = None
        for child in self.sessions.values():
            child.auto_observation = None
            child.break_confirmation()
            child.rect_streak = child.scene_streak = 0
        self.status("paused", reason)

    def suspend_focus(self):
        self.ninja_previews.clear()
        self.ninja_scan_at = -999.0
        self.frozen_state.clear()
        if not self.focus_suspended:
            self.record({'event': 'focus_suspended'})
            for child in self.sessions.values():
                child.auto_observation = None
                child.break_confirmation()
                child.rect_streak = child.scene_streak = 0
        self.focus_suspended = True
        self.switching = None
        self.handoff_ready = False
        self.status('waiting_focus', '已離開遊戲；切回遊戲後自動重新辨識')

    def cancelled(self):
        if self.io.key_down(0x1B):
            self.stop_event.set()
        f8 = self.io.key_down(0x77)
        if f8 and not self.last_f8:
            if self.pause_event.is_set():
                self.resume_requested.set()
            else:
                self.pause_all("已暫停；按開始或 F8 恢復")
        self.last_f8 = f8
        if self.stop_event.is_set() or self.pause_event.is_set():
            return True
        if self.switching is not None:
            foreground = self.io.foreground()
            if foreground == 0:
                # Windows can report no foreground while activation settles.
                # tick owns the existing deadline; never permit input here.
                return True
            if (foreground not in {self.switching['origin'], self.switching['target']}
                    or (foreground in self.sessions and self.io.game_window() is None)):
                self.suspend_focus()
                return True
            return False
        if self.current is not None:
            foreground = self.io.game_window()
            if foreground is None or foreground.hwnd not in self.sessions:
                self.suspend_focus()
                return True
        return False

    def _refresh(self, windows):
        active = {window.hwnd: window for window in windows}
        for hwnd in list(self.sessions):
            previous = self.sessions[hwnd].window
            fresh = active.get(hwnd)
            exists = getattr(self.io, 'session_exists', None)
            missing = fresh is None and not (exists and previous and exists(previous))
            if missing or (fresh is not None and previous is not None and
                    (previous.browser != fresh.browser or
                     getattr(previous, 'pid', None) != getattr(fresh, 'pid', None))):
                self.record({'event': 'session_removed', 'hwnd': hwnd})
                del self.sessions[hwnd]
                for values in (self.recovery, self.frozen_state, self.retry_after, self.switch_notes,
                               self.blind_progress, self.unknown_observations):
                    values.pop(hwnd, None)
                if self.current == hwnd:
                    self.current = None
                    self.handoff_ready = False
        for window in windows:
            if window.hwnd in self.sessions:
                continue
            child = Controller(io=self.io, detector=self.detector_factory(data_directory() / window.browser))
            child.selected_hwnd = window.hwnd
            child.stop_event = self.stop_event
            child.pause_event = self.pause_event
            # Global hotkeys and focus checks also run during held mouse input.
            child.cancelled = self.cancelled
            child.record = lambda event, w=window: self._child_event(w, event)
            self.sessions[window.hwnd] = child
            self.recovery[window.hwnd] = {"unknown": 0, "refreshes": 0, "last": -999.0}

    def _can_handoff(self, window, child, *, fresh_detection=False):
        # Decisions follow a fresh detection, never a stabilizing tick or stale scene.
        if not fresh_detection:
            return False
        # A finished self-cloud round has no action during its repeat cooldown;
        # yield so another browser can keep progressing instead of pinning the
        # scheduler on this board's non-actionable target-switch scene.
        if child.target_switch_completed and child.target_switch_phase == 'done':
            return True
        pending = child.pending
        if (pending and pending['state'] in {'reward_card_popup','known_wheel_start'}
                and child.scene == pending['state'] and child.scene_streak >= 3
                and pending.get('attempts', 1) >= 2
                and self.tick_now - pending['at'] >= 3):
            # Preserve this browser's confirmation; an ignored dismiss must
            # not keep other accounts from handling their visible events.
            return True
        unknown = child.scene in {None, 'wait', 'unrecognized', 'waiting_chrome'}
        unknown = unknown or child.snapshot()['state'] in {'unrecognized', 'window_size'}
        count = self.unknown_observations.get(window.hwnd, 0) + 1 if unknown else 0
        self.unknown_observations[window.hwnd] = count
        if count >= self.UNKNOWN_OBSERVATIONS:
            bounds = getattr(child.detector, 'last_bounds', None)
            screenshot = None
            frame = getattr(child, 'last_frame', None)
            if frame is not None:
                try:
                    directory = data_directory() / 'unknown'
                    directory.mkdir(parents=True, exist_ok=True)
                    # Keep one latest diagnostic per managed browser, bounded
                    # across long unattended runs. Never capture another app.
                    path = directory / f'{window.browser}.png'
                    Image.fromarray(frame).save(path)
                    screenshot = str(path)
                except (OSError, ValueError) as error:
                    self.record({'event': 'unknown_screenshot_error', 'hwnd': window.hwnd,
                                 'message': str(error)})
            self.record({'event': 'unknown_handoff', 'browser': window.browser,
                         'screenshot': screenshot,
                         'hwnd': window.hwnd, 'dpi': window.dpi, 'rect': window.rect,
                         'title': window.title, 'previous_state': child.previous_scene,
                         'detector_reason': child.last_detection_reason,
                         'scene': child.scene, 'pending_state': (child.pending or {}).get('state'),
                         'last_action': (child.pending or {}).get('action', child.last_action),
                         'game_bounds': None if bounds is None else (bounds.left, bounds.right)})
            child.break_confirmation()
            self.unknown_observations[window.hwnd] = 0
            return True
        return (child.pending is None and child.scene_streak >= 2
                and child.scene in {'main_auto', 'blind_box_complete', 'ninja_running'})

    def _recover_blank_game(self, window, child, now):
        if child.ninja is not None:
            return False  # Unknown ninja animation is not board recovery evidence.
        state = self.recovery[window.hwnd]
        bounds = getattr(child.detector, 'last_bounds', None)
        if child.scene != 'wait' or bounds is None or bounds.width != 0:
            state["unknown"] = 0
            state.pop('since', None)
            return False
        state.setdefault('since', now)
        state["unknown"] += 1
        # Only fresh detections reach here. Reacquiring a browser does not
        # erase missing-game evidence, and pending input cannot hide it.
        # Let brief in-game transitions (about three seconds) finish before
        # treating an unrecognized frame as a missing game and refreshing.
        missing_seconds = 8.0
        if (state["unknown"] < 3 or now - state['since'] < missing_seconds
                or now - state["last"] < 30.0):
            return False
        if (self.cancelled() or self.io.foreground() != window.hwnd
                or self.io.game_window() != window):
            return False
        if self.io.refresh(window, self.cancelled):
            state["last"] = now
            state["refreshes"] += 1
            state["unknown"] = 0
            state.pop('since', None)
            child.pending = None
            child.detector.prank_clicked_areas.clear()
            child.fresh_rings = ()
            child.prank_active = child.prank_interrupted = False
            child.rect_streak = child.scene_streak = 0
            self.record({"event":"game_refresh_requested", "browser":window.browser,
                         "hwnd":window.hwnd, "attempt":state["refreshes"]})
            self.switch_notes[window.hwnd] = (
                "Edge 遊戲畫面消失，已重新整理；等待主畫面"
                if window.browser == 'msedge.exe'
                else "遊戲畫面消失，已重新整理；等待主畫面"
            )
            return True
        return False

    @staticmethod
    def _frozen_sample(frame, bounds):
        """Downsample the active game column into a tiny int16 grid for freeze checks."""
        if frame is None or getattr(frame, "ndim", 0) < 3:
            return None
        h, w = frame.shape[:2]
        if h < 64 or w < 64:
            return None
        if bounds is not None and bounds.width > 0:
            x1 = max(0, min(w - 1, int(bounds.left)))
            x2 = max(x1 + 1, min(w, int(bounds.right)))
        else:
            x1, x2 = 0, w
        y1, y2 = int(h * 0.18), int(h * 0.92)
        if y2 <= y1 + 16 or x2 <= x1 + 16:
            return None
        step_y = max(1, (y2 - y1) // 32)
        step_x = max(1, (x2 - x1) // 32)
        return frame[y1:y2:step_y, x1:x2:step_x, :3].astype(np.int16).copy()

    def _recover_frozen_game(self, window, child, now):
        """Refresh any managed browser whose game canvas has not moved for 60 seconds."""
        if child.ninja is not None:
            return False
        frame = getattr(child, "last_frame", None)
        bounds = getattr(child.detector, "last_bounds", None)
        sample = self._frozen_sample(frame, bounds)
        if sample is None:
            return False
        state = self.frozen_state.get(window.hwnd)
        if (state is None or state["sample"].shape != sample.shape
                or float(np.abs(sample - state["sample"]).mean()) >= self.FROZEN_DIFF_THRESHOLD):
            last_refresh = -999.0 if state is None else state["last_refresh"]
            self.frozen_state[window.hwnd] = {
                "sample": sample,
                "since": now,
                "observations": 1,
                "last_refresh": last_refresh,
            }
            return False
        state["observations"] += 1
        frozen_seconds = now - state["since"]
        if (state["observations"] < self.FROZEN_MIN_OBSERVATIONS
                or frozen_seconds < self.FROZEN_REFRESH_SECONDS
                or now - state["last_refresh"] < self.FROZEN_REFRESH_SECONDS):
            return False
        if (self.cancelled() or self.io.foreground() != window.hwnd
                or self.io.game_window() != window):
            return False
        if self.io.refresh(window, self.cancelled):
            state["last_refresh"] = now
            state["since"] = now
            state["observations"] = 0
            child.pending = None
            child.auto_observation = None
            child.detector.prank_clicked_areas.clear()
            child.fresh_rings = ()
            child.prank_active = child.prank_interrupted = False
            child.rect_streak = child.scene_streak = 0
            self.unknown_observations[window.hwnd] = 0
            self.record({
                "event": "frozen_game_refresh_requested",
                "browser": window.browser,
                "hwnd": window.hwnd,
                "frozen_seconds": round(frozen_seconds, 1),
            })
            self.switch_notes[window.hwnd] = "遊戲畫面卡住超過 60 秒，已自動重新整理"
            return True
        return False

    def tick(self, now=None):
        now = time.perf_counter() if now is None else now
        self.tick_now = now
        windows = self.io.game_windows()
        self._refresh(windows)
        self.cancelled()
        if self.stop_event.is_set():
            return IDLE_INTERVAL
        explicit_resume = self.resume_requested.is_set()
        if explicit_resume:
            self.resume_requested.clear()
            self.pause_event.clear()
            self.current = None
            self.switching = None
            for child in self.sessions.values():
                child.break_confirmation()
                child.rect_streak = child.scene_streak = 0
        if self.pause_event.is_set():
            self.status("paused", self.pause_reason)
            return IDLE_INTERVAL

        for browser in SUPPORTED_BROWSERS:
            if sum(w.browser == browser for w in windows) > 1:
                self.pause_all("同一瀏覽器找到多個小新視窗，請各保留一個，再按開始")
                return IDLE_INTERVAL
        active = {w.hwnd: w for w in windows}
        foreground = self.io.foreground()
        if self.switching is not None:
            switch = self.switching
            target = switch['target']
            if foreground == target and target in active:
                self.switching = None
                self.current = target
                self.handoff_ready = False
                self.switch_notes.pop(target, None)
                self.sessions[target].break_confirmation()
                self.sessions[target].rect_streak = self.sessions[target].scene_streak = 0
                self.unknown_observations[target] = 0
                self.record({'event':'switch_confirmed', 'target':target, 'before':switch['origin'], 'after':foreground})
                return ACTIVE_INTERVAL
            if now < switch['deadline'] and target in active:
                self.status('stabilizing', '正在確認瀏覽器切換，最多等待 1 秒')
                return ACTIVE_INTERVAL
            self.switching = None
            self.retry_after[target] = now + 2.0
            self.switch_notes[target] = '切換未成功，稍後重試'
            self.record({'event':'switch_timeout', 'target':target, 'before':switch['origin'], 'after':foreground})
            if foreground not in active:
                self.suspend_focus()
                return IDLE_INTERVAL
            self.current = foreground
            self.handoff_ready = False
        if not windows:
            self.status("waiting_chrome", "請開啟 Chrome／Brave／Firefox／Edge 的小新遊戲視窗；各保留一個且不要最小化")
            return IDLE_INTERVAL
        if foreground not in active and not explicit_resume:
            self.suspend_focus()
            return IDLE_INTERVAL
        if self.focus_suspended:
            self.focus_suspended = False
            self.current = None
            self.record({'event': 'focus_returned', 'hwnd': foreground})
        if self.current not in active or foreground != self.current:
            self.current = foreground if foreground in active else windows[0].hwnd
            self.handoff_ready = False
            self.unknown_observations[self.current] = 0
            self.sessions[self.current].break_confirmation()
            self.sessions[self.current].rect_streak = self.sessions[self.current].scene_streak = 0
        target = self.current
        if self.mode == 'ninja' and len(windows) > 1:
            target = self._ninja_target(windows,foreground,now)
            if target is None:
                self.suspend_focus()
                return IDLE_INTERVAL
        if (len(windows) > 1 and self.handoff_ready and target == self.current
                and (self.mode != 'ninja' or now-self.ninja_poll_at >= 5.0)):
            order = list(SUPPORTED_BROWSERS)
            ids = sorted(active, key=lambda hwnd: (order.index(active[hwnd].browser), hwnd))
            offset = ids.index(self.current)
            for step in range(1, len(ids)):
                candidate = ids[(offset + step) % len(ids)]
                if now >= self.retry_after.get(candidate, 0):
                    target = candidate
                    break
        if foreground != target:
            if self.mode == 'ninja':
                self.ninja_poll_at = now
            if self.stop_event.is_set() or self.pause_event.is_set():
                return IDLE_INTERVAL
            self.io.activate(active[target], foreground)
            self.record({'event':'switch_requested', 'target':target, 'before':foreground,
                         'native':getattr(self.io,'last_activation',None)})
            self.switching = dict(target=target, origin=foreground, deadline=now+1.0)
            # Confirmation happens on fresh subsequent ticks; no game input
            # is sent while the OS may still be processing the focus request.
            return ACTIVE_INTERVAL
        self.current = target
        child = self.sessions[target]
        child.last_f8 = self.last_f8
        previous_scene = child.scene
        previous_frame = child.last_frame
        fresh_detection = False
        try:
            interval = child.tick(now)
            fresh_detection = child.last_frame is not None and child.last_frame is not previous_frame
            if child.scene_streak >= 2 and child.scene in {
                'blind_box', 'prank_building', 'main_auto', 'main_go', 'reward_claim', 'jail_dice',
                'brown_dice', 'purple_collection'
            }:
                self.completion_handed_off.discard(target)
            if child.scene == 'blind_box' and previous_scene != 'blind_box':
                self.blind_progress[target] = now
        except Exception as error:
            child.break_confirmation()
            child.status("unrecognized", f"此視窗暫時無法處理：{error}")
            self.record({"event": "window_error", "hwnd": target, "message": str(error)})
            interval = IDLE_INTERVAL
        self.handoff_ready = self._can_handoff(active[target], child,
                                                fresh_detection=fresh_detection)
        if fresh_detection and self._recover_blank_game(active[target], child, now):
            return ACTIVE_INTERVAL
        if fresh_detection and self._recover_frozen_game(active[target], child, now):
            return ACTIVE_INTERVAL
        if self.pause_event.is_set():
            self.status("paused", self.pause_reason)
        else:
            summary = []
            browser_status = {}
            for window in windows:
                snap = self.sessions[window.hwnd].snapshot()
                browser_status[window.browser] = {'state': snap['state'], 'clicks': snap['clicks']}
                label = SUPPORTED_BROWSERS[window.browser]['display_name']
                detail = self.switch_notes.get(window.hwnd, snap['detail'])
                summary.append(f"{label}：{detail}（{snap['clicks']} 次）")
            snap = child.snapshot()
            self.status(snap['state'], "\n".join(summary),
                        browsers=browser_status,
                        clicks=sum(c.snapshot()['clicks'] for c in self.sessions.values()),
                        capture_ms=snap['capture_ms'], detect_ms=snap['detect_ms'], loop_ms=snap['loop_ms'])
        if len(windows) > 1:
            if self.handoff_ready:
                return ACTIVE_INTERVAL
            if self.unknown_observations.get(target, 0) > 0:
                return min(interval, 0.20)
        return interval
