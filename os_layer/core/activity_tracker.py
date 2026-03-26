"""
core/activity_tracker.py
System-level activity logger — window focus, typing bursts, clipboard, idle.
"""

import os, sys, time, json, queue, logging, threading, platform
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import (POLL_INTERVAL_S, IDLE_THRESHOLD_S, CLIPBOARD_CAPTURE,
                    MAX_CLIPBOARD_LEN, NEVER_TRACK_APPS,
                    NEVER_TRACK_TITLES_CONTAINING)

logger = logging.getLogger("neuralOS.tracker")
event_queue: queue.Queue = queue.Queue()   # shared with DataPipeline

# ── Privacy filter ─────────────────────────────────────────────────────────
def _is_private(app: str, title: str) -> bool:
    a, t = (app or "").lower(), (title or "").lower()
    return (any(b in a for b in NEVER_TRACK_APPS) or
            any(k in t for k in NEVER_TRACK_TITLES_CONTAINING))

def _emit(event_type, app_name=None, window_title=None, file_path=None, extra=None):
    if app_name and _is_private(app_name, window_title or ""):
        return
    event_queue.put({"ts": time.time(), "event_type": event_type,
                     "app_name": app_name, "window_title": window_title,
                     "file_path": file_path,
                     "extra_json": json.dumps(extra) if extra else None})

# ── Platform window detection ──────────────────────────────────────────────
class _WindowPoller:
    def __init__(self): self._os = platform.system()

    def current(self):
        try:
            if self._os == "Linux":   return self._linux()
            if self._os == "Darwin":  return self._macos()
            if self._os == "Windows": return self._windows()
        except Exception as e:
            logger.debug("window poll: %s", e)
        return None, None

    def _linux(self):
        try:
            from ewmh import EWMH
            ewmh = EWMH(); win = ewmh.getActiveWindow()
            if not win: return None, None
            title = ewmh.getWmName(win) or ""
            pid   = ewmh.getWmPid(win)
            return self._pid_name(pid), title
        except ImportError:
            import subprocess
            wid   = subprocess.check_output(["xdotool","getactivewindow"]).decode().strip()
            title = subprocess.check_output(["xdotool","getwindowname", wid]).decode().strip()
            return "unknown", title

    def _macos(self):
        import subprocess
        app   = subprocess.check_output(["osascript","-e",
            'tell application "System Events" to get name of first application process whose frontmost is true']
            ).decode().strip()
        try:
            title = subprocess.check_output(["osascript","-e",
                'tell application "System Events" to get title of first window of first application process whose frontmost is true']
                ).decode().strip()
        except Exception: title = ""
        return app, title

    def _windows(self):
        import ctypes, ctypes.wintypes
        user32 = ctypes.windll.user32
        hwnd   = user32.GetForegroundWindow()
        buf    = ctypes.create_unicode_buffer(user32.GetWindowTextLengthW(hwnd)+1)
        user32.GetWindowTextW(hwnd, buf, len(buf))
        pid = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return self._pid_name(pid.value), buf.value

    @staticmethod
    def _pid_name(pid):
        try:
            import psutil; return psutil.Process(pid).name()
        except Exception: return str(pid)

# ── Typing burst monitor ───────────────────────────────────────────────────
class _TypingMonitor:
    BUCKET_S = 10

    def __init__(self):
        self._count = 0; self._lock = threading.Lock()
        self._ctx   = [None, None]   # [app, title]

    def start(self):
        try:
            from pynput import keyboard
            keyboard.Listener(on_press=self._key).start()
            threading.Thread(target=self._flush, daemon=True).start()
        except ImportError:
            logger.warning("pynput missing — typing monitor disabled")

    def _key(self, _):
        with self._lock: self._count += 1

    def _flush(self):
        while True:
            time.sleep(self.BUCKET_S)
            with self._lock: count, self._count = self._count, 0
            if count:
                wpm = (count/5)/(self.BUCKET_S/60)
                _emit("typing_burst", app_name=self._ctx[0], window_title=self._ctx[1],
                      extra={"keystrokes": count, "est_wpm": round(wpm,1)})

    def update_ctx(self, app, title):
        self._ctx[0]=app; self._ctx[1]=title

# ── Clipboard monitor ──────────────────────────────────────────────────────
class _ClipboardMonitor:
    def start(self):
        if CLIPBOARD_CAPTURE:
            threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        last = ""
        while True:
            try:
                text = self._read()
                if text and text != last:
                    last = text
                    _emit("clipboard", extra={"snippet": text[:MAX_CLIPBOARD_LEN]})
            except Exception: pass
            time.sleep(3)

    def _read(self):
        o = platform.system()
        if o=="Darwin":
            import subprocess; return subprocess.check_output(["pbpaste"]).decode("utf-8","ignore")
        if o=="Linux":
            import subprocess
            return subprocess.check_output(["xclip","-selection","clipboard","-o"],
                                           stderr=subprocess.DEVNULL).decode("utf-8","ignore")
        if o=="Windows":
            import tkinter as tk; r=tk.Tk(); r.withdraw()
            try: return r.clipboard_get()
            except: return ""
            finally: r.destroy()
        return ""

# ── Main tracker ───────────────────────────────────────────────────────────
class ActivityTracker:
    """Start once; events flow into the global event_queue."""

    def __init__(self):
        self._poller    = _WindowPoller()
        self._typing    = _TypingMonitor()
        self._clipboard = _ClipboardMonitor()
        self._last_app  = self._last_title = None
        self._last_ts   = time.time()
        self._idle      = False

    def start(self):
        self._typing.start(); self._clipboard.start()
        threading.Thread(target=self._poll, daemon=True, name="tracker").start()
        logger.info("ActivityTracker started")

    def _poll(self):
        while True:
            app, title = self._poller.current()
            now = time.time()
            self._typing.update_ctx(app, title)
            if app != self._last_app or title != self._last_title:
                _emit("window_focus", app_name=app, window_title=title)
                self._last_app, self._last_title = app, title
                self._last_ts = now
                self._idle = False
            elif not self._idle and (now - self._last_ts) > IDLE_THRESHOLD_S:
                _emit("idle", extra={"idle_seconds": round(now-self._last_ts)})
                self._idle = True
            time.sleep(POLL_INTERVAL_S)

    @staticmethod
    def record_file_open(file_path: str, app_name: str = None):
        _emit("file_open", app_name=app_name, file_path=file_path)
