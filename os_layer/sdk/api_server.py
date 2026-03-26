"""
sdk/api_server.py
NeuralOS Developer SDK — local REST API (FastAPI).
Third-party apps call this to read cognitive state, query the knowledge graph,
publish context, and register as distraction sources.

Endpoints:
  GET  /status                  — health + current state
  GET  /cognitive/state         — latest state from Person 1
  POST /cognitive/correction    — user / app corrects detected state
  GET  /graph/query?q=keyword   — subgraph query
  GET  /graph/full              — full graph (max 200 nodes)
  GET  /graph/summary           — weekly digest
  POST /context/publish         — app publishes its current context
  GET  /context/current         — latest context bundle
  GET  /session/current         — current session info
  GET  /session/replay/:id      — session replay narrative
  GET  /layout/history          — recent layout changes
  GET  /privacy/summary         — data summary
  POST /privacy/block_app       — block an app from tracking
  GET  /predictions             — upcoming layout predictions
"""
import os,sys,time,json,logging
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
from config import SDK_HOST,SDK_PORT,SDK_VERSION

try:
    from fastapi import FastAPI, HTTPException, Query
    from fastapi.middleware.cors import CORSMiddleware
    from pydantic import BaseModel
    import uvicorn
    HAS_FASTAPI=True
except ImportError:
    HAS_FASTAPI=False
    logging.warning("fastapi/uvicorn not installed — SDK server disabled")

logger=logging.getLogger("neuralOS.sdk")

# Globals — injected by main.py
_pipeline        = None
_graph_builder   = None
_insight_gen     = None
_layout_engine   = None
_layout_predictor= None
_vault           = None
_context_protocol= None
_cognitive_bridge= None
_p1_bridge       = None   # Person 1 integration bridge

def inject(pipeline, graph, insights, layout, predictor, vault, context, bridge, p1_bridge=None):
    global _pipeline,_graph_builder,_insight_gen,_layout_engine,_layout_predictor,_vault,_context_protocol,_cognitive_bridge,_p1_bridge
    _pipeline=pipeline; _graph_builder=graph; _insight_gen=insights
    _layout_engine=layout; _layout_predictor=predictor; _vault=vault
    _context_protocol=context; _cognitive_bridge=bridge; _p1_bridge=p1_bridge

if HAS_FASTAPI:
    app = FastAPI(title="NeuralOS SDK", version=SDK_VERSION)
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    # ── Schemas ─────────────────────────────────────────────────────────────
    class CognitiveStateIn(BaseModel):
        state: str; load_score: float=0.5; confidence: float=0.8
        factors: list=[]

    class ContextPublish(BaseModel):
        app_id: str; context_type: str; payload: dict={}

    class BlockAppIn(BaseModel):
        app_name: str

    class LayoutOverride(BaseModel):
        state: str; reason: str=""

    # ── Routes ───────────────────────────────────────────────────────────────
    @app.get("/status")
    def status():
        return {"version":SDK_VERSION,"status":"running","ts":time.time()}

    @app.get("/cognitive/state")
    def cognitive_state():
        if not _cognitive_bridge: raise HTTPException(503,"Bridge not ready")
        return _cognitive_bridge.get_latest_state() or {"state":"unknown"}

    @app.post("/cognitive/state")
    def receive_cognitive_state(body: CognitiveStateIn):
        """Person 1 POSTs state updates here."""
        if not _cognitive_bridge: raise HTTPException(503)
        _cognitive_bridge.receive(body.dict())
        return {"ok":True}

    @app.post("/cognitive/correction")
    def correct_state(body: LayoutOverride):
        if not _layout_engine: raise HTTPException(503)
        feedback = _layout_engine.manual_override(body.state, {"corrected_to":body.state,"reason":body.reason})
        if _cognitive_bridge: _cognitive_bridge.send_correction(feedback)
        return {"ok":True,"applied_state":body.state}

    @app.get("/graph/query")
    def graph_query(q: str=Query(...), depth: int=2):
        if not _graph_builder: raise HTTPException(503)
        return _graph_builder.query(q,depth)

    @app.get("/graph/full")
    def graph_full():
        if not _graph_builder: raise HTTPException(503)
        return _graph_builder.to_dict()

    @app.get("/graph/summary")
    def graph_summary(days: int=7):
        if not _insight_gen: raise HTTPException(503)
        return _insight_gen._digest(days)

    @app.get("/graph/gaps")
    def graph_gaps():
        if not _graph_builder: raise HTTPException(503)
        return {"gaps":_graph_builder.detect_gaps()}

    @app.post("/context/publish")
    def publish_context(body: ContextPublish):
        if not _context_protocol: raise HTTPException(503)
        _context_protocol.publish(body.app_id, body.context_type, body.payload)
        return {"ok":True}

    @app.get("/context/current")
    def get_context():
        if not _context_protocol: raise HTTPException(503)
        return _context_protocol.get_current_bundle()

    @app.get("/session/current")
    def session_current():
        if not _pipeline: raise HTTPException(503)
        return _pipeline.get_current_session() or {"session":None}

    @app.get("/session/replay/{session_id}")
    def session_replay(session_id: int):
        if not _insight_gen: raise HTTPException(503)
        return _insight_gen.session_narrative(session_id)

    @app.get("/layout/history")
    def layout_history(limit: int=20):
        if not _layout_engine: raise HTTPException(503)
        return {"history":_layout_engine.get_history(limit)}

    @app.get("/layout/explain")
    def layout_explain():
        if not _layout_engine: raise HTTPException(503)
        return _layout_engine.last_action_explanation()

    @app.post("/layout/override")
    def layout_override(body: LayoutOverride):
        if not _layout_engine: raise HTTPException(503)
        _layout_engine.manual_override(body.state)
        return {"ok":True}

    @app.get("/predictions")
    def predictions():
        if not _layout_predictor: raise HTTPException(503)
        return _layout_predictor.get_upcoming()

    @app.get("/privacy/summary")
    def privacy_summary():
        if not _vault: raise HTTPException(503)
        return _vault.summary()

    @app.post("/privacy/block_app")
    def block_app(body: BlockAppIn):
        if not _vault: raise HTTPException(503)
        _vault.block_app(body.app_name)
        return {"ok":True}

    @app.get("/insights/circling")
    def circling(days: int=3):
        if not _insight_gen: raise HTTPException(503)
        return {"topics":_insight_gen.circling_topics(days)}

    # ── Person 1 proxy endpoints ──────────────────────────────────────────

    @app.get("/p1/state")
    def p1_raw_state():
        """Raw state from Person 1's cognitive engine."""
        if not _p1_bridge: raise HTTPException(503,"Person 1 bridge not initialised")
        raw = _p1_bridge.get_raw_state()
        return raw or {"error": "Person 1 not connected yet"}

    @app.get("/p1/predictions")
    def p1_predictions(current_app: str = ""):
        """Next-action predictions from Person 1's predictor."""
        if not _p1_bridge: raise HTTPException(503)
        return {"predictions": _p1_bridge.get_predictions(current_app)}

    @app.post("/p1/block/evaluate")
    def p1_block_evaluate(body: BlockAppIn):
        """Ask Person 1 whether an app switch should be blocked."""
        if not _p1_bridge: raise HTTPException(503)
        result = _p1_bridge.evaluate_block(body.app_name)
        return result

    @app.get("/p1/model/summary")
    def p1_model_summary():
        """Person 1's cognitive model summary."""
        if not _p1_bridge: raise HTTPException(503)
        return _p1_bridge.get_model_summary()

    @app.get("/p1/model/patterns")
    def p1_patterns():
        """Person 1's detected behavioral patterns."""
        if not _p1_bridge: raise HTTPException(503)
        return _p1_bridge.get_patterns()

    @app.get("/p1/blocker/log")
    def p1_blocker_log():
        """Person 1's distraction block log."""
        if not _p1_bridge: raise HTTPException(503)
        return _p1_bridge.get_blocker_log()

    @app.get("/p1/status")
    def p1_status():
        """Whether Person 1's engine is reachable."""
        if not _p1_bridge: return {"connected": False, "reason": "bridge not started"}
        return {"connected": _p1_bridge.is_connected, "raw_state_available": _p1_bridge.get_raw_state() is not None}

    def run():
        uvicorn.run(app, host=SDK_HOST, port=SDK_PORT, log_level="warning")
else:
    def run():
        logger.error("fastapi/uvicorn not installed")
