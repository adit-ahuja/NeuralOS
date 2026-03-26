"""
knowledge/insight_generator.py
Generates human-readable insights from sessions + graph.
  - Daily / weekly digest
  - "You've been circling topic X for 3 days" alerts
  - Conflict detection (contradictory saved snippets)
  - Session replay narrative
"""
import os,sys,time,json,logging,collections
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
from core.database import fetch_all,fetch_one
logger=logging.getLogger("neuralOS.insights")

class InsightGenerator:
    def __init__(self, graph_builder):
        self._graph = graph_builder

    # ── Digest ─────────────────────────────────────────────────────────────
    def daily_digest(self) -> dict:
        return self._digest(1)

    def weekly_digest(self) -> dict:
        return self._digest(7)

    def _digest(self, days: int) -> dict:
        cutoff  = time.time() - days*86400
        sessions= fetch_all("SELECT * FROM sessions WHERE start_ts>? ORDER BY start_ts",(cutoff,))
        total_time = sum((s["end_ts"] or time.time()) - s["start_ts"] for s in sessions)
        by_project: dict = collections.Counter()
        for s in sessions:
            if s["project_tag"]: by_project[s["project_tag"]] += (s["end_ts"] or time.time())-s["start_ts"]
        avg_focus = (sum(s["focus_score"] or 0 for s in sessions)/len(sessions)) if sessions else 0
        graph_summary = self._graph.generate_summary(days)
        gaps          = self._graph.detect_gaps()
        return {
            "period":         f"Last {days} day(s)",
            "total_work_hrs": round(total_time/3600,1),
            "session_count":  len(sessions),
            "avg_focus_score": round(avg_focus,2),
            "top_projects":   [{"project":k,"hours":round(v/3600,1)} for k,v in by_project.most_common(5)],
            "top_topics":     graph_summary.get("top_topics",[])[:10],
            "gaps":           gaps[:3],
            "summary_sentence": self._build_sentence(days, total_time, by_project, avg_focus),
        }

    def _build_sentence(self, days, total_s, by_project, avg_focus) -> str:
        hrs = round(total_s/3600, 1)
        top = by_project.most_common(1)
        proj_str = f", mostly on '{top[0][0]}'" if top else ""
        focus_str = "highly focused" if avg_focus>0.7 else ("moderately focused" if avg_focus>0.4 else "scattered")
        return f"You worked {hrs} hours in the last {days} day(s){proj_str}, and were {focus_str}."

    # ── Circling-back alert ────────────────────────────────────────────────
    def circling_topics(self, days: int = 3) -> list:
        """Topics visited every day for N days straight — might need a decision."""
        cutoff  = time.time() - days*86400
        rows    = fetch_all("SELECT ts,window_title,app_name FROM activity_events WHERE ts>? ORDER BY ts",(cutoff,))
        from datetime import datetime
        import re
        daily: dict = collections.defaultdict(set)
        for r in rows:
            d = datetime.fromtimestamp(r["ts"]).date()
            tokens = re.findall(r"[a-zA-Z][a-zA-Z0-9_\-]*",(r.get("window_title") or "").lower())
            for t in tokens:
                if len(t)>=4: daily[t].add(d)
        circling = [(t, len(ds)) for t,ds in daily.items() if len(ds)>=days]
        circling.sort(key=lambda x:-x[1])
        return [{"topic":t,"days_seen":d,"alert":f"You've been visiting '{t}' every day for {d} days. Time to decide?"} for t,d in circling[:10]]

    # ── Session replay narrative ───────────────────────────────────────────
    def session_narrative(self, session_id: int) -> dict:
        """Produce a human-readable timeline of a session."""
        session = fetch_one("SELECT * FROM sessions WHERE id=?",(session_id,))
        if not session: return {"error":"session not found"}
        events  = fetch_all(
            "SELECT ts,event_type,app_name,window_title,extra_json FROM activity_events "
            "WHERE ts>=? AND ts<=? ORDER BY ts",
            (session["start_ts"], session.get("end_ts") or time.time())
        )
        cog_states = fetch_all(
            "SELECT ts,state,load_score FROM cognitive_states WHERE session_id=? ORDER BY ts",(session_id,)
        )
        timeline = []
        for e in events:
            extra = {}
            if e["extra_json"]:
                try: extra = json.loads(e["extra_json"])
                except: pass
            timeline.append({
                "ts":    e["ts"],
                "type":  e["event_type"],
                "app":   e["app_name"],
                "title": e["window_title"],
                "extra": extra,
            })
        duration_m = round(((session["end_ts"] or time.time()) - session["start_ts"])/60,1)
        focus_changes = [{"ts":s["ts"],"state":s["state"],"load":s["load_score"]} for s in cog_states]
        return {
            "session_id":    session_id,
            "project":       session["project_tag"],
            "duration_min":  duration_m,
            "event_count":   len(events),
            "focus_score":   session["focus_score"],
            "timeline":      timeline[:200],
            "cognitive_arc": focus_changes,
            "peak_focus_at": self._find_peak(cog_states),
        }

    @staticmethod
    def _find_peak(cog_states) -> float | None:
        if not cog_states: return None
        best = max(cog_states, key=lambda s: s["load_score"] or 0, default=None)
        return best["ts"] if best else None
