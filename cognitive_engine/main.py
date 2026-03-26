"""
cognitive_engine/main.py
NeuralOS — Cognitive Engine (Person 1)
Starts all monitors and exposes REST API for Person 2's OS layer on port 8765.
"""

import os, sys, threading, time
sys.path.insert(0, os.path.dirname(__file__))

from cognitive_model.user_model    import UserCognitiveModel
from cognitive_model.pattern_learner import PatternLearner
from mental_state.webcam_analyzer  import WebcamAnalyzer
from mental_state.typing_analyzer  import TypingAnalyzer
from distraction_blocker.blocker   import DistractionBlocker
from predictor.next_action         import NextActionPredictor
from ce_config import API_HOST, API_PORT, MODEL_UPDATE_INTERVAL

# ── Init ───────────────────────────────────────────────────────────────────
user_model  = UserCognitiveModel(user_id="default")
pattern_lrn = PatternLearner()
webcam      = WebcamAnalyzer()
typing      = TypingAnalyzer()
blocker     = DistractionBlocker()
predictor   = NextActionPredictor(cognitive_model=user_model, pattern_learner=pattern_lrn)

try:
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware
    from pydantic import BaseModel
    import uvicorn
    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False
    print("[CognitiveEngine] fastapi/uvicorn not installed — API disabled")

if HAS_FASTAPI:
    app = FastAPI(title="NeuralOS Cognitive Engine", version="0.1.0")
    app.add_middleware(CORSMiddleware, allow_origins=["*"],
                       allow_methods=["*"], allow_headers=["*"])

    class AppEvent(BaseModel):
        app: str; event: str; duration: float = 0.0

    class BlockRequest(BaseModel):
        app_switching_to: str; current_app: str = ""

    class AddRuleRequest(BaseModel):
        app: str; rule: str

    @app.get("/api/state")
    def get_state():
        face  = webcam.get_state()
        typ   = typing.get_state()
        blk   = blocker.get_state()
        load  = round(0.5 * face.focus_score + 0.5 * typ.cognitive_load, 3)
        focus = round((face.focus_score + (1 - typ.cognitive_load)) / 2, 3)
        # Also record focus score into cognitive model
        user_model.record_focus_score(focus)
        return {
            "cognitive_load": load,
            "focus_score":    focus,
            "webcam": {
                "blink_rate":     face.blink_rate,
                "gaze_stability": face.gaze_stability,
                "eye_openness":   face.eye_openness,
                "microsleep":     face.microsleep_detected,
                "confidence":     face.confidence,
            },
            "typing": {
                "wpm":        typ.wpm,
                "error_rate": typ.error_rate,
                "iki_ms":     typ.inter_key_interval_ms,
                "is_idle":    typ.is_idle,
            },
            "blocker": {
                "is_active":     blk.is_active,
                "session_blocks": blk.session_blocks,
            },
            "ts": time.time(),
        }

    @app.get("/api/predict")
    def get_predictions(current_app: str = ""):
        preds = predictor.predict(
            current_app=current_app,
            context={
                "cognitive_load": typing.get_state().cognitive_load,
                "focus_score":    webcam.get_state().focus_score,
            }
        )
        return {"predictions": [
            {"type": p.type, "target": p.target, "confidence": p.confidence,
             "reason": p.reason, "icon": p.icon}
            for p in preds
        ]}

    @app.post("/api/event")
    def post_event(event: AppEvent):
        user_model.record_app_event(event.app, event.event, event.duration)
        pattern_lrn.ingest(event.app, event.event)
        blocker.update_flow_state(webcam.get_state().focus_score, event.app)
        return {"ok": True}

    @app.post("/api/block/evaluate")
    def evaluate_block(req: BlockRequest):
        face  = webcam.get_state()
        typ   = typing.get_state()
        load  = round(0.5 * face.focus_score + 0.5 * typ.cognitive_load, 3)
        return blocker.evaluate(
            app_switching_to=req.app_switching_to,
            cognitive_load=load,
            focus_score=face.focus_score,
            current_app=req.current_app,
        )

    @app.post("/api/block/rule")
    def add_rule(req: AddRuleRequest):
        if req.rule == "block":     blocker.add_user_block(req.app)
        elif req.rule == "whitelist": blocker.add_user_whitelist(req.app)
        return {"ok": True}

    @app.get("/api/model/summary")
    def model_summary(): return user_model.get_model_summary()

    @app.get("/api/model/routines")
    def get_routines(): return {"routines": pattern_lrn.detect_routines()}

    @app.get("/api/model/patterns")
    def get_patterns():
        return {
            "context_switch": pattern_lrn.detect_context_switches(),
            "focus_pairs":    pattern_lrn.get_focus_app_pairs(),
            "energy_curve":   user_model.get_energy_curve(),
            "peak_hours":     user_model.get_peak_hours(),
        }

    @app.get("/api/blocker/log")
    def blocker_log():
        return {"log": blocker.get_block_log(), "stats": blocker.get_stats()}

    @app.get("/health")
    def health(): return {"status": "ok", "service": "cognitive_engine"}


def _retrain_loop():
    while True:
        time.sleep(MODEL_UPDATE_INTERVAL)
        user_model.train_sequence_model()


def start():
    print("╔══════════════════════════════════╗")
    print("║   NeuralOS — Cognitive Engine    ║")
    print("╚══════════════════════════════════╝")
    webcam.start()
    typing.start()
    threading.Thread(target=_retrain_loop, daemon=True).start()
    if HAS_FASTAPI:
        print(f"[CognitiveEngine] API → http://{API_HOST}:{API_PORT}")
        uvicorn.run(app, host=API_HOST, port=API_PORT, log_level="warning")
    else:
        print("[CognitiveEngine] Running without API (install fastapi+uvicorn to enable)")
        while True: time.sleep(1)


if __name__ == "__main__":
    start()
