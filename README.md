# NeuralOS 🧠

> **The first operating system with a cognitive layer** — an OS that learns how you work, detects your mental state in real time, and rearranges itself around you.

---

## What it does

NeuralOS runs two services side by side:

| Service | Port | What it does |
|---------|------|-------------|
| **Cognitive Engine** | 8765 | Watches your face (webcam) and typing patterns to build a real-time model of your mental state — focused, fatigued, distracted, or in flow |
| **OS Layer** | 7700 / 7701 | Receives that model and acts on it — rearranges your workspace, builds a second-brain knowledge graph from everything you do, blocks distractions based on actual cognitive load (not timers), and surfaces predictions for what you'll need next |

Open `http://localhost:7701` to see the live overlay dashboard.

---

## Architecture

```
NeuralOS/
│
├── cognitive_engine/          ← Person 1: AI Core (port 8765)
│   ├── main.py
│   ├── config.py
│   ├── ce_config.py           # safe config loader (avoids import collision)
│   ├── cognitive_model/
│   │   ├── user_model.py      # learns your app patterns over time (GBM model)
│   │   └── pattern_learner.py # detects routines, context switches, focus pairs
│   ├── mental_state/
│   │   ├── webcam_analyzer.py # face mesh → blink rate, gaze stability, microsleeps
│   │   └── typing_analyzer.py # keystroke dynamics → cognitive load score
│   ├── distraction_blocker/
│   │   └── blocker.py         # AI-driven blocking (not timers)
│   └── predictor/
│       └── next_action.py     # predicts next app/file/tool
│
├── os_layer/                  ← Person 2: OS Layer (ports 7700, 7701)
│   ├── main.py
│   ├── config.py
│   ├── core/
│   │   ├── database.py        # SQLite schema (8 tables)
│   │   ├── activity_tracker.py# window focus, typing bursts, clipboard, idle
│   │   ├── data_pipeline.py   # event queue → DB + session management
│   │   └── privacy_vault.py   # view / delete / export your own data
│   ├── workspace/
│   │   ├── layout_engine.py   # applies OS layout based on cognitive state
│   │   ├── layout_predictor.py# predicts layout changes 5 min ahead
│   │   └── project_memory.py  # saves/restores workspace per project
│   ├── knowledge/
│   │   ├── graph_builder.py   # builds second-brain knowledge graph
│   │   └── insight_generator.py # digests, gap detection, session replay
│   ├── sdk/
│   │   ├── api_server.py      # REST API (FastAPI) for third-party apps
│   │   ├── cognitive_bridge.py# contract interface with Cognitive Engine
│   │   ├── person1_bridge.py  # polls CE, translates schema, forwards events
│   │   └── context_protocol.py# inter-app context bus
│   └── ui/
│       ├── overlay_server.py  # serves overlay + SSE live push
│       ├── session_replay.py  # cognitive session replay
│       └── static/index.html  # full single-page overlay UI
│
├── tests/
│   └── test_integration.py    # 68 integration tests
│
├── start.py                   ← unified launcher
└── requirements.txt
```

---

## Quick Start

```bash
# 1. Clone
git clone https://github.com/your-username/NeuralOS.git
cd NeuralOS

# 2. Virtual environment
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate

# 3. Install
pip install -r requirements.txt

# 4. Run tests
python -m pytest tests/ -v

# 5. Launch
python start.py
```

Open **http://localhost:7701** in your browser.

See [DEPLOY.md](DEPLOY.md) for the full deployment guide including platform-specific setup, running as a background service, and troubleshooting.

---

## Integration: how the two services talk

```
Cognitive Engine                    OS Layer
─────────────────                   ─────────────────────────────────
webcam + typing                     activity_tracker
    │                                   │
    ▼                                   ▼
FaceState + TypingState            event_queue → data_pipeline
    │                                   │
    ▼                                   ▼
GET /api/state ◄──── person1_bridge polls every 2s ────► POST /api/event
                             │
                             ▼
                    schema translation
                    (load+focus → named state)
                             │
                             ▼
                    cognitive_bridge.receive()
                             │
                             ▼
                    layout_engine → workspace changes
                    knowledge_graph → second brain
                    overlay_server → live UI updates (SSE)
```

---

## SDK — build on NeuralOS

Third-party apps can connect via the REST API at `http://localhost:7700`:

```python
import requests

# Read current cognitive state
state = requests.get("http://localhost:7700/cognitive/state").json()
print(state["state"])  # "focused" | "flow" | "fatigued" | "distracted" | "idle"

# Publish your app's context (for inter-app intelligence)
requests.post("http://localhost:7700/context/publish", json={
    "app_id":       "my_app",
    "context_type": "editing",
    "payload":      {"document": "Q3 Report", "section": "Revenue"}
})

# Get next-action predictions
preds = requests.get("http://localhost:7700/p1/predictions").json()
```

Full API docs auto-generated at **http://localhost:7700/docs**.

---

## Privacy

All data is stored locally in `~/.neuralOS/`. Nothing is ever uploaded.

- Webcam frames are **never stored** — only derived metrics (blink rate, gaze stability)
- Typing content is **never stored** — only timing metadata (WPM, inter-key intervals)
- You can view, delete, or export everything from the Privacy Vault tab in the UI
- Sensitive apps (1Password, incognito windows, banking sites) are never tracked

---

## Tech stack

- **Python 3.10+**
- **FastAPI + uvicorn** — REST API and SSE for both services
- **SQLite** — local activity database (8 tables, WAL mode)
- **NetworkX** — knowledge graph
- **scikit-learn** — GradientBoosting sequence model for app prediction
- **MediaPipe** — face mesh for webcam analysis (falls back to simulation if unavailable)
- **pynput** — keyboard timing monitor (never records key content)
- Vanilla **HTML/CSS/JS** — overlay UI (no framework, no build step)

---

## Contributing

```bash
# Run tests before any PR
python -m pytest tests/ -v

# Expected: 68 passed
```

Areas to contribute: more layout presets, richer NLP for knowledge graph, calendar integration, Windows/macOS native window APIs.

---

## License

MIT
