import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
"""cognitive_model/user_model.py — Personal cognitive model."""
import json, os, time, pickle
from collections import defaultdict, deque
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np
try:
    from sklearn.ensemble import GradientBoostingClassifier
    from sklearn.preprocessing import LabelEncoder
    HAS_SKLEARN = True
except ImportError:
    HAS_SKLEARN = False

import sys; from ce_config import DATA_DIR, MODEL_DIR, HISTORY_DAYS


class UserCognitiveModel:
    def __init__(self, user_id="default"):
        self.user_id = user_id
        self.data_path  = Path(DATA_DIR)  / user_id
        self.model_path = Path(MODEL_DIR) / user_id
        self.data_path.mkdir(parents=True, exist_ok=True)
        self.model_path.mkdir(parents=True, exist_ok=True)

        self.session_start     = time.time()
        self.app_history: deque = deque(maxlen=500)
        self.focus_events: deque = deque(maxlen=1000)
        self.app_frequency: dict = defaultdict(int)
        self.workflow_chains: dict = defaultdict(lambda: defaultdict(int))
        self.hourly_productivity: dict = defaultdict(list)
        self.peak_hours: list = []
        self.sequence_model = None
        self.label_encoder  = LabelEncoder() if HAS_SKLEARN else None
        self._load_persistent_data()

    def record_app_event(self, app_name, event, duration=0.0):
        ts = time.time()
        entry = {"ts": ts, "app": app_name, "event": event, "duration": duration}
        self.app_history.append(entry)
        self.app_frequency[app_name] += 1
        if event == "open" and len(self.app_history) >= 2:
            prev = self.app_history[-2]
            if prev["app"] != app_name:
                self.workflow_chains[prev["app"]][app_name] += 1
        self._save_event_log(entry)

    def record_focus_score(self, score):
        ts = time.time()
        hour = datetime.fromtimestamp(ts).hour
        self.focus_events.append({"ts": ts, "score": score})
        self.hourly_productivity[hour].append(score)
        self._update_peak_hours()

    def get_energy_curve(self):
        return {h: float(np.mean(s[-30:])) for h, s in self.hourly_productivity.items() if s}

    def get_workflow_suggestions(self, current_app, top_k=3):
        chain = self.workflow_chains.get(current_app, {})
        if not chain: return []
        total = sum(chain.values())
        ranked = sorted(chain.items(), key=lambda x: x[1], reverse=True)[:top_k]
        return [{"app": a, "probability": c/total} for a, c in ranked]

    def get_focus_trend(self, window_minutes=30):
        cutoff = time.time() - window_minutes*60
        recent = [e["score"] for e in self.focus_events if e["ts"] >= cutoff]
        if not recent: return {"mean": 0.5, "trend": "unknown", "variance": 0}
        mean = float(np.mean(recent)); variance = float(np.var(recent))
        mid = len(recent)//2
        if mid > 0:
            delta = np.mean(recent[mid:]) - np.mean(recent[:mid])
            trend = "improving" if delta>0.05 else ("declining" if delta<-0.05 else "stable")
        else: trend = "stable"
        return {"mean": mean, "trend": trend, "variance": variance}

    def get_peak_hours(self): return self.peak_hours[:3]

    def get_model_summary(self):
        return {
            "user_id": self.user_id,
            "session_duration_min": (time.time()-self.session_start)/60,
            "apps_used": len(self.app_frequency),
            "top_apps": sorted(self.app_frequency.items(), key=lambda x:x[1], reverse=True)[:5],
            "peak_hours": self.get_peak_hours(),
            "energy_curve": self.get_energy_curve(),
            "focus_trend": self.get_focus_trend(),
            "workflow_chains_learned": sum(len(v) for v in self.workflow_chains.values()),
        }

    def train_sequence_model(self):
        if not HAS_SKLEARN or len(self.app_history) < 50: return
        apps = [e["app"] for e in self.app_history]
        self.label_encoder.fit(apps)
        window=5; X, y = [], []; encoded = self.label_encoder.transform(apps)
        for i in range(window, len(encoded)):
            X.append(encoded[i-window:i]); y.append(encoded[i])
        if len(X) < 20: return
        X, y = np.array(X), np.array(y)
        self.sequence_model = GradientBoostingClassifier(n_estimators=50, max_depth=3)
        self.sequence_model.fit(X, y)
        with open(self.model_path/"sequence_model.pkl","wb") as f:
            pickle.dump((self.sequence_model, self.label_encoder), f)

    def predict_next_app(self):
        if not HAS_SKLEARN or self.sequence_model is None or len(self.app_history)<5: return []
        recent_apps = [e["app"] for e in list(self.app_history)[-5:]]
        try:
            encoded = self.label_encoder.transform(recent_apps)
            proba   = self.sequence_model.predict_proba([encoded])[0]
            top = sorted(zip(self.sequence_model.classes_, proba), key=lambda x:x[1], reverse=True)[:3]
            return [{"app": self.label_encoder.inverse_transform([c])[0], "confidence": float(p)}
                    for c,p in top if p>0.1]
        except Exception: return []

    def _update_peak_hours(self):
        self.peak_hours = [h for h,_ in sorted(self.get_energy_curve().items(), key=lambda x:x[1], reverse=True)]

    def _save_event_log(self, entry):
        log_file = self.data_path / f"events_{datetime.now().strftime('%Y%m%d')}.jsonl"
        with open(log_file,"a") as f: f.write(json.dumps(entry)+"\n")

    def _load_persistent_data(self):
        cutoff = datetime.now() - timedelta(days=HISTORY_DAYS)
        for lf in sorted(self.data_path.glob("events_*.jsonl")):
            try:
                d = datetime.strptime(lf.stem.replace("events_",""), "%Y%m%d")
                if d < cutoff: continue
            except ValueError: continue
            with open(lf) as f:
                for line in f:
                    try:
                        e = json.loads(line.strip())
                        if e.get("app"): self.app_frequency[e["app"]] += 1
                    except: continue
        mf = self.model_path / "sequence_model.pkl"
        if mf.exists():
            with open(mf,"rb") as f:
                self.sequence_model, self.label_encoder = pickle.load(f)
