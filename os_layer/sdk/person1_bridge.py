"""
sdk/person1_bridge.py
Integration bridge between Person 1's Cognitive Engine and Person 2's OS layer.

Responsibilities:
  1. Poll Person 1's GET /api/state every PERSON1_POLL_INTERVAL_S seconds
  2. Translate Person 1's schema → Person 2's internal cognitive state format
  3. Feed translated state into CognitiveBridge.receive()
  4. Forward Person 2's activity events → Person 1's POST /api/event
  5. Proxy block evaluation requests → Person 1's POST /api/block/evaluate
  6. Fetch predictions → Person 1's GET /api/predict

Person 1's output schema (port 8765):
  GET /api/state →
    {
      "cognitive_load": 0.72,
      "focus_score":    0.65,
      "webcam": {
        "blink_rate": 14.2,
        "gaze_stability": 0.80,
        "eye_openness": 0.91,
        "microsleep": false,
        "confidence": 0.90
      },
      "typing": {
        "wpm": 58.4,
        "error_rate": 0.03,
        "iki_ms": 190.2,
        "is_idle": false
      },
      "blocker": {"is_active": false, "session_blocks": 2},
      "ts": 1712345678.0
    }

Person 2's internal schema (what CognitiveBridge.receive() expects):
  {
    "state":       "focused",    # focused | fatigued | distracted | flow | idle
    "load_score":  0.72,         # pass-through
    "confidence":  0.90,         # from webcam.confidence
    "factors":     ["high_error_rate", "gaze_stable"],
    "timestamp":   1712345678.0
  }
"""

import os, sys, time, json, logging, threading
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import (
    PERSON1_HOST, PERSON1_PORT, PERSON1_POLL_INTERVAL_S, PERSON1_TIMEOUT_S,
    STATE_FLOW_LOAD_MAX, STATE_FLOW_FOCUS_MIN,
    STATE_FOCUSED_LOAD_MAX, STATE_FOCUSED_FOCUS_MIN,
    STATE_FATIGUED_LOAD_MIN, STATE_FATIGUED_FOCUS_MAX,
    STATE_DISTRACTED_LOAD_MIN, STATE_DISTRACTED_FOCUS_MAX,
)

logger = logging.getLogger("neuralOS.p1bridge")

try:
    import urllib.request
    import urllib.error
    HAS_URLLIB = True
except ImportError:
    HAS_URLLIB = False


class Person1Bridge:
    """
    Polls Person 1's Cognitive Engine and feeds translated state into
    Person 2's CognitiveBridge. Also forwards events and block requests.
    """

    BASE_URL = f"http://{PERSON1_HOST}:{PERSON1_PORT}"

    def __init__(self, cognitive_bridge=None, data_pipeline=None):
        self._cognitive_bridge = cognitive_bridge
        self._pipeline         = data_pipeline
        self._running          = False
        self._last_p1_state    = None     # raw last response from Person 1
        self._connected        = False
        self._consecutive_failures = 0
        self._lock             = threading.Lock()

    # ── Start / Stop ──────────────────────────────────────────────────────

    def start(self):
        """Start polling loop + event forwarding subscription."""
        self._running = True
        # Poll Person 1 state
        threading.Thread(target=self._poll_loop, daemon=True, name="p1bridge.poll").start()
        # Subscribe to activity events from DataPipeline and forward them
        if self._pipeline:
            self._pipeline.subscribe(self._on_activity_event)
        logger.info("Person1Bridge started → polling %s every %ds",
                    self.BASE_URL, PERSON1_POLL_INTERVAL_S)

    def stop(self):
        self._running = False

    # ── Status ────────────────────────────────────────────────────────────

    @property
    def is_connected(self) -> bool:
        return self._connected

    def get_raw_state(self) -> dict | None:
        with self._lock:
            return dict(self._last_p1_state) if self._last_p1_state else None

    # ── Block evaluation proxy ────────────────────────────────────────────

    def evaluate_block(self, app_switching_to: str, current_app: str = "") -> dict:
        """
        Ask Person 1 whether to block an app switch.
        Returns Person 1's block decision dict, or a default allow if P1 is down.
        """
        payload = json.dumps({
            "app_switching_to": app_switching_to,
            "current_app":      current_app,
        }).encode()
        try:
            result = self._post("/api/block/evaluate", payload)
            return result
        except Exception as e:
            logger.debug("block/evaluate failed: %s", e)
            return {"block": False, "reason": "Person 1 unavailable", "mode": "none",
                    "override_wait_sec": 0, "suggestion": ""}

    # ── Predictions proxy ─────────────────────────────────────────────────

    def get_predictions(self, current_app: str = "") -> list:
        """
        Fetch next-action predictions from Person 1.
        Returns list of prediction dicts.
        """
        try:
            data = self._get(f"/api/predict?current_app={current_app}")
            return data.get("predictions", [])
        except Exception as e:
            logger.debug("predictions fetch failed: %s", e)
            return []

    # ── Model summary ─────────────────────────────────────────────────────

    def get_model_summary(self) -> dict:
        try:
            return self._get("/api/model/summary")
        except Exception:
            return {}

    def get_patterns(self) -> dict:
        try:
            return self._get("/api/model/patterns")
        except Exception:
            return {}

    # ── Blocker log ───────────────────────────────────────────────────────

    def get_blocker_log(self) -> dict:
        try:
            return self._get("/api/blocker/log")
        except Exception:
            return {"log": [], "stats": {}}

    # ── Poll loop ─────────────────────────────────────────────────────────

    def _poll_loop(self):
        while self._running:
            try:
                raw = self._get("/api/state")
                with self._lock:
                    self._last_p1_state = raw
                self._connected = True
                self._consecutive_failures = 0

                # Translate and feed into Person 2's cognitive bridge
                translated = self._translate(raw)
                if self._cognitive_bridge:
                    self._cognitive_bridge.receive(translated)

            except Exception as e:
                self._consecutive_failures += 1
                if self._consecutive_failures == 1:
                    logger.warning("Person 1 unreachable: %s", e)
                elif self._consecutive_failures % 30 == 0:
                    logger.warning("Person 1 still unreachable (%d failures)", self._consecutive_failures)
                self._connected = False

            time.sleep(PERSON1_POLL_INTERVAL_S)

    # ── Activity event forwarder ──────────────────────────────────────────

    def _on_activity_event(self, event: dict):
        """
        Called by DataPipeline on every activity event.
        Forwards window_focus events to Person 1 as app open/focus events.
        """
        if event.get("event_type") != "window_focus":
            return
        app = event.get("app_name") or ""
        if not app:
            return
        payload = json.dumps({
            "app":      app,
            "event":    "focus",
            "duration": 0.0,
        }).encode()
        try:
            self._post("/api/event", payload)
        except Exception:
            pass  # best-effort; P1 may not be running yet

    # ── Schema translator ─────────────────────────────────────────────────

    def _translate(self, raw: dict) -> dict:
        """
        Converts Person 1's raw output → Person 2's cognitive state schema.

        Person 1 output:
          cognitive_load (0-1), focus_score (0-1),
          webcam.confidence, typing.is_idle, typing.error_rate, ...

        Person 2 expects:
          state, load_score, confidence, factors, timestamp
        """
        load        = raw.get("cognitive_load", 0.5)
        focus       = raw.get("focus_score", 0.5)
        webcam      = raw.get("webcam", {})
        typing      = raw.get("typing", {})
        confidence  = float(webcam.get("confidence", 0.7))

        # ── State classification ──────────────────────────────────────────
        if typing.get("is_idle", False):
            state = "idle"
        elif load < STATE_FLOW_LOAD_MAX and focus >= STATE_FLOW_FOCUS_MIN:
            state = "flow"
        elif load < STATE_FOCUSED_LOAD_MAX and focus >= STATE_FOCUSED_FOCUS_MIN:
            state = "focused"
        elif load > STATE_DISTRACTED_LOAD_MIN and focus < STATE_DISTRACTED_FOCUS_MAX:
            state = "distracted"
        elif load > STATE_FATIGUED_LOAD_MIN and focus < STATE_FATIGUED_FOCUS_MAX:
            state = "fatigued"
        else:
            state = "focused"  # default middle-ground

        # ── Factor extraction ─────────────────────────────────────────────
        factors = []
        if typing.get("error_rate", 0) > 0.08:
            factors.append("high_error_rate")
        if typing.get("wpm", 60) < 20 and not typing.get("is_idle"):
            factors.append("slow_typing")
        if typing.get("wpm", 60) > 90:
            factors.append("fast_typing")
        if webcam.get("gaze_stability", 1.0) < 0.45:
            factors.append("gaze_wandering")
        if webcam.get("gaze_stability", 1.0) > 0.75:
            factors.append("gaze_stable")
        if webcam.get("microsleep", False):
            factors.append("microsleep_detected")
        if webcam.get("eye_openness", 1.0) < 0.45:
            factors.append("eye_drooping")
        if webcam.get("blink_rate", 15) > 28:
            factors.append("high_blink_rate")
        if load > 0.75:
            factors.append("cognitive_overload")
        if focus > 0.80:
            factors.append("deep_focus")
        if raw.get("blocker", {}).get("is_active"):
            factors.append("distraction_blocked")

        return {
            "state":     state,
            "load_score": round(float(load), 3),
            "confidence": round(confidence, 3),
            "factors":   factors,
            "timestamp": raw.get("ts", time.time()),
            # Pass-through extras for overlay display
            "_raw_focus":  round(float(focus), 3),
            "_raw_webcam": webcam,
            "_raw_typing": typing,
        }

    # ── HTTP helpers ──────────────────────────────────────────────────────

    def _get(self, path: str) -> dict:
        url = self.BASE_URL + path
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=PERSON1_TIMEOUT_S) as resp:
            return json.loads(resp.read().decode())

    def _post(self, path: str, body: bytes) -> dict:
        url = self.BASE_URL + path
        req = urllib.request.Request(
            url, data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=PERSON1_TIMEOUT_S) as resp:
            return json.loads(resp.read().decode())
