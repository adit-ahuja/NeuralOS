"""
workspace/layout_engine.py
Receives cognitive state from Person 1 and rearranges the OS workspace.

Layout presets:
  focused    → one primary app fullscreen, dock hidden, notifications silent
  fatigued   → two windows side-by-side (split_two), break reminder
  distracted → all visible windows tiled in a 2×2 grid (grid_snap), nudge
  flow       → fullscreen primary, all distractions blocked
  idle       → minimal, dock visible, notifications normal

Platform window management:
  Linux   → wmctrl + xdpyinfo/xrandr  (apt install wmctrl x11-utils)
  macOS   → osascript / AppleScript   (built-in)
  Windows → ctypes / win32 api        (built-in)

All platform calls are wrapped in try/except — if a tool is missing the
layout degrades gracefully (notifications/dock still change, windows don't).
"""
import os, sys, json, time, logging, platform, subprocess, re
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import LAYOUT_TRANSITION_MS
from core.database import insert_one, fetch_all

logger = logging.getLogger("neuralOS.layout")

PRESETS = {
    "focused":    {"description": "Single app fullscreen, dock hidden, notifications off",
                   "dock_visible": False, "notification_mode": "silent",
                   "window_mode": "fullscreen_primary", "distraction_block": True},
    "fatigued":   {"description": "Relaxed split layout, break reminder active",
                   "dock_visible": True,  "notification_mode": "normal",
                   "window_mode": "split_two",          "distraction_block": False},
    "distracted": {"description": "Snap all windows to grid, nudge user to refocus",
                   "dock_visible": True,  "notification_mode": "silent",
                   "window_mode": "grid_snap",          "distraction_block": True},
    "flow":       {"description": "Clean desktop, all distractions blocked",
                   "dock_visible": False, "notification_mode": "silent",
                   "window_mode": "fullscreen_primary", "distraction_block": True},
    "idle":       {"description": "Minimal layout, save state",
                   "dock_visible": True,  "notification_mode": "normal",
                   "window_mode": "none",               "distraction_block": False},
}


class LayoutEngine:
    def __init__(self, project_memory=None):
        self._current            = "idle"
        self._proj_mem           = project_memory
        self._last_action_reason = ""
        self._mode               = "auto"   # "auto" | "nudge"
        self._os                 = platform.system()

    # ── Cognitive state entry point ───────────────────────────────────────
    def on_cognitive_state(self, state_obj: dict):
        state      = state_obj.get("state", "idle")
        load       = state_obj.get("load_score", 0.5)
        factors    = state_obj.get("factors", [])
        confidence = state_obj.get("confidence", 0.5)
        if confidence < 0.4:
            return
        if state == self._current:
            return
        reason = self._build_reason(state, load, factors)
        if self._mode == "nudge":
            self._emit_nudge(state, reason)
        else:
            self.apply_layout(state, trigger="cognitive_state", reason=reason)

    def apply_layout(self, state: str, trigger: str = "manual", reason: str = ""):
        if state not in PRESETS:
            logger.warning("Unknown state: %s", state); return
        preset = PRESETS[state]
        self._last_action_reason = reason
        logger.info("Layout → %s | %s", state, reason)

        self._set_notifications(preset["notification_mode"])
        self._arrange_windows(preset["window_mode"])
        if preset["dock_visible"]: self._show_dock()
        else:                      self._hide_dock()

        insert_one("layout_history", {"ts": time.time(), "trigger": trigger,
            "layout_name": state, "state_at_trigger": json.dumps({"reason": reason})})
        self._current = state

    def last_action_explanation(self) -> dict:
        return {"layout": self._current, "reason": self._last_action_reason,
                "preset": PRESETS.get(self._current, {})}

    def get_history(self, limit=20) -> list:
        rows = fetch_all("SELECT * FROM layout_history ORDER BY ts DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def set_mode(self, mode: str):
        assert mode in ("auto", "nudge"); self._mode = mode

    def manual_override(self, state: str, correction_feedback: dict = None):
        self.apply_layout(state, trigger="manual", reason="User override")
        return correction_feedback

    # ══════════════════════════════════════════════════════════════════════
    # Window arrangement dispatcher
    # ══════════════════════════════════════════════════════════════════════

    def _arrange_windows(self, mode: str):
        if mode == "none": return
        try:
            {"fullscreen_primary": self._fullscreen_primary,
             "split_two":          self._split_two,
             "grid_snap":          self._grid_snap}[mode]()
        except KeyError:
            pass
        except Exception as e:
            logger.debug("_arrange_windows(%s) failed: %s", mode, e)

    # ── Fullscreen ────────────────────────────────────────────────────────

    def _fullscreen_primary(self):
        if self._os == "Linux":
            subprocess.run(["wmctrl", "-r", ":ACTIVE:", "--maximize"],
                           capture_output=True, timeout=3)
        elif self._os == "Darwin":
            sw, sh = self._screen_size()
            if sw:
                self._macos_set_front_window(0, 0, sw, sh)
        elif self._os == "Windows":
            self._win_show(self._win_foreground_hwnd(), 3)  # SW_MAXIMIZE=3

    # ── Split two (fatigued) ──────────────────────────────────────────────

    def _split_two(self):
        sw, sh = self._screen_size()
        if not sw:
            logger.debug("split_two: screen size unavailable"); return
        hw = sw // 2
        positions = [(0, 0, hw, sh), (hw, 0, hw, sh)]

        if self._os == "Linux":
            for (wid, _), (x, y, w, h) in zip(self._linux_wins()[:2], positions):
                self._linux_unmaximize(wid)
                subprocess.run(["wmctrl", "-ir", wid, "-e", f"0,{x},{y},{w},{h}"],
                               capture_output=True, timeout=3)

        elif self._os == "Darwin":
            script = f"""
tell application "System Events"
    set wl to {{}}
    repeat with proc in (every application process whose visible is true)
        repeat with win in windows of proc
            set end of wl to {{proc, win}}
        end repeat
    end repeat
    if (count of wl) >= 1 then
        set {{p, w}} to item 1 of wl
        set position of w to {{0, 0}}; set size of w to {{{hw}, {sh}}}
    end if
    if (count of wl) >= 2 then
        set {{p, w}} to item 2 of wl
        set position of w to {{{hw}, 0}}; set size of w to {{{hw}, {sh}}}
    end if
end tell"""
            subprocess.run(["osascript", "-e", script], capture_output=True, timeout=10)

        elif self._os == "Windows":
            for hwnd, (x, y, w, h) in zip(self._win_visible_hwnds()[:2], positions):
                self._win_show(hwnd, 9)                    # SW_RESTORE=9
                self._win_set_pos(hwnd, x, y, w, h)

    # ── Grid snap (distracted) ────────────────────────────────────────────

    def _grid_snap(self):
        sw, sh = self._screen_size()
        if not sw:
            logger.debug("grid_snap: screen size unavailable"); return
        hw, hh = sw // 2, sh // 2
        grid = [(0, 0, hw, hh), (hw, 0, hw, hh),
                (0, hh, hw, hh), (hw, hh, hw, hh)]

        if self._os == "Linux":
            wins = self._linux_wins()
            for i, (wid, _) in enumerate(wins):
                if i < 4:
                    x, y, w, h = grid[i]
                    self._linux_unmaximize(wid)
                    subprocess.run(["wmctrl", "-ir", wid, "-e", f"0,{x},{y},{w},{h}"],
                                   capture_output=True, timeout=3)
                else:
                    subprocess.run(["wmctrl", "-ir", wid, "-b", "add,hidden"],
                                   capture_output=True, timeout=3)

        elif self._os == "Darwin":
            grid_as  = "{{0,0},{%d,0},{0,%d},{%d,%d}}"  % (hw, hh, hw, hh)
            sizes_as = "{%d,%d}" % (hw, hh)
            script = f"""
tell application "System Events"
    set wl to {{}}
    repeat with proc in (every application process whose visible is true)
        repeat with win in windows of proc
            set end of wl to {{proc, win}}
        end repeat
    end repeat
    set px to {{{0},{hw},{0},{hw}}}
    set py to {{{0},{0},{hh},{hh}}}
    repeat with i from 1 to (count of wl)
        set {{p, win}} to item i of wl
        if i <= 4 then
            set position of win to {{item i of px, item i of py}}
            set size of win to {{{hw}, {hh}}}
        else
            set miniaturized of win to true
        end if
    end repeat
end tell"""
            subprocess.run(["osascript", "-e", script], capture_output=True, timeout=10)

        elif self._os == "Windows":
            for i, hwnd in enumerate(self._win_visible_hwnds()):
                if i < 4:
                    x, y, w, h = grid[i]
                    self._win_show(hwnd, 9)
                    self._win_set_pos(hwnd, x, y, w, h)
                else:
                    self._win_show(hwnd, 6)                # SW_MINIMIZE=6

    # ══════════════════════════════════════════════════════════════════════
    # Notifications & dock
    # ══════════════════════════════════════════════════════════════════════

    def _set_notifications(self, mode: str):
        silent = (mode == "silent")
        try:
            if self._os == "Darwin":
                val = "true" if silent else "false"
                subprocess.run(["defaults", "write",
                                 "com.apple.notificationcenterui",
                                 "doNotDisturb", "-bool", val],
                               capture_output=True, timeout=3)
            elif self._os == "Linux":
                val = "false" if silent else "true"   # show-banners
                r = subprocess.run(["gsettings", "set",
                                    "org.gnome.desktop.notifications",
                                    "show-banners", val],
                                   capture_output=True, timeout=3)
                if r.returncode != 0:                  # try KDE
                    action = "blockNotifications" if silent else "unblockNotifications"
                    subprocess.run(["qdbus", "org.kde.knotify", "/Notify", action],
                                   capture_output=True, timeout=3)
        except Exception as e:
            logger.debug("_set_notifications: %s", e)

    def _hide_dock(self):
        try:
            if self._os == "Darwin":
                subprocess.run(["defaults", "write", "com.apple.dock",
                                 "autohide", "-bool", "true"],
                               capture_output=True, timeout=3)
                subprocess.run(["killall", "Dock"], capture_output=True, timeout=3)
            elif self._os == "Linux":
                subprocess.run(["gsettings", "set",
                                 "org.gnome.shell.extensions.dash-to-dock",
                                 "dock-fixed", "false"],
                               capture_output=True, timeout=3)
        except Exception as e:
            logger.debug("_hide_dock: %s", e)

    def _show_dock(self):
        try:
            if self._os == "Darwin":
                subprocess.run(["defaults", "write", "com.apple.dock",
                                 "autohide", "-bool", "false"],
                               capture_output=True, timeout=3)
                subprocess.run(["killall", "Dock"], capture_output=True, timeout=3)
            elif self._os == "Linux":
                subprocess.run(["gsettings", "set",
                                 "org.gnome.shell.extensions.dash-to-dock",
                                 "dock-fixed", "true"],
                               capture_output=True, timeout=3)
        except Exception as e:
            logger.debug("_show_dock: %s", e)

    # ══════════════════════════════════════════════════════════════════════
    # Screen size — cross-platform
    # ══════════════════════════════════════════════════════════════════════

    def _screen_size(self) -> tuple:
        try:
            if self._os == "Linux":   return self._ss_linux()
            if self._os == "Darwin":  return self._ss_macos()
            if self._os == "Windows": return self._ss_windows()
        except Exception as e:
            logger.debug("_screen_size: %s", e)
        return (0, 0)

    def _ss_linux(self):
        try:
            out = subprocess.check_output(["xdpyinfo"], timeout=3).decode("utf-8","ignore")
            m = re.search(r"dimensions:\s+(\d+)x(\d+)", out)
            if m: return int(m.group(1)), int(m.group(2))
        except (FileNotFoundError, subprocess.TimeoutExpired): pass
        out = subprocess.check_output(["xrandr","--current"],timeout=3).decode("utf-8","ignore")
        m = re.search(r"current (\d+) x (\d+)", out)
        if m: return int(m.group(1)), int(m.group(2))
        return (0, 0)

    def _ss_macos(self):
        out = subprocess.check_output(
            ["osascript", "-e",
             "tell application \"Finder\" to get bounds of window of desktop"],
            timeout=5).decode().strip()
        p = [int(x.strip()) for x in out.split(",")]
        return p[2], p[3]

    def _ss_windows(self):
        import ctypes
        u = ctypes.windll.user32
        return u.GetSystemMetrics(0), u.GetSystemMetrics(1)

    # ══════════════════════════════════════════════════════════════════════
    # Linux window helpers
    # ══════════════════════════════════════════════════════════════════════

    def _linux_wins(self) -> list:
        """Return [(wid, title)] for all visible user windows."""
        try:
            out = subprocess.check_output(["wmctrl", "-lG"], timeout=3
                                          ).decode("utf-8", "ignore")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return []
        skip = {"desktop", "", "xfce4-panel", "gnome-shell", "kwin",
                "xfdesktop", "lxpanel"}
        result = []
        for line in out.strip().splitlines():
            p = line.split(None, 7)
            if len(p) >= 8:
                title = p[7].strip()
                if title.lower() not in skip:
                    result.append((p[0], title))
        return result

    def _linux_unmaximize(self, wid: str):
        subprocess.run(["wmctrl", "-ir", wid, "-b",
                         "remove,maximized_vert,maximized_horz"],
                       capture_output=True, timeout=3)

    # ══════════════════════════════════════════════════════════════════════
    # macOS window helpers
    # ══════════════════════════════════════════════════════════════════════

    def _macos_set_front_window(self, x: int, y: int, w: int, h: int):
        script = f"""
tell application "System Events"
    set p to first application process whose frontmost is true
    set position of (first window of p) to {{{x}, {y}}}
    set size of (first window of p) to {{{w}, {h}}}
end tell"""
        subprocess.run(["osascript", "-e", script], capture_output=True, timeout=5)

    # ══════════════════════════════════════════════════════════════════════
    # Windows (ctypes) helpers
    # ══════════════════════════════════════════════════════════════════════

    def _win_visible_hwnds(self) -> list:
        import ctypes
        WS_VISIBLE  = 0x10000000
        WS_MINIMIZE = 0x20000000
        result, hwnd = [], ctypes.windll.user32.GetTopWindow(None)
        while hwnd:
            style = ctypes.windll.user32.GetWindowLongW(hwnd, -16)
            if (style & WS_VISIBLE) and not (style & WS_MINIMIZE):
                n = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
                if n > 0:
                    buf = ctypes.create_unicode_buffer(n + 1)
                    ctypes.windll.user32.GetWindowTextW(hwnd, buf, n + 1)
                    if buf.value.strip() not in ("Program Manager", ""):
                        result.append(hwnd)
            hwnd = ctypes.windll.user32.GetWindow(hwnd, 2)  # GW_HWNDNEXT=2
        return result

    def _win_foreground_hwnd(self):
        import ctypes
        return ctypes.windll.user32.GetForegroundWindow()

    def _win_show(self, hwnd, cmd: int):
        import ctypes
        ctypes.windll.user32.ShowWindow(hwnd, cmd)

    def _win_set_pos(self, hwnd, x: int, y: int, w: int, h: int):
        import ctypes
        ctypes.windll.user32.SetWindowPos(
            hwnd, None, x, y, w, h, 0x0004 | 0x0040  # NOZORDER|SHOWWINDOW
        )

    # ══════════════════════════════════════════════════════════════════════
    # Helpers
    # ══════════════════════════════════════════════════════════════════════

    @staticmethod
    def _build_reason(state, load, factors) -> str:
        parts = [f"State: {state}", f"Load: {load:.0%}"]
        if factors: parts.append("Signals: " + ", ".join(factors))
        return " | ".join(parts)

    @staticmethod
    def _emit_nudge(state, reason):
        logger.info("[NUDGE] Suggested layout '%s': %s", state, reason)
