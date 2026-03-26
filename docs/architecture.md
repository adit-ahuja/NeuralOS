# NeuralOS Architecture

## Service Overview

NeuralOS is two Python services that talk to each other over HTTP on localhost.

```
┌─────────────────────────────────────────────────────────────┐
│                    User's Machine                           │
│                                                             │
│  ┌──────────────────────┐    ┌───────────────────────────┐  │
│  │  Cognitive Engine    │    │       OS Layer            │  │
│  │  (port 8765)         │    │  (ports 7700, 7701)       │  │
│  │                      │    │                           │  │
│  │  webcam_analyzer  ──►│    │◄── person1_bridge polls   │  │
│  │  typing_analyzer  ──►│    │    every 2 seconds        │  │
│  │        │             │    │         │                 │  │
│  │        ▼             │    │         ▼                 │  │
│  │  user_model          │    │  cognitive_bridge         │  │
│  │  pattern_learner     │    │  layout_engine            │  │
│  │  distraction_blocker │    │  knowledge_graph          │  │
│  │  next_action         │    │  activity_tracker         │  │
│  │                      │    │  overlay_server → browser │  │
│  └──────────────────────┘    └───────────────────────────┘  │
│                                                             │
│  ~/.neuralOS/  (all data, fully local)                      │
└─────────────────────────────────────────────────────────────┘
```

## Data Flow

### Cognitive signals (CE → OS Layer)
1. `WebcamAnalyzer` runs at 5 FPS, extracting blink rate, gaze stability, eye openness, mouth tension
2. `TypingAnalyzer` measures WPM, error rate, inter-key interval variance
3. `GET /api/state` blends both into `cognitive_load` (0–1) and `focus_score` (0–1)
4. `Person1Bridge` polls this every 2s, translates to a named state (`flow`/`focused`/`fatigued`/`distracted`/`idle`)
5. `CognitiveBridge.receive()` stores it and fires the `LayoutEngine`

### State → named state translation
| cognitive_load | focus_score | state |
|---|---|---|
| < 0.35 | ≥ 0.72 | `flow` |
| < 0.55 | ≥ 0.55 | `focused` |
| > 0.65 | < 0.38 | `distracted` |
| > 0.50 | < 0.45 | `fatigued` |
| any (is_idle=True) | — | `idle` |

Thresholds are tunable in `os_layer/config.py`.

### Activity events (OS Layer → CE)
1. `ActivityTracker` polls the active window every 2s
2. Events go to `DataPipeline` → `SQLite`
3. `Person1Bridge` forwards each `window_focus` event to `POST /api/event`
4. CE's `user_model` and `pattern_learner` learn from real usage

### Layout changes
1. `CognitiveBridge` receives a new state
2. Fires `LayoutEngine.on_cognitive_state()`
3. `LayoutEngine` checks confidence threshold (< 0.4 = ignore)
4. Applies OS-level changes: hide/show dock, notification mode, window arrangement
5. Fires SSE event → browser overlay updates in real time

### Knowledge graph
1. `KnowledgeGraphBuilder` reads from SQLite every 5 minutes
2. Extracts concepts from window titles, file paths, clipboard snippets
3. Builds a directed graph: nodes = concepts/apps/files, edges = co-occurrence + transitions
4. Results stored in `~/.neuralOS/knowledge_graph.pkl` and synced to `graph_nodes` table

## Database Schema (SQLite)

```sql
activity_events     -- raw events: window_focus, typing_burst, clipboard, idle
sessions            -- aggregated work sessions with focus score
cognitive_states    -- snapshots of mental state over time
layout_history      -- every layout change with reason
project_layouts     -- saved workspace snapshots per project
graph_nodes         -- knowledge graph node metadata
sdk_context_events  -- inter-app context events from third-party apps
replay_frames       -- session replay timeline frames
```

## SDK / API surface

### OS Layer SDK (port 7700)
Full docs at `http://localhost:7700/docs`

Key endpoints:
- `GET  /cognitive/state` — current translated state
- `POST /cognitive/correction` — user corrects the model
- `GET  /p1/predictions` — next-action predictions from CE
- `POST /p1/block/evaluate` — should this app switch be blocked?
- `GET  /graph/query?q=keyword` — subgraph around a concept
- `POST /context/publish` — third-party app publishes context
- `GET  /context/current` — latest inter-app context bundle
- `GET  /layout/explain` — why did the OS just do that?
- `GET  /privacy/summary` — what data is stored
- `GET  /session/replay/:id` — cognitive session replay

### Cognitive Engine API (port 8765)
- `GET  /api/state` — raw cognitive load + focus score
- `GET  /api/predict` — next-action predictions
- `POST /api/event` — receive app event from OS layer
- `POST /api/block/evaluate` — evaluate whether to block an app switch
- `GET  /api/model/summary` — learned cognitive model summary
- `GET  /api/model/patterns` — detected behavioral patterns
