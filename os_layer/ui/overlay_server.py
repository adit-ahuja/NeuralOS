"""
ui/overlay_server.py
Lightweight HTTP server that serves the cognitive overlay UI (HTML/JS).
Pushes real-time events to the browser via Server-Sent Events (SSE).
"""
import os,sys,json,time,logging,threading,queue
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))

try:
    from fastapi import FastAPI
    from fastapi.responses import HTMLResponse, StreamingResponse
    from fastapi.staticfiles import StaticFiles
    from fastapi.middleware.cors import CORSMiddleware
    import uvicorn
    HAS_FASTAPI=True
except ImportError:
    HAS_FASTAPI=False

logger=logging.getLogger("neuralOS.overlay")

# Injected by main.py
_bridge=None; _layout=None; _predictor=None; _vault=None; _graph=None; _insights=None; _replay=None; _p1_bridge=None

def inject(bridge,layout,predictor,vault,graph,insights,replay,p1_bridge=None):
    global _bridge,_layout,_predictor,_vault,_graph,_insights,_replay,_p1_bridge
    _bridge=bridge;_layout=layout;_predictor=predictor;_vault=vault
    _graph=graph;_insights=insights;_replay=replay;_p1_bridge=p1_bridge

# SSE subscriber queues
_sse_clients: list = []
_sse_lock = threading.Lock()

def push_event(event_type: str, data: dict):
    """Push a real-time event to all connected SSE clients."""
    msg = f"event: {event_type}\ndata: {json.dumps(data)}\n\n"
    with _sse_lock:
        dead = []
        for q in _sse_clients:
            try: q.put_nowait(msg)
            except: dead.append(q)
        for q in dead: _sse_clients.remove(q)

if HAS_FASTAPI:
    app = FastAPI(title="NeuralOS Overlay")
    app.add_middleware(CORSMiddleware,allow_origins=["*"],allow_methods=["*"],allow_headers=["*"])

    STATIC_DIR = os.path.join(os.path.dirname(__file__),"static")

    @app.get("/", response_class=HTMLResponse)
    def index():
        path = os.path.join(STATIC_DIR, "index.html")
        if os.path.exists(path):
            content = open(path, encoding="utf-8").read()
            return HTMLResponse(content=content, media_type="text/html; charset=utf-8")
        return HTMLResponse(
            content="<h2>NeuralOS Overlay - static files not found</h2>",
            media_type="text/html; charset=utf-8"
        )

    @app.get("/api/state")
    def state():
        p1_raw = _p1_bridge.get_raw_state() if _p1_bridge else None
        return {
            "cognitive": _bridge.get_latest_state() if _bridge else None,
            "layout":    _layout.last_action_explanation() if _layout else None,
            "predictions": _predictor.get_upcoming() if _predictor else None,
            "p1_connected": _p1_bridge.is_connected if _p1_bridge else False,
            "p1_focus_score": p1_raw.get("focus_score") if p1_raw else None,
            "p1_blocker": p1_raw.get("blocker") if p1_raw else None,
        }

    @app.get("/api/digest")
    def digest(days: int = 1):
        return _insights._digest(days) if _insights else {}

    @app.get("/api/graph")
    def graph():
        return _graph.to_dict() if _graph else {"nodes":[],"edges":[]}

    @app.get("/api/gaps")
    def gaps():
        return {"gaps": _graph.detect_gaps() if _graph else []}

    @app.get("/api/circling")
    def circling():
        return {"topics": _insights.circling_topics() if _insights else []}

    @app.get("/api/projects")
    def projects():
        from workspace.project_memory import ProjectMemory
        pm = ProjectMemory()
        return {"projects": pm.list_projects()}

    @app.get("/api/replay/{session_id}")
    def replay(session_id: int):
        return _replay.get_replay(session_id) if _replay else {}

    @app.get("/api/privacy")
    def privacy():
        return _vault.summary() if _vault else {}

    @app.get("/api/sessions")
    def sessions():
        return {"sessions": _replay.list_recent_sessions() if _replay else []}

    @app.get("/api/layout/why")
    def layout_why():
        return _layout.last_action_explanation() if _layout else {}

    @app.get("/api/p1/predictions")
    def p1_predictions():
        """Person 1 next-action predictions for the overlay UI."""
        if not _p1_bridge: return {"predictions": [], "connected": False}
        return {"predictions": _p1_bridge.get_predictions(), "connected": _p1_bridge.is_connected}

    @app.get("/api/p1/blocker")
    def p1_blocker():
        """Person 1 distraction blocker status."""
        if not _p1_bridge: return {"log":[], "stats":{}, "connected": False}
        data = _p1_bridge.get_blocker_log()
        data["connected"] = _p1_bridge.is_connected
        return data

    @app.get("/api/p1/patterns")
    def p1_patterns():
        """Person 1 behavioral patterns."""
        if not _p1_bridge: return {"connected": False}
        return _p1_bridge.get_patterns()

    @app.get("/sse")
    def sse():
        """Server-Sent Events stream — browser connects here for live updates."""
        q: queue.Queue = queue.Queue()
        with _sse_lock: _sse_clients.append(q)
        def stream():
            yield "data: {\"type\":\"connected\"}\n\n"
            while True:
                try: msg = q.get(timeout=30); yield msg
                except queue.Empty: yield ": keepalive\n\n"
        return StreamingResponse(stream(), media_type="text/event-stream")

    def run(port=7701):
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
else:
    def run(port=7701): logger.error("fastapi not installed")
