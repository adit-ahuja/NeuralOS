"""
sdk/cognitive_bridge.py
Interface contract between Person 1's Cognitive Engine and Person 2's OS layer.

Person 1 POSTs to /cognitive/state  (or calls receive() directly).
Person 2 reads via get_latest_state() and subscribes via on_state_change().

Also handles correction feedback loop:
  User corrects OS → send_correction() → Person 1 improves their model.
"""
import time,logging,threading
logger=logging.getLogger("neuralOS.bridge")
from core.database import insert_one

class CognitiveBridge:
    def __init__(self, layout_engine=None):
        self._latest     = None
        self._layout     = layout_engine
        self._callbacks  = []
        self._lock       = threading.Lock()

    # ── Called by Person 1 (via API POST or direct call) ──────────────────
    def receive(self, state_obj: dict):
        """
        Expected schema:
          {"state":"focused","load_score":0.7,"confidence":0.9,
           "factors":["typing_speed_drop"],"timestamp":1234567}
        """
        state_obj.setdefault("timestamp", time.time())
        with self._lock:
            self._latest = state_obj
        # Persist
        insert_one("cognitive_states",{
            "ts":         state_obj["timestamp"],
            "state":      state_obj.get("state","unknown"),
            "load_score": state_obj.get("load_score"),
            "confidence": state_obj.get("confidence"),
            "factors_json": str(state_obj.get("factors",[])),
        })
        # Notify layout engine
        if self._layout:
            self._layout.on_cognitive_state(state_obj)
        # Notify other subscribers
        for cb in self._callbacks:
            try: cb(state_obj)
            except Exception as e: logger.debug("bridge cb err: %s",e)
        logger.debug("Received state: %s (load=%.2f)", state_obj.get("state"), state_obj.get("load_score",0))

    # ── Called by Person 2 components ─────────────────────────────────────
    def get_latest_state(self) -> dict | None:
        with self._lock: return dict(self._latest) if self._latest else None

    def on_state_change(self, callback):
        """Subscribe to every state update."""
        self._callbacks.append(callback)

    # ── Correction feedback (User or app corrects the model) ──────────────
    def send_correction(self, correction: dict):
        """
        Passes correction back to Person 1.
        In production this would call Person 1's correction endpoint.
        Here we log it so Person 1 can consume it.
        """
        if correction:
            logger.info("Correction sent to cognitive engine: %s", correction)
            insert_one("cognitive_states",{
                "ts":         time.time(),
                "state":      correction.get("corrected_to","unknown"),
                "load_score": None,
                "confidence": 1.0,
                "factors_json": '["user_correction"]',
            })
