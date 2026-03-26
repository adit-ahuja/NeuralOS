"""
core/privacy_vault.py — User data control: view, delete, block, export.
Everything stays 100% local.
"""
import os,sys,json,time,logging
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
from config import VAULT_PATH,BASE_DIR
from core.database import fetch_all,execute,fetch_one
logger=logging.getLogger("neuralOS.vault")

class PrivacyVault:
    def __init__(self): self._idx=self._load()

    def _load(self):
        if os.path.exists(VAULT_PATH):
            try:
                with open(VAULT_PATH) as f: return json.load(f)
            except: pass
        return {"blocked_apps":[],"blocked_keywords":[],"data_retention_days":90}

    def _save(self):
        os.makedirs(BASE_DIR,exist_ok=True)
        with open(VAULT_PATH,"w") as f: json.dump(self._idx,f,indent=2)

    # ── Filters ────────────────────────────────────────────────────────────
    def block_app(self,app):
        a=app.lower()
        if a not in self._idx["blocked_apps"]: self._idx["blocked_apps"].append(a); self._save()

    def unblock_app(self,app):
        a=app.lower()
        if a in self._idx["blocked_apps"]: self._idx["blocked_apps"].remove(a); self._save()

    def block_keyword(self,kw):
        k=kw.lower()
        if k not in self._idx["blocked_keywords"]: self._idx["blocked_keywords"].append(k); self._save()

    def get_blocked(self): return {"apps":list(self._idx["blocked_apps"]),"keywords":list(self._idx["blocked_keywords"])}

    def set_retention_days(self,days): self._idx["data_retention_days"]=days; self._save(); self.purge_old()

    # ── Inspection ─────────────────────────────────────────────────────────
    def list_apps(self):
        rows=fetch_all("SELECT app_name,COUNT(*) cnt,MAX(ts) last FROM activity_events WHERE app_name IS NOT NULL GROUP BY app_name ORDER BY cnt DESC")
        return [{"app":r["app_name"],"count":r["cnt"],"last":r["last"]} for r in rows]

    def list_sessions(self,limit=50):
        rows=fetch_all("SELECT * FROM sessions ORDER BY start_ts DESC LIMIT ?",(limit,))
        return [dict(r) for r in rows]

    def summary(self):
        e=fetch_one("SELECT COUNT(*) n FROM activity_events")
        s=fetch_one("SELECT COUNT(*) n FROM sessions")
        o=fetch_one("SELECT MIN(ts) t FROM activity_events")
        return {"total_events":e["n"] if e else 0,"total_sessions":s["n"] if s else 0,
                "oldest_ts":o["t"] if o else None,
                "storage":BASE_DIR,"note":"All data is local. Nothing is uploaded."}

    # ── Deletion ───────────────────────────────────────────────────────────
    def delete_app(self,app): execute("DELETE FROM activity_events WHERE app_name=?",(app,))
    def delete_session(self,sid):
        execute("DELETE FROM sessions WHERE id=?",(sid,))
        execute("DELETE FROM replay_frames WHERE session_id=?",(sid,))
    def delete_range(self,start,end):
        execute("DELETE FROM activity_events WHERE ts>=? AND ts<=?",(start,end))
    def purge_old(self):
        cutoff=time.time()-self._idx.get("data_retention_days",90)*86400
        execute("DELETE FROM activity_events WHERE ts<?",(cutoff,))
        execute("DELETE FROM sessions WHERE end_ts<?",(cutoff,))
    def nuke(self):
        for t in ["activity_events","sessions","cognitive_states","layout_history","graph_nodes","sdk_context_events","replay_frames"]:
            execute(f"DELETE FROM {t}")
        if os.path.exists(VAULT_PATH): os.remove(VAULT_PATH)
        logger.warning("All NeuralOS data wiped")

    # ── Export ─────────────────────────────────────────────────────────────
    def export(self,path=None):
        path=path or os.path.join(BASE_DIR,f"export_{int(time.time())}.json")
        with open(path,"w") as f:
            json.dump({"exported_at":time.time(),"sessions":self.list_sessions(9999),"filters":self.get_blocked(),"summary":self.summary()},f,indent=2)
        return path
