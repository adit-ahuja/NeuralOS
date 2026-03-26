"""
ui/session_replay.py
Generates session replay data structures consumed by the overlay UI.
A compressed timeline showing focus peaks, distractions, OS actions.
"""
import os,sys,time,json,logging
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
from core.database import fetch_all,fetch_one
logger=logging.getLogger("neuralOS.replay")

class SessionReplay:
    def __init__(self, insight_gen):
        self._gen = insight_gen

    def get_replay(self, session_id: int) -> dict:
        narrative  = self._gen.session_narrative(session_id)
        layout_evs = fetch_all("SELECT ts,layout_name,trigger FROM layout_history WHERE session_id=? ORDER BY ts",(session_id,))
        frames     = self._build_frames(narrative, layout_evs)
        return {
            "session_id":  session_id,
            "duration_min": narrative.get("duration_min"),
            "focus_score":  narrative.get("focus_score"),
            "frames":       frames,
            "cognitive_arc":narrative.get("cognitive_arc",[]),
            "peak_focus_at":narrative.get("peak_focus_at"),
        }

    def _build_frames(self, narrative, layout_evs) -> list:
        frames = []
        timeline = narrative.get("timeline",[])
        if not timeline: return []
        start = timeline[0]["ts"]
        for ev in timeline:
            frames.append({"offset_s": round(ev["ts"]-start,1),"type":ev["type"],
                           "app":ev.get("app"),"title":ev.get("title"),"data":ev.get("extra",{})})
        for lev in layout_evs:
            frames.append({"offset_s":round(lev["ts"]-start,1),"type":"layout_change",
                           "layout":lev["layout_name"],"trigger":lev["trigger"]})
        frames.sort(key=lambda x:x["offset_s"])
        return frames

    def list_recent_sessions(self, limit=10) -> list:
        rows = fetch_all("SELECT id,start_ts,end_ts,project_tag,focus_score FROM sessions ORDER BY start_ts DESC LIMIT ?",(limit,))
        return [dict(r) for r in rows]
