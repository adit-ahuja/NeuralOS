"""
workspace/layout_predictor.py
Predictive layout transitions — learns your time-of-day and project patterns
and pre-warms the correct layout BEFORE Person 1 signals a state change.

Uses a simple frequency table over (hour_of_day, day_of_week) → state.
After MIN_HISTORY_FOR_PREDICT sessions it starts predicting
PREDICTION_LOOKAHEAD_M minutes before the usual transition time.
"""
import os,sys,time,json,logging,threading,collections
from datetime import datetime
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
from config import MIN_HISTORY_FOR_PREDICT, PREDICTION_LOOKAHEAD_M
from core.database import fetch_all
logger=logging.getLogger("neuralOS.predictor")

class LayoutPredictor:
    def __init__(self, layout_engine):
        self._engine = layout_engine
        self._model  = collections.defaultdict(lambda: collections.Counter())
        # key: (hour, weekday) → Counter of states
        self._trained = False

    def train(self):
        """Build frequency model from layout_history."""
        rows = fetch_all("SELECT ts, layout_name FROM layout_history ORDER BY ts")
        for r in rows:
            dt = datetime.fromtimestamp(r["ts"])
            key = (dt.hour, dt.weekday())
            self._model[key][r["layout_name"]] += 1
        total = sum(sum(c.values()) for c in self._model.values())
        self._trained = total >= MIN_HISTORY_FOR_PREDICT
        logger.info("Predictor trained on %d data points. Ready=%s", total, self._trained)

    def start(self):
        """Run prediction loop in background."""
        self.train()
        threading.Thread(target=self._loop, daemon=True, name="predictor").start()

    def _loop(self):
        while True:
            time.sleep(60)   # check every minute
            if not self._trained:
                self.train(); continue
            self._predict()

    def _predict(self):
        """Look PREDICTION_LOOKAHEAD_M minutes ahead and pre-apply layout."""
        future_ts = time.time() + PREDICTION_LOOKAHEAD_M * 60
        dt        = datetime.fromtimestamp(future_ts)
        key       = (dt.hour, dt.weekday())
        if key not in self._model: return
        best_state = self._model[key].most_common(1)[0][0]
        if best_state != self._engine._current:
            logger.info("Predictive layout pre-warm → %s (in ~%dmin)", best_state, PREDICTION_LOOKAHEAD_M)
            self._engine.apply_layout(best_state, trigger="prediction",
                reason=f"Pattern: you usually switch to '{best_state}' around {dt.strftime('%H:%M')} on {dt.strftime('%A')}")

    def get_upcoming(self) -> dict:
        """Return predicted layout for the next few hours (for overlay display)."""
        now = time.time()
        upcoming = []
        for offset_m in [15, 30, 60, 120]:
            dt  = datetime.fromtimestamp(now + offset_m*60)
            key = (dt.hour, dt.weekday())
            if key in self._model:
                state = self._model[key].most_common(1)[0][0]
                upcoming.append({"in_minutes": offset_m, "predicted_state": state,
                                  "at_time": dt.strftime("%H:%M")})
        return {"predictions": upcoming, "trained": self._trained}
