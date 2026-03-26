"""
workspace/project_memory.py
Remembers exactly how the workspace looked the last time you worked on a project
and restores it automatically when you return.

Also provides "session context recall" — when you open a file, show what you
were working on / thinking about last time this project was active.
"""
import os,sys,json,time,logging,subprocess,platform
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
from config import LAYOUT_PATH
from core.database import fetch_all, execute, fetch_one, insert_one
logger=logging.getLogger("neuralOS.project_memory")

class ProjectMemory:
    def __init__(self):
        self._cache = self._load()

    def _load(self):
        if os.path.exists(LAYOUT_PATH):
            try:
                with open(LAYOUT_PATH) as f: return json.load(f)
            except: pass
        return {}

    def _save(self):
        with open(LAYOUT_PATH,"w") as f: json.dump(self._cache, f, indent=2)

    # ── Save current workspace state for a project ─────────────────────────
    def save_layout(self, project_tag: str):
        snapshot = self._capture_window_state()
        self._cache[project_tag] = {
            "saved_at":      time.time(),
            "windows":       snapshot,
            "project_tag":   project_tag,
        }
        self._save()
        # Also persist to DB
        execute("INSERT OR REPLACE INTO project_layouts(project_tag,layout_json,last_used) VALUES(?,?,?)",
                (project_tag, json.dumps(snapshot), time.time()))
        logger.info("Saved layout for project: %s", project_tag)

    # ── Restore workspace for a project ────────────────────────────────────
    def restore_layout(self, project_tag: str) -> bool:
        row = fetch_one("SELECT * FROM project_layouts WHERE project_tag=?",(project_tag,))
        if not row:
            logger.info("No saved layout for %s", project_tag); return False
        layout = json.loads(row["layout_json"])
        self._apply_window_state(layout)
        execute("UPDATE project_layouts SET last_used=? WHERE project_tag=?",(time.time(),project_tag))
        logger.info("Restored layout for project: %s", project_tag)
        return True

    # ── Context recall — what was happening last time? ─────────────────────
    def get_project_context(self, project_tag: str) -> dict:
        """
        Returns the last session's context for a project:
        - apps used, files open, cognitive state, graph concepts active.
        """
        row = fetch_one(
            "SELECT * FROM sessions WHERE project_tag=? ORDER BY start_ts DESC LIMIT 1",
            (project_tag,)
        )
        if not row: return {"project": project_tag, "context": None}

        session = dict(row)
        events  = fetch_all(
            "SELECT event_type,app_name,window_title,file_path FROM activity_events "
            "WHERE ts>=? AND ts<=? ORDER BY ts",
            (session["start_ts"], session.get("end_ts") or time.time())
        )
        apps    = list({e["app_name"] for e in events if e["app_name"]})
        files   = list({e["file_path"] for e in events if e["file_path"]})
        cog_row = fetch_one(
            "SELECT state,load_score FROM cognitive_states WHERE session_id=? ORDER BY ts DESC LIMIT 1",
            (session["id"],)
        )
        return {
            "project":         project_tag,
            "last_session_at": session["start_ts"],
            "focus_score":     session.get("focus_score"),
            "apps_used":       apps[:10],
            "files_open":      files[:10],
            "cognitive_state": dict(cog_row) if cog_row else None,
            "hint":            f"Last worked on this {self._ago(session['start_ts'])} ago.",
        }

    def list_projects(self) -> list:
        rows = fetch_all("SELECT project_tag,last_used FROM project_layouts ORDER BY last_used DESC")
        return [{"project": r["project_tag"], "last_used": r["last_used"]} for r in rows]

    # ── Window state capture / apply ───────────────────────────────────────
    def _capture_window_state(self) -> list:
        os_name = platform.system()
        windows = []
        if os_name == "Linux":
            try:
                out = subprocess.check_output(["wmctrl","-lG"]).decode()
                for line in out.strip().splitlines():
                    parts = line.split(None, 7)
                    if len(parts) >= 8:
                        windows.append({"wid":parts[0],"x":parts[2],"y":parts[3],
                                        "w":parts[4],"h":parts[5],"title":parts[7]})
            except Exception as e:
                logger.debug("wmctrl error: %s", e)
        elif os_name == "Darwin":
            script = """
            tell application "System Events"
                set wins to []
                repeat with proc in (every process whose visible is true)
                    repeat with win in windows of proc
                        set wins to wins & {{name of proc, name of win}}
                    end repeat
                end repeat
            end tell"""
            try:
                out = subprocess.check_output(["osascript","-e",script]).decode()
                windows = [{"title": t.strip()} for t in out.split(",")]
            except: pass
        return windows

    def _apply_window_state(self, windows: list):
        os_name = platform.system()
        if os_name == "Linux":
            for w in windows:
                try:
                    subprocess.run(["wmctrl","-ir",w["wid"],"-e",
                                    f"0,{w['x']},{w['y']},{w['w']},{w['h']}"],
                                   capture_output=True)
                except: pass

    @staticmethod
    def _ago(ts: float) -> str:
        delta = time.time() - ts
        if delta < 3600:   return f"{int(delta/60)} minutes"
        if delta < 86400:  return f"{int(delta/3600)} hours"
        return f"{int(delta/86400)} days"
