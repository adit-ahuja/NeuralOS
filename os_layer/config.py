"""
NeuralOS — Person 2 Configuration
All tunable constants in one place.
"""

import os

# ── Paths ──────────────────────────────────────────────────────────────────
BASE_DIR        = os.path.expanduser("~/.neuralOS")
DB_PATH         = os.path.join(BASE_DIR, "neuralOS.db")
GRAPH_PATH      = os.path.join(BASE_DIR, "knowledge_graph.pkl")
LAYOUT_PATH     = os.path.join(BASE_DIR, "layouts.json")
VAULT_PATH      = os.path.join(BASE_DIR, "vault_index.json")
LOG_PATH        = os.path.join(BASE_DIR, "neuralOS.log")

# ── Activity Tracker ───────────────────────────────────────────────────────
POLL_INTERVAL_S         = 2        # seconds between active-window polls
IDLE_THRESHOLD_S        = 30       # seconds of inactivity = idle
SESSION_GAP_S           = 300      # 5 min gap → new session
CLIPBOARD_CAPTURE       = True     # capture clipboard text snippets
MAX_CLIPBOARD_LEN       = 500      # chars to store from clipboard

# ── Data Pipeline ──────────────────────────────────────────────────────────
PIPELINE_FLUSH_INTERVAL = 10       # seconds between batch flushes to DB
MAX_BUFFER_SIZE         = 500      # events before forced flush

# ── Knowledge Graph ────────────────────────────────────────────────────────
GRAPH_REBUILD_INTERVAL  = 300      # rebuild graph every 5 min
MIN_EDGE_WEIGHT         = 2        # prune edges below this co-occurrence
MAX_GRAPH_NODES         = 5000
NLP_MIN_WORD_LEN        = 4        # ignore tokens shorter than this
STOPWORDS = {
    "with","this","that","from","have","been","will","your","they",
    "were","their","what","when","which","also","more","into","then",
    "than","some","would","there","these","those","about","after",
    "before","could","should","other","over","such","just","like",
}

# ── Workspace Layout Engine ────────────────────────────────────────────────
LAYOUT_TRANSITION_MS    = 400      # animation duration hint (ms)
PREDICTION_LOOKAHEAD_M  = 5        # minutes ahead to predict layout
MIN_HISTORY_FOR_PREDICT = 3        # sessions needed before predicting

# ── SDK / API ──────────────────────────────────────────────────────────────
SDK_HOST                = "127.0.0.1"
SDK_PORT                = 7700
SDK_VERSION             = "0.1.0"
MAX_CONTEXT_HISTORY     = 50       # context events kept in memory

# ── Cognitive State Contract (from Person 1) ───────────────────────────────
# Expected schema of signals Person 1 publishes
COGNITIVE_STATE_FIELDS = {
    "state":        str,    # "focused"|"fatigued"|"distracted"|"flow"|"idle"
    "load_score":   float,  # 0.0–1.0 continuous cognitive load
    "confidence":   float,  # 0.0–1.0 model confidence
    "factors":      list,   # ["typing_speed_drop","app_switches","..."]
    "timestamp":    float,  # unix timestamp
}

# ── Privacy ────────────────────────────────────────────────────────────────
NEVER_TRACK_APPS = {
    "1password", "bitwarden", "keychain", "secret", "bank",
    "incognito", "private", "tor browser",
}
NEVER_TRACK_TITLES_CONTAINING = [
    "password", "private browsing", "incognito",
    "bank", "credit card", "ssn",
]

# ── Person 1 Cognitive Engine connection ──────────────────────────────────
PERSON1_HOST            = "127.0.0.1"
PERSON1_PORT            = 8765
PERSON1_POLL_INTERVAL_S = 2       # how often to poll Person 1's /api/state
PERSON1_TIMEOUT_S       = 3       # request timeout

# ── State translation thresholds ──────────────────────────────────────────
# Maps Person 1's raw (cognitive_load, focus_score) → Person 2's named state
STATE_FLOW_LOAD_MAX     = 0.35    # load < this AND focus > FOCUS_FLOW_MIN → "flow"
STATE_FLOW_FOCUS_MIN    = 0.72
STATE_FOCUSED_LOAD_MAX  = 0.55    # load < this AND focus > FOCUS_FOCUSED_MIN → "focused"
STATE_FOCUSED_FOCUS_MIN = 0.55
STATE_FATIGUED_LOAD_MIN = 0.50    # load > this AND focus < FOCUS_FATIGUED_MAX → "fatigued"
STATE_FATIGUED_FOCUS_MAX= 0.45
STATE_DISTRACTED_LOAD_MIN=0.65    # load > this AND focus < FOCUS_DISTRACTED_MAX → "distracted"
STATE_DISTRACTED_FOCUS_MAX=0.38
