# NeuralOS SDK — Developer Guide

Third-party apps can read cognitive state, publish context, and request block evaluations via the REST API on `http://localhost:7700`.

Full interactive docs: **http://localhost:7700/docs**

---

## Reading cognitive state

```python
import requests

state = requests.get("http://localhost:7700/cognitive/state").json()
# {
#   "state": "focused",       # focused | flow | fatigued | distracted | idle
#   "load_score": 0.42,       # 0.0–1.0 continuous cognitive load
#   "confidence": 0.91,       # how confident the model is
#   "factors": ["gaze_stable", "deep_focus"]
# }
```

---

## Publishing your app's context

Tell NeuralOS what your app is currently doing. Other apps (and the OS itself) can subscribe to this context.

```python
requests.post("http://localhost:7700/context/publish", json={
    "app_id":       "my_code_editor",
    "context_type": "coding",
    "payload": {
        "file":    "auth.py",
        "symbol":  "login_user",
        "language": "python"
    }
})
```

---

## Registering your app's contract (optional)

Declare what context your app produces and consumes:

```python
# Registers via the context_protocol — call at startup
requests.post("http://localhost:7700/context/publish", json={
    "app_id":       "my_docs_app",
    "context_type": "registration",
    "payload": {
        "produces": ["editing", "search"],
        "consumes": ["coding", "meeting"]
    }
})
```

---

## Asking whether to block an app switch

```python
result = requests.post("http://localhost:7700/p1/block/evaluate", json={
    "app_name": "twitter"
}).json()

if result["block"]:
    print(f"Blocked: {result['reason']}")
    print(f"Wait {result['override_wait_sec']}s to override")
    print(result["suggestion"])
```

---

## Getting next-action predictions

```python
preds = requests.get("http://localhost:7700/p1/predictions",
    params={"current_app": "slack"}
).json()

for p in preds["predictions"]:
    print(f"{p['icon']} {p['target']} ({p['confidence']:.0%}) — {p['reason']}")
```

---

## Querying the knowledge graph

```python
# Find concepts related to "authentication"
graph = requests.get("http://localhost:7700/graph/query",
    params={"q": "authentication", "depth": 2}
).json()

for node in graph["nodes"]:
    print(node["id"], "—", node["freq"], "occurrences")
```

---

## Getting the "why" explanation

```python
why = requests.get("http://localhost:7700/layout/explain").json()
print(f"Layout is '{why['layout']}' because: {why['reason']}")
```

---

## Overriding the layout

```python
requests.post("http://localhost:7700/layout/override", json={
    "state":  "focused",
    "reason": "About to start a deep work session"
})
```

---

## All available endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/cognitive/state` | Current translated cognitive state |
| POST | `/cognitive/state` | Receive state from cognitive engine |
| POST | `/cognitive/correction` | User corrects detected state |
| GET | `/p1/state` | Raw state from cognitive engine |
| GET | `/p1/predictions` | Next-action predictions |
| POST | `/p1/block/evaluate` | Evaluate whether to block an app |
| GET | `/p1/model/summary` | Cognitive model summary |
| GET | `/p1/model/patterns` | Behavioral patterns |
| GET | `/p1/blocker/log` | Distraction block history |
| GET | `/p1/status` | Is cognitive engine connected? |
| POST | `/context/publish` | Publish app context |
| GET | `/context/current` | Latest inter-app context bundle |
| GET | `/graph/query?q=` | Subgraph around a keyword |
| GET | `/graph/full` | Full knowledge graph (max 200 nodes) |
| GET | `/graph/gaps` | Topics researched but no output |
| GET | `/graph/summary?days=7` | Digest of recent topics |
| GET | `/layout/history` | Recent layout changes |
| GET | `/layout/explain` | Why the OS made its last change |
| POST | `/layout/override` | Override current layout |
| GET | `/predictions` | Upcoming layout predictions |
| GET | `/session/current` | Current work session |
| GET | `/session/replay/:id` | Session cognitive replay |
| GET | `/privacy/summary` | What data is stored |
| POST | `/privacy/block_app` | Block an app from tracking |
| GET | `/insights/circling` | Topics you keep returning to |
