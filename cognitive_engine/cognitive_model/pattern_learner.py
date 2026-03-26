"""cognitive_model/pattern_learner.py — Behavioral pattern detection."""
import time
from collections import defaultdict
from datetime import datetime
from typing import List, Dict, Any
import numpy as np


class PatternLearner:
    def __init__(self):
        self.sequences: List[Dict] = []
        self.time_routines: Dict = defaultdict(lambda: defaultdict(list))
        self.transition_times: Dict = defaultdict(lambda: defaultdict(list))
        self._last_ts: float = 0; self._last_app: str = ""

    def ingest(self, app, event):
        now = time.time(); dt = datetime.fromtimestamp(now)
        self.sequences.append({"app":app,"event":event,"ts":now,"weekday":dt.weekday(),"hour":dt.hour})
        if self._last_app and self._last_app != app and event == "open":
            elapsed = now - self._last_ts
            if elapsed < 300: self.transition_times[self._last_app][app].append(elapsed)
        self.time_routines[dt.weekday()][dt.hour].append(app)
        self._last_app = app; self._last_ts = now

    def detect_routines(self):
        routines = []
        for weekday, hours in self.time_routines.items():
            for hour, apps in hours.items():
                if len(apps) < 5: continue
                freq = defaultdict(int)
                for a in apps: freq[a] += 1
                top_app, top_count = max(freq.items(), key=lambda x:x[1])
                conf = top_count / len(apps)
                if conf >= 0.5:
                    day = ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"][weekday]
                    routines.append({"label":f"{day} {hour:02d}:00 → {top_app}","weekday":weekday,
                        "hour":hour,"apps":list(freq.keys()),"primary_app":top_app,"confidence":round(conf,2)})
        return sorted(routines, key=lambda x:x["confidence"], reverse=True)

    def detect_context_switches(self, window_seconds=300):
        cutoff = time.time() - window_seconds
        recent = [e for e in self.sequences if e["ts"]>=cutoff and e["event"]=="open"]
        if len(recent) < 2: return {"switching_rate":0,"is_fragmented":False}
        unique = len(set(e["app"] for e in recent))
        rate   = len(recent)/(window_seconds/60)
        return {"switching_rate":round(rate,2),"unique_apps_in_window":unique,"is_fragmented":rate>3 or unique>6}

    def get_focus_app_pairs(self):
        co: Dict = defaultdict(lambda: defaultdict(int)); window=10
        for i in range(len(self.sequences)-window):
            wa = list(set(e["app"] for e in self.sequences[i:i+window]))
            for j,a in enumerate(wa):
                for b in wa[j+1:]: co[a][b]+=1; co[b][a]+=1
        pairs=[]; seen=set()
        for a,nb in co.items():
            for b,c in nb.items():
                k=tuple(sorted([a,b]))
                if k not in seen and c>=3: pairs.append({"apps":list(k),"co_occurrence":c}); seen.add(k)
        return sorted(pairs,key=lambda x:x["co_occurrence"],reverse=True)[:10]

    def get_avg_transition_time(self, from_app, to_app):
        times = self.transition_times.get(from_app,{}).get(to_app,[])
        return float(np.mean(times[-20:])) if times else None
