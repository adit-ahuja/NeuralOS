"""
sdk/context_protocol.py
Inter-app context protocol — apps declare what context they produce/consume.

Example:
  VS Code publishes:  {"app_id":"vscode","context_type":"coding","payload":{"file":"auth.py","symbol":"login"}}
  Docs app subscribes to "coding" → auto-pulls relevant docs

This is the "second layer" of the SDK — turns NeuralOS from a read-only
API into a genuine inter-app intelligence bus.
"""
import os,sys,time,json,logging,threading,collections
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
from config import MAX_CONTEXT_HISTORY
from core.database import insert_one,fetch_all
logger=logging.getLogger("neuralOS.context")

class ContextProtocol:
    def __init__(self, pipeline=None):
        self._pipeline   = pipeline
        self._events     = collections.deque(maxlen=MAX_CONTEXT_HISTORY)
        self._subs: dict = collections.defaultdict(list)  # context_type → [callback]
        self._lock       = threading.Lock()
        # Registry: app_id → {produces:[], consumes:[]}
        self._registry: dict = {}

    # ── Registration ───────────────────────────────────────────────────────
    def register_app(self, app_id: str, produces: list, consumes: list):
        """Third-party app declares its context contract."""
        self._registry[app_id] = {"produces":produces,"consumes":consumes}
        logger.info("App registered: %s produces=%s consumes=%s", app_id, produces, consumes)

    # ── Publishing ─────────────────────────────────────────────────────────
    def publish(self, app_id: str, context_type: str, payload: dict):
        """App publishes its current context."""
        event = {
            "ts":           time.time(),
            "app_id":       app_id,
            "context_type": context_type,
            "payload":      payload,
        }
        with self._lock:
            self._events.append(event)
        # Notify subscribers
        for cb in self._subs.get(context_type, []):
            try: cb(event)
            except Exception as e: logger.debug("context sub error: %s",e)
        # Persist to DB
        sess = self._pipeline.get_current_session() if self._pipeline else None
        insert_one("sdk_context_events",{
            "ts":ts if (ts:=event["ts"]) else time.time(),
            "app_id":app_id,
            "context_type":context_type,
            "payload_json":json.dumps(payload),
            "session_id": sess["id"] if sess else None,
        })
        logger.debug("Context: %s → %s", app_id, context_type)

    # ── Subscription ───────────────────────────────────────────────────────
    def subscribe(self, context_type: str, callback):
        """Subscribe to a context type.  callback(event:dict) is called on publish."""
        self._subs[context_type].append(callback)

    # ── Query ──────────────────────────────────────────────────────────────
    def get_current_bundle(self) -> dict:
        """Returns latest event per app — the current inter-app state of the OS."""
        latest: dict = {}
        for ev in reversed(list(self._events)):
            if ev["app_id"] not in latest:
                latest[ev["app_id"]] = ev
        return {
            "context_bundle":  list(latest.values()),
            "registered_apps": self._registry,
            "ts":              time.time(),
        }

    def get_history(self, context_type: str = None, limit: int = 50) -> list:
        sql  = "SELECT * FROM sdk_context_events"
        args = ()
        if context_type:
            sql += " WHERE context_type=?"; args=(context_type,)
        sql += " ORDER BY ts DESC LIMIT ?"
        rows = fetch_all(sql, args+(limit,))
        return [dict(r) for r in rows]

    def registered_apps(self) -> dict:
        return dict(self._registry)
