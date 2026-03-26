"""
NeuralOS — Cognitive Engine Configuration (Person 1)
"""

# API Server
API_HOST = "localhost"
API_PORT = 8765

# Webcam
WEBCAM_INDEX = 0
WEBCAM_FPS   = 5

# Typing analyzer
TYPING_WINDOW_SECONDS = 30
TYPING_SAMPLE_RATE    = 100   # ms

# Cognitive model
MODEL_UPDATE_INTERVAL = 60
HISTORY_DAYS          = 30

# Distraction blocker
COGNITIVE_LOAD_THRESHOLD = 0.75
DISTRACTION_COOLDOWN     = 300

# Predictor
PREDICTION_TOPK          = 3
PREDICTION_CONFIDENCE_MIN = 0.4

# Data paths  (relative to cognitive_engine/ when run standalone,
#              or override via env var NEURAL_CE_DATA)
import os
_base = os.environ.get("NEURAL_CE_DATA",
        os.path.join(os.path.expanduser("~"), ".neuralOS", "cognitive_engine"))
DATA_DIR  = os.path.join(_base, "data")
MODEL_DIR = os.path.join(_base, "models")
LOG_DIR   = os.path.join(_base, "logs")

# Privacy
LOCAL_ONLY          = True
STORE_WEBCAM_FRAMES = False
ANONYMIZE_LOGS      = True
