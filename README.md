# NeuralOS 🧠

> **The first operating system with a cognitive layer** — an OS that learns how you work, detects your mental state in real time, and rearranges itself around you.

NeuralOS runs two Python services side by side. The **Cognitive Engine** watches your face via webcam and your keystroke dynamics to produce a continuous reading of your cognitive load and focus score. The **OS Layer** receives that signal every 2 seconds, translates raw scores into a named mental state, and acts — rearranging your workspace, blocking distractions based on actual focus depth rather than timers, building a second-brain knowledge graph from everything you do, and predicting what you'll need next. All data lives in `~/.neuralOS/`. Nothing is ever uploaded.

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-009688?logo=fastapi&logoColor=white)

---

## What It Does

| System | Feature | Detail |
|---|---|---|
| Cognitive Engine | **Webcam analysis** | Face mesh at 5 FPS — blink rate, gaze stability, head stillness, eye openness, microsleep detection → `focus_score` 0–1 |
| Cognitive Engine | **Typing analysis** | Keystroke timing via pynput — WPM, error rate, IKI variance, pause count → `cognitive_load` 0–1. Key content is **never recorded** |
| Cognitive Engine | **User model** | GradientBoosting sequence model trained on your real app transitions — learns personal patterns, predicts next app |
| Cognitive Engine | **Pattern learner** | Detects day/hour routines, context-switch fragmentation, focus app pairs |
| Cognitive Engine | **Distraction blocker** | Three modes (gentle/moderate/strict); blocks based on real-time focus depth, not timers; user block/whitelist; flow-state protection |
| Cognitive Engine | **Next-action predictor** | Blends the learned sequence model, 10 hard-coded context rules, and routine detection — top-K predictions with explanations |
| OS Layer | **Workspace layout engine** | 5 preset layouts applied per mental state; platform-native window management on Linux (wmctrl), macOS (osascript), and Windows (ctypes) |
| OS Layer | **Project memory** | Saves and restores your exact window arrangement per project; shows what you were working on last time a project was active |
| OS Layer | **Knowledge graph** | Directed NetworkX graph rebuilt every 5 minutes from window titles, file paths, and clipboard — nodes are concepts/apps/files, edges are co-occurrence and temporal transitions |
| OS Layer | **Insight generator** | Daily/weekly digest, circling-topic alerts, knowledge gap detection, session replay narrative |
| OS Layer | **Privacy vault** | View, block, delete, export all stored data; configurable retention; one-command nuke |
| OS Layer | **SDK REST API** | 27 endpoints — read cognitive state, publish inter-app context, query the knowledge graph, override layout, trigger block evaluations |
| OS Layer | **Overlay UI** | Single-file live dashboard served at port 7701 with SSE real-time push; no framework, no build step |

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│                         User's Machine                               │
│                                                                      │
│  ┌───────────────────────────┐    ┌──────────────────────────────┐  │
│  │  Cognitive Engine :8765   │    │  OS Layer :7700 / :7701      │  │
│  │                           │    │                              │  │
│  │  WebcamAnalyzer (5 FPS)   │    │  ActivityTracker (2s poll)   │  │
│  │  TypingAnalyzer (pynput)  │    │  DataPipeline → SQLite       │  │
│  │         │                 │    │         │                    │  │
│  │         ▼                 │    │         ▼                    │  │
│  │  CognitiveUserModel (GBM) │    │  Person1Bridge               │  │
│  │  PatternLearner           │    │  polls GET /api/state (2s)   │  │
│  │  DistractionBlocker       │◄───┤  posts POST /api/event       │  │
│  │  NextActionPredictor      │    │         │                    │  │
│  │         │                 │    │         ▼                    │  │
│  │  GET /api/state ──────────┼────►  CognitiveBridge.receive()  │  │
│  │  POST /api/event          │    │  LayoutEngine → workspace    │  │
│  │  POST /api/block/evaluate │    │  KnowledgeGraphBuilder       │  │
│  └───────────────────────────┘    │  InsightGenerator            │  │
│                                   │  OverlayServer → SSE → UI    │  │
│  ~/.neuralOS/  (all data local)   │  SDK REST API :7700/docs     │  │
└───────────────────────────────────┴──────────────────────────────────┘
```

### Signal pipeline

```
webcam (5 FPS)         → FaceState → focus_score (0–1)
keystroke timestamps   → TypingState → cognitive_load (0–1)
                                 │
                    GET /api/state (polled every 2s)
                                 │
              person1_bridge translates raw scores → named state
              ┌──────────────────────────────────────────────────┐
              │  cognitive_load < 0.35  AND  focus_score ≥ 0.72  → flow       │
              │  cognitive_load < 0.55  AND  focus_score ≥ 0.55  → focused    │
              │  cognitive_load > 0.65  AND  focus_score < 0.38  → distracted │
              │  cognitive_load > 0.50  AND  focus_score < 0.45  → fatigued   │
              │  is_idle = True (30s+ inactivity)                → idle       │
              └──────────────────────────────────────────────────┘
                                 │
                    cognitive_bridge.receive()   (confidence < 0.4 → ignored)
                                 │
              ┌──────────────────┬─────────────────┬────────────────┐
              ▼                  ▼                  ▼                ▼
        layout_engine    knowledge_graph      overlay_server    distraction_blocker
        (workspace)      (second brain)       (SSE to UI)       (block decisions)
```

---

## Layout Presets

The layout engine applies OS-native changes when state transitions occur (transitions are debounced at 400 ms and ignored if model confidence < 0.4):

| State | Window mode | Dock | Notifications | Distraction block |
|---|---|---|---|---|
| `flow` | Fullscreen primary window | Hidden | Silent | ✅ Yes |
| `focused` | Fullscreen primary window | Hidden | Silent | ✅ Yes |
| `fatigued` | Split two windows side-by-side + break reminder | Visible | Normal | ❌ No |
| `distracted` | Snap all windows to 2×2 grid + nudge | Visible | Silent | ✅ Yes |
| `idle` | No change — save state | Visible | Normal | ❌ No |

**Platform window management:** Linux uses `wmctrl` (optional, degrades gracefully if missing); macOS uses `osascript`/AppleScript (built-in); Windows uses `ctypes`/Win32 (built-in). If window management tools are unavailable, notification and dock changes still apply.

---

## Project Structure

```
NeuralOS/
├── start.py                        # Unified launcher (both services, threaded)
├── requirements.txt                # All dependencies in one file
├── cognitive_engine/               # Cognitive Engine — port 8765
│   ├── main.py                     # FastAPI server + component orchestration
│   ├── config.py                   # All CE settings (ports, thresholds, paths)
│   ├── ce_config.py                # Safe config re-exporter (avoids import collision)
│   ├── cognitive_model/
│   │   ├── user_model.py           # GBM sequence model — learns your app transitions
│   │   └── pattern_learner.py      # Routine detection, context-switch analysis, focus pairs
│   ├── mental_state/
│   │   ├── webcam_analyzer.py      # MediaPipe face mesh → FaceState (frames never stored)
│   │   └── typing_analyzer.py      # pynput keystroke timing → TypingState (content never stored)
│   ├── distraction_blocker/
│   │   └── blocker.py              # AI blocking engine, 3 modes, user rules, flow protection
│   └── predictor/
│       └── next_action.py          # Blends GBM model + context rules + routines → predictions
├── os_layer/                       # OS Layer — ports 7700, 7701
│   ├── main.py                     # Service entry point + component orchestration
│   ├── config.py                   # All OS Layer settings (thresholds, paths, privacy rules)
│   ├── core/
│   │   ├── database.py             # SQLite helpers (WAL mode, 8 tables, auto-create)
│   │   ├── activity_tracker.py     # Window focus, typing bursts, clipboard, idle detection
│   │   ├── data_pipeline.py        # Event queue → batch flush to SQLite every 10s
│   │   └── privacy_vault.py        # View / block / delete / export / nuke all data
│   ├── workspace/
│   │   ├── layout_engine.py        # Applies OS layout per cognitive state (cross-platform)
│   │   ├── layout_predictor.py     # Predicts layout changes 5 minutes ahead
│   │   └── project_memory.py       # Saves/restores workspace snapshots per project
│   ├── knowledge/
│   │   ├── graph_builder.py        # NetworkX directed graph (rebuilt every 5 min from SQLite)
│   │   └── insight_generator.py    # Digests, circling-topic alerts, gap detection, session narrative
│   ├── sdk/
│   │   ├── api_server.py           # FastAPI — all 27 SDK endpoints
│   │   ├── cognitive_bridge.py     # Receives + stores cognitive state; fires layout engine
│   │   ├── person1_bridge.py       # Polls CE /api/state every 2s; translates schema; forwards events
│   │   └── context_protocol.py     # Inter-app context bus (publish/subscribe)
│   └── ui/
│       ├── overlay_server.py       # Serves static UI + SSE live push on port 7701
│       ├── session_replay.py       # Assembles session replay timeline
│       └── static/index.html       # Full overlay dashboard (vanilla HTML/CSS/JS, no build)
├── tests/
│   └── test_integration.py         # 68 integration tests (no live hardware required)
├── scripts/
│   ├── setup.sh                    # One-command install
│   └── run_tests.sh                # Run the test suite
└── docs/
    ├── architecture.md             # Architecture deep-dive
    └── sdk.md                      # SDK developer guide with code examples
```

---

## Quick Start

```bash
git clone https://github.com/your-username/NeuralOS.git
cd NeuralOS

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install -r requirements.txt

python -m pytest tests/ -v         # 68 tests, no webcam or keyboard required
python start.py
```

Open **http://localhost:7701** — the green dot in the overlay confirms both services are connected.

**Start flags:**

| Flag | Effect |
|---|---|
| `--no-webcam` | Skip webcam; typing analysis only |
| `--no-tracker` | Skip OS-level window/clipboard tracking |
| `--os-only` | OS Layer only (no Cognitive Engine) |
| `--ce-only` | Cognitive Engine only |
| `--dev` | Verbose debug logging |

**Run as separate processes during development:**

```bash
# Terminal 1
cd cognitive_engine && python main.py

# Terminal 2
cd os_layer && python main.py
```

---

## Installation Notes

### Minimal install (no webcam, no ML — fastest way to explore)

```bash
pip install fastapi uvicorn pydantic networkx numpy
```

Every feature works except webcam-based focus scoring (typing analysis still runs) and the GBM sequence model (context-rule predictions still work).

### Platform-specific extras

**Linux — full window management:**
```bash
sudo apt install wmctrl xdotool xclip
pip install ewmh python-xlib
```

**Linux — typing monitor (if permission error):**
```bash
sudo usermod -aG input $USER   # log out and back in after
```

**macOS:** Grant Accessibility permissions when prompted: System Settings → Privacy & Security → Accessibility → Terminal / Python.

**Windows:** No extra packages needed. Window tracking uses Win32 APIs via `ctypes`. Run as administrator if pynput can't access keyboard events.

**mediapipe:** If `pip install mediapipe` fails (common on Apple Silicon or newer Python versions), NeuralOS auto-detects the failure and runs webcam analysis in simulation mode. Everything else continues normally.

---

## Configuration

All settings are in two plain Python files — edit before running.

### `cognitive_engine/config.py`

| Setting | Default | Description |
|---|---|---|
| `API_PORT` | `8765` | CE HTTP server port |
| `WEBCAM_INDEX` | `0` | Camera index (0 = default, 1 = second) |
| `WEBCAM_FPS` | `5` | Frames per second (lower = less CPU) |
| `TYPING_WINDOW_SECONDS` | `30` | Rolling window for keystroke metrics |
| `COGNITIVE_LOAD_THRESHOLD` | `0.75` | Load above this triggers strict blocking |
| `PREDICTION_TOPK` | `3` | Max next-action suggestions to return |
| `PREDICTION_CONFIDENCE_MIN` | `0.4` | Predictions below this are filtered out |
| `MODEL_UPDATE_INTERVAL` | `60` | Seconds between GBM model retrains |
| `HISTORY_DAYS` | `30` | Days of history used for model training |
| `DISTRACTION_COOLDOWN` | `300` | Seconds before re-blocking the same app |

Override the data directory with env var `NEURAL_CE_DATA` — defaults to `~/.neuralOS/cognitive_engine/`.

### `os_layer/config.py`

| Setting | Default | Description |
|---|---|---|
| `SDK_PORT` | `7700` | REST API port |
| `PERSON1_PORT` | `8765` | Must match CE `API_PORT` |
| `POLL_INTERVAL_S` | `2` | How often OS Layer polls the CE |
| `IDLE_THRESHOLD_S` | `30` | Inactivity seconds before marking idle |
| `SESSION_GAP_S` | `300` | Gap that triggers a new work session |
| `CLIPBOARD_CAPTURE` | `True` | Capture clipboard text snippets |
| `MAX_CLIPBOARD_LEN` | `500` | Chars to store from clipboard |
| `GRAPH_REBUILD_INTERVAL` | `300` | Seconds between graph rebuilds |
| `MIN_EDGE_WEIGHT` | `2` | Prune graph edges below this co-occurrence |
| `MAX_GRAPH_NODES` | `5000` | Maximum nodes before pruning lowest-frequency |
| `LAYOUT_TRANSITION_MS` | `400` | Animation hint for layout changes |
| `PREDICTION_LOOKAHEAD_M` | `5` | Minutes ahead for layout predictions |
| `STATE_FLOW_LOAD_MAX` | `0.35` | Threshold for `flow` state |
| `STATE_FLOW_FOCUS_MIN` | `0.72` | Threshold for `flow` state |
| *(other STATE_* thresholds)* | | See config.py for full table |

---

## Data Storage

Everything is stored locally in `~/.neuralOS/`. Nothing leaves the machine.

```
~/.neuralOS/
├── neuralOS.db              # SQLite — 8 tables, WAL mode
├── knowledge_graph.pkl      # NetworkX graph serialised with pickle
├── layouts.json             # Per-project workspace snapshots
├── vault_index.json         # Privacy settings (blocked apps, retention days)
├── neuralOS.log
└── cognitive_engine/
    ├── data/                # JSONL activity logs per day
    └── models/              # Trained GBM sequence model (pickle)
```

### Database schema (8 tables)

| Table | Contents |
|---|---|
| `activity_events` | Every tracked event: `window_focus`, `typing_burst`, `clipboard`, `idle` |
| `sessions` | Aggregated work sessions with `start_ts`, `end_ts`, `focus_score`, `project_tag` |
| `cognitive_states` | Snapshots of `(state, load_score, focus_score, factors)` over time |
| `layout_history` | Every layout change with `from_state`, `to_state`, `trigger`, `reason` |
| `project_layouts` | Saved window arrangement JSON per `project_tag` |
| `graph_nodes` | Knowledge graph node metadata synced from NetworkX |
| `sdk_context_events` | Inter-app context events published by third-party apps |
| `replay_frames` | Session replay timeline frames for the `/session/replay/:id` endpoint |

---

## Privacy

- **Webcam frames are never stored** — only derived metrics (blink rate, gaze stability, eye openness). OpenCV reads frames into memory; they are processed and discarded.
- **Key content is never stored** — `pynput` fires on every keypress; only the timestamp and whether the key was Backspace are recorded. WPM, error rate, and IKI variance are computed from timestamps alone.
- **Sensitive apps are never tracked** — `1password`, `bitwarden`, `keychain`, `bank`, `incognito`, `tor browser`, and window titles containing `password`, `private browsing`, `credit card`, or `ssn` are silently skipped.
- **Privacy Vault** — from the overlay's Privacy tab you can: see all tracked apps and session counts, block any app from future tracking, set a retention window (default 90 days, older rows are purged), delete all data for a specific app, export everything as JSON, or wipe the entire database:
  ```bash
  python -c "from os_layer.core.privacy_vault import PrivacyVault; PrivacyVault().nuke()"
  ```

---

## SDK — Build on NeuralOS

Third-party apps connect to the REST API at `http://localhost:7700`. Full interactive docs at **http://localhost:7700/docs**.

### Read cognitive state

```python
import requests

state = requests.get("http://localhost:7700/cognitive/state").json()
# {
#   "state": "focused",       # flow | focused | fatigued | distracted | idle
#   "load_score": 0.42,       # 0.0–1.0 continuous cognitive load
#   "confidence": 0.91,       # model confidence — low confidence = less reliable
#   "factors": ["gaze_stable", "deep_focus"]
# }
```

### Publish your app's context

```python
requests.post("http://localhost:7700/context/publish", json={
    "app_id":       "my_editor",
    "context_type": "coding",
    "payload": { "file": "auth.py", "symbol": "login_user", "language": "python" }
})
```

Other apps (and NeuralOS itself) can read this via `GET /context/current`.

### Ask whether to block an app switch

```python
result = requests.post("http://localhost:7700/p1/block/evaluate",
    json={"app_name": "twitter"}).json()

if result["block"]:
    print(f"Blocked: {result['reason']}")
    print(f"Override available in {result['override_wait_sec']}s")
    print(result["suggestion"])  # "Your brain is in flow. Don't break it!"
```

### Query the knowledge graph

```python
graph = requests.get("http://localhost:7700/graph/query",
    params={"q": "authentication", "depth": 2}).json()

for node in graph["nodes"]:
    print(node["id"], "—", node["freq"], "occurrences")
```

### Full API surface (OS Layer — port 7700)

| Method | Path | Description |
|---|---|---|
| `GET` | `/cognitive/state` | Current named state + load/focus scores + factors |
| `POST` | `/cognitive/state` | Internal — CE pushes state here |
| `POST` | `/cognitive/correction` | User corrects the detected state (feeds back to model) |
| `GET` | `/p1/state` | Raw numeric state from CE |
| `GET` | `/p1/predictions` | Next-action predictions (pass `?current_app=slack`) |
| `POST` | `/p1/block/evaluate` | Should this app switch be blocked? |
| `GET` | `/p1/model/summary` | GBM model summary — top predicted apps |
| `GET` | `/p1/model/patterns` | Detected routines, focus pairs, fragmentation score |
| `GET` | `/p1/blocker/log` | Last N distraction block events |
| `GET` | `/p1/status` | Is Cognitive Engine reachable? |
| `POST` | `/context/publish` | Publish your app's context |
| `GET` | `/context/current` | Latest inter-app context bundle |
| `GET` | `/graph/query?q=` | Subgraph around a keyword (BFS, configurable depth) |
| `GET` | `/graph/full` | Full graph (max 200 nodes) |
| `GET` | `/graph/gaps` | Topics researched with no output — knowledge gaps |
| `GET` | `/graph/summary?days=7` | Digest of recent topics |
| `GET` | `/layout/history` | Recent layout changes with reasons |
| `GET` | `/layout/explain` | Why did the OS just change layout? |
| `POST` | `/layout/override` | Manually set layout state |
| `GET` | `/predictions` | Upcoming layout predictions (5 min lookahead) |
| `GET` | `/session/current` | Active work session details |
| `GET` | `/session/replay/:id` | Cognitive session replay timeline |
| `GET` | `/privacy/summary` | Storage path, event count, session count |
| `POST` | `/privacy/block_app` | Block an app from all future tracking |
| `GET` | `/insights/circling` | Topics visited every day for N days — needs a decision? |

### Cognitive Engine API (port 8765)

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/state` | Raw `cognitive_load`, `focus_score`, `is_idle`, `factors`, `confidence` |
| `GET` | `/api/predict` | Next-action predictions from CE's own models |
| `POST` | `/api/event` | Receive `window_focus` / app events from OS Layer |
| `POST` | `/api/block/evaluate` | Block decision with `app_name`, `cognitive_load`, `focus_score` |
| `GET` | `/api/model/summary` | Sequence model info and top predicted apps |
| `GET` | `/api/model/patterns` | Routines, focus pairs, context-switch rate |
| `GET` | `/health` | `{"status": "ok"}` |

---

## Knowledge Graph

The knowledge graph is a directed NetworkX graph rebuilt from SQLite every 5 minutes.

**Nodes** are concept tokens extracted from window titles, file paths, and clipboard — lowercased, de-stopworded (built-in stopword set), minimum 4 characters. Attributes: `freq` (occurrence count), `first_seen`, `last_seen`.

**Edges** have two types:
- **Co-occurrence** — two concepts appear in the same window/file context.
- **Transition** — concept B appears within 3 events after concept A (temporal link, weighted separately).

Edges below `MIN_EDGE_WEIGHT` (default: 2) are pruned on every rebuild. When the graph exceeds `MAX_GRAPH_NODES` (5,000), lowest-frequency nodes are removed. The graph is serialised to `~/.neuralOS/knowledge_graph.pkl` after every rebuild and synced to the `graph_nodes` SQLite table.

**Gap detection** finds nodes with high `freq` but low out-degree — topics you've researched heavily but haven't produced output about. Surfaced via `GET /graph/gaps`.

**Circling-topic alerts** (`GET /insights/circling`) find tokens that appear on every calendar day for N consecutive days — a signal that a topic needs a decision, not more research.

---

## Distraction Blocker

The blocker has three severity modes:

| Mode | Behaviour |
|---|---|
| `gentle` | Shows a suggestion ("Finish your current task first") but doesn't block |
| `moderate` (default) | Blocks with a suggestion and an override countdown |
| `strict` | Hard block — no override available |

**Block logic (evaluated in order):**
1. If the target app is in `ALWAYS_ALLOW` (VS Code, Terminal, Notion, Zoom, etc.) → **allow**.
2. If the user has manually blocked the app → **strict block**.
3. If the user has whitelisted the app → **allow**.
4. If not currently in a focus session (`focus_score < 0.65`) → **allow**.
5. If the target app is not in the known distraction list → **allow**.
6. If `cognitive_load > COGNITIVE_LOAD_THRESHOLD (0.75)` AND `focus_score > 0.7` → **strict block** ("Deep focus").
7. If `focus_score > 0.5` → **moderate block** ("Focus session active").
8. Otherwise → **gentle block**.

The blocker persists user block/whitelist rules to `~/.neuralOS/cognitive_engine/data/blocker_rules.json`. Manage rules via the UI or via the SDK: `POST /p1/block/evaluate` with the `mode` field, or directly via `DistractionBlocker.add_user_block("app_name")`.

---

## Next-Action Predictor

The predictor blends three signal sources, deduplicates by target, and returns the top `PREDICTION_TOPK` (default: 3) predictions sorted by confidence:

1. **Learned sequence model** (🤖) — GBM classifier trained on personal app transition history. Minimum 10 distinct transitions required before it activates.
2. **Context rules** (💡) — 10 hard-coded rules (e.g. `terminal → vs code` at 0.80 confidence, `zoom → notion` at 0.72).
3. **Routine detection** (from PatternLearner) — if the current day/hour matches a learned routine, that routine's primary app is suggested.

Workflow suggestions from the sequence model (collaborative-filtering style: "you often open X after Y") are added as a fourth source (🔗) if they're not already covered.

---

## Tests

```bash
python -m pytest tests/ -v
# or
./scripts/run_tests.sh
```

68 tests covering all components. No webcam, keyboard, or network access is required — all hardware interaction uses simulation fallbacks. Tests cover: CE and OS Layer in-process, cognitive state translation thresholds, layout engine preset application, knowledge graph extraction and pruning, distraction blocker rule evaluation, privacy vault CRUD, session boundary detection, data pipeline buffering, and the full signal pipeline end-to-end.

---

## Running as a Background Service

### Linux (systemd user service)

```ini
# ~/.config/systemd/user/neuralOS.service
[Unit]
Description=NeuralOS
After=graphical-session.target

[Service]
Type=simple
WorkingDirectory=%h/NeuralOS
ExecStart=%h/NeuralOS/.venv/bin/python start.py --no-tracker
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now neuralOS
systemctl --user status neuralOS
```

### macOS (launchd)

```bash
# Create ~/Library/LaunchAgents/com.neuralOS.plist with ProgramArguments pointing to
# /path/to/NeuralOS/.venv/bin/python /path/to/NeuralOS/start.py
launchctl load ~/Library/LaunchAgents/com.neuralOS.plist
```

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `ModuleNotFoundError: fastapi` | `pip install -r requirements.txt` |
| Cognitive Engine shows offline in overlay | Port 8765 in use? Change `API_PORT` in `cognitive_engine/config.py`. Or check it started: `python cognitive_engine/main.py` |
| Webcam shows "simulation mode" | Normal if mediapipe can't open the camera. All other features work. |
| `mediapipe has no attribute 'solutions'` | mediapipe ≥ 0.10 changed its API. NeuralOS auto-detects and uses simulation. |
| Port already in use | Change `SDK_PORT` or `API_PORT` in the respective `config.py` |
| `wmctrl: command not found` | `sudo apt install wmctrl` (Linux only — window management degrades gracefully without it) |
| Permission denied for keyboard monitoring | macOS: grant Accessibility. Linux: `sudo usermod -aG input $USER` then log out/in |
| Knowledge graph not building | Requires `networkx` — `pip install networkx`. Degrades gracefully without it. |
| Want to wipe all data | Privacy Vault tab in UI, or: `python -c "from os_layer.core.privacy_vault import PrivacyVault; PrivacyVault().nuke()"` |
| Tests fail | `python -m pytest tests/ -v` — usually a missing pip package. Run `pip install -r requirements.txt` first. |

---

## Contributing

```bash
python -m pytest tests/ -v    # must pass before any PR (68 tests)
```

Areas to contribute: additional layout presets, richer NLP for the knowledge graph (spaCy / NLTK), calendar integration for routine detection, Windows/macOS native dock/notification APIs, browser extension for deeper web context.
