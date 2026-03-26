"""
core/data_pipeline.py
Drains event_queue → SQLite; manages sessions; exposes live subscription API
so Person 1's cognitive model can consume events in real-time.
"""
import os,sys,time,json,logging,threading
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
from config import PIPELINE_FLUSH_INTERVAL, MAX_BUFFER_SIZE, SESSION_GAP_S
from core.database import executemany, insert_one, fetch_all, fetch_one, execute
from core.activity_tracker import event_queue
logger=logging.getLogger("neuralOS.pipeline")

class DataPipeline:
    def __init__(self):
        self._buf=[]; self._lock=threading.Lock()
        self._subs=[]; self._cur_sid=None
        self._sess_last_ts=0.0; self._recent=[]

    def start(self):
        threading.Thread(target=self._loop,daemon=True,name="pipeline").start()
        logger.info("DataPipeline started")

    # ── Subscription API (Person 1 hooks in here) ──────────────────────────
    def subscribe(self, cb):
        """cb(event:dict) called for every raw event — real-time feed."""
        self._subs.append(cb)

    # ── Readers ────────────────────────────────────────────────────────────
    def get_current_session(self):
        if not self._cur_sid: return None
        row=fetch_one("SELECT * FROM sessions WHERE id=?",(self._cur_sid,))
        return dict(row) if row else None

    def get_recent_events(self,n=50):
        with self._lock: return list(self._recent[-n:])

    def get_sessions_in_range(self,start_ts,end_ts):
        rows=fetch_all("SELECT * FROM sessions WHERE start_ts>=? AND (end_ts<=? OR end_ts IS NULL) ORDER BY start_ts",(start_ts,end_ts))
        return [dict(r) for r in rows]

    # ── Core loop ──────────────────────────────────────────────────────────
    def _loop(self):
        last_flush=time.time()
        while True:
            try:
                while True:
                    ev=event_queue.get_nowait()
                    self._handle(ev)
            except: pass
            now=time.time()
            with self._lock:
                flush=(len(self._buf)>=MAX_BUFFER_SIZE or now-last_flush>=PIPELINE_FLUSH_INTERVAL)
                batch=list(self._buf) if flush else []
                if flush: self._buf.clear()
            if flush and batch:
                self._flush(batch); last_flush=now
            time.sleep(0.5)

    def _handle(self, ev):
        for cb in self._subs:
            try: cb(ev)
            except Exception as e: logger.debug("sub err: %s",e)
        with self._lock:
            self._recent.append(ev)
            if len(self._recent)>200: self._recent.pop(0)
        self._update_session(ev)
        with self._lock: self._buf.append(ev)

    def _update_session(self,ev):
        now=ev["ts"]; gap=now-self._sess_last_ts
        if self._cur_sid is None or gap>SESSION_GAP_S:
            if self._cur_sid: self._close_session(self._cur_sid,self._sess_last_ts)
            self._cur_sid=insert_one("sessions",{"start_ts":now,"end_ts":None,
                "primary_app":ev.get("app_name"),"project_tag":self._infer_proj(ev),
                "focus_score":None,"event_count":1})
        else:
            execute("UPDATE sessions SET event_count=event_count+1,end_ts=?,primary_app=? WHERE id=?",
                    (now,ev.get("app_name"),self._cur_sid))
        self._sess_last_ts=now

    def _close_session(self,sid,end_ts):
        execute("UPDATE sessions SET end_ts=?,focus_score=? WHERE id=?",(end_ts,0.5,sid))

    def _flush(self,batch):
        sql="INSERT INTO activity_events(ts,event_type,app_name,window_title,file_path,extra_json) VALUES(?,?,?,?,?,?)"
        rows=[(e["ts"],e["event_type"],e.get("app_name"),e.get("window_title"),e.get("file_path"),e.get("extra_json")) for e in batch]
        try: executemany(sql,rows); logger.debug("flushed %d events",len(rows))
        except Exception as ex: logger.error("flush err: %s",ex)

    @staticmethod
    def _infer_proj(ev):
        import re
        path=ev.get("file_path") or ""; title=ev.get("window_title") or ""
        m=re.search(r"[\/\\]([\w\-]+)[\/\\]?$",path)
        if m: return m.group(1)
        m=re.search(r"^([^\|—\-]+)",title)
        if m: return m.group(1).strip()[:40]
        return None
