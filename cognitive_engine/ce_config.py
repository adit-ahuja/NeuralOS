"""
ce_config.py — Safe config loader for cognitive_engine modules.
Always loads from cognitive_engine/config.py regardless of sys.path.
"""
import importlib.util, os
_spec = importlib.util.spec_from_file_location(
    "cognitive_engine_config",
    os.path.join(os.path.dirname(__file__), "config.py")
)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

# Re-export all CE config vars
API_HOST = _mod.API_HOST
API_PORT = _mod.API_PORT
WEBCAM_INDEX = _mod.WEBCAM_INDEX
WEBCAM_FPS   = _mod.WEBCAM_FPS
TYPING_WINDOW_SECONDS = _mod.TYPING_WINDOW_SECONDS
TYPING_SAMPLE_RATE    = _mod.TYPING_SAMPLE_RATE
MODEL_UPDATE_INTERVAL = _mod.MODEL_UPDATE_INTERVAL
HISTORY_DAYS          = _mod.HISTORY_DAYS
COGNITIVE_LOAD_THRESHOLD = _mod.COGNITIVE_LOAD_THRESHOLD
DISTRACTION_COOLDOWN     = _mod.DISTRACTION_COOLDOWN
PREDICTION_TOPK          = _mod.PREDICTION_TOPK
PREDICTION_CONFIDENCE_MIN= _mod.PREDICTION_CONFIDENCE_MIN
DATA_DIR  = _mod.DATA_DIR
MODEL_DIR = _mod.MODEL_DIR
LOG_DIR   = _mod.LOG_DIR
LOCAL_ONLY          = _mod.LOCAL_ONLY
STORE_WEBCAM_FRAMES = _mod.STORE_WEBCAM_FRAMES
ANONYMIZE_LOGS      = _mod.ANONYMIZE_LOGS
