# NeuralOS — Deployment Guide

## Prerequisites

| Requirement | Version | Notes |
|-------------|---------|-------|
| Python | 3.10+ | 3.11 or 3.12 recommended |
| pip | any | comes with Python |
| Webcam | optional | falls back to simulation automatically |
| OS | Linux / macOS / Windows | all supported |

---

## Step 1 — Get the code

```bash
git clone https://github.com/your-username/NeuralOS.git
cd NeuralOS
```

---

## Step 2 — Create a virtual environment

```bash
python -m venv .venv

# Activate — Linux / macOS:
source .venv/bin/activate

# Activate — Windows:
.venv\Scripts\activate
```

---

## Step 3 — Install dependencies

### Full install (all features):
```bash
pip install -r requirements.txt
```

### Minimal install (no webcam, no ML — good for first run):
```bash
pip install fastapi uvicorn pydantic networkx numpy
```

> **mediapipe note:** If `pip install mediapipe` fails on your platform, NeuralOS
> falls back to simulation mode for webcam analysis automatically. Every other
> feature works normally.

---

## Step 4 — Run the tests

```bash
python -m pytest tests/ -v
# or without pytest:
python tests/test_integration.py
```

Expected: **68 passed**

---

## Step 5 — Start NeuralOS

### Recommended — single command:
```bash
python start.py
```

This starts both services and prints:
```
╔══════════════════════════════════════════════════╗
║           NeuralOS  —  Full System               ║
║  Cognitive Engine   →  http://localhost:8765     ║
║  OS Layer SDK       →  http://localhost:7700     ║
║  Overlay UI         →  http://localhost:7701     ║
╚══════════════════════════════════════════════════╝
```

### Useful flags:
```bash
python start.py --no-webcam    # typing analysis only, skip webcam
python start.py --no-tracker   # skip OS-level window tracking
python start.py --os-only      # OS layer only, without cognitive engine
python start.py --ce-only      # cognitive engine only
python start.py --dev          # verbose debug logging
```

### Run as two separate processes (useful during development):
```bash
# Terminal 1
cd cognitive_engine && python main.py

# Terminal 2
cd os_layer && python main.py
```

---

## Step 6 — Open the UI

| URL | What you'll see |
|-----|----------------|
| `http://localhost:7701` | NeuralOS Overlay — main UI |
| `http://localhost:7700/docs` | SDK REST API docs (auto-generated) |
| `http://localhost:8765/health` | Cognitive Engine health check |
| `http://localhost:8765/api/state` | Live raw cognitive state JSON |

The **green dot** next to "Cognitive Engine" in the overlay confirms both services are connected.

---

## Platform-specific notes

### Linux
For full window management (auto-rearranging windows):
```bash
sudo apt install wmctrl xdotool xclip
pip install ewmh python-xlib
```

For typing monitor:
```bash
# pynput requires X11 or Wayland access — should work out of the box
# If you see permission errors:
sudo usermod -aG input $USER   # then log out and back in
```

### macOS
When you first run, macOS will ask for Accessibility permissions.
Allow them in: **System Settings → Privacy & Security → Accessibility → Terminal (or Python)**

For clipboard capture:
```bash
# pbpaste is used — built into macOS, no install needed
```

### Windows
No extra system packages needed. Window tracking uses native Win32 APIs via `ctypes`.

For typing monitor, pynput may need to be run as administrator if it can't access keyboard events.

---

## Configuration

All settings are in two files — edit these before running:

### `cognitive_engine/config.py`
```python
API_PORT              = 8765   # change if port is in use
WEBCAM_INDEX          = 0      # 0 = default webcam, 1 = second webcam
WEBCAM_FPS            = 5      # lower = less CPU, higher = more responsive
COGNITIVE_LOAD_THRESHOLD = 0.75  # above this = trigger strict blocking
PREDICTION_TOPK       = 3      # how many next-app suggestions to show
```

### `os_layer/config.py`
```python
SDK_PORT              = 7700   # REST API port
PERSON1_PORT          = 8765   # must match cognitive_engine API_PORT
POLL_INTERVAL_S       = 2      # how often OS layer polls cognitive engine

# State classification thresholds (load score vs focus score)
STATE_FLOW_LOAD_MAX      = 0.35
STATE_FLOW_FOCUS_MIN     = 0.72
STATE_FOCUSED_LOAD_MAX   = 0.55
STATE_FOCUSED_FOCUS_MIN  = 0.55
STATE_FATIGUED_LOAD_MIN  = 0.50
STATE_FATIGUED_FOCUS_MAX = 0.45
STATE_DISTRACTED_LOAD_MIN = 0.65
STATE_DISTRACTED_FOCUS_MAX = 0.38

# Privacy — apps that are never tracked
NEVER_TRACK_APPS = {"1password", "bitwarden", "bank", ...}
```

---

## Data storage

Everything is stored locally in `~/.neuralOS/`. Nothing is ever uploaded.

```
~/.neuralOS/
├── neuralOS.db              SQLite database (activity, sessions, states, graph)
├── knowledge_graph.pkl      Second brain graph (NetworkX, serialised)
├── layouts.json             Per-project workspace snapshots
├── vault_index.json         Privacy settings (blocked apps, retention)
├── os_layer.log             OS layer logs
└── cognitive_engine/
    ├── data/                Activity JSONL logs per day
    └── models/              Trained GBM sequence model (pickle)
```

---

## Running as a background service

### Linux (systemd user service):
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

### macOS (launchd):
```xml
<!-- ~/Library/LaunchAgents/com.neuralOS.plist -->
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "...">
<plist version="1.0"><dict>
  <key>Label</key><string>com.neuralOS</string>
  <key>ProgramArguments</key>
  <array>
    <string>/path/to/NeuralOS/.venv/bin/python</string>
    <string>/path/to/NeuralOS/start.py</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
</dict></plist>
```
```bash
launchctl load ~/Library/LaunchAgents/com.neuralOS.plist
```

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `ModuleNotFoundError: fastapi` | `pip install -r requirements.txt` |
| Cognitive Engine shows offline in UI | Check it started (`python cognitive_engine/main.py`). Port 8765 in use? Change `API_PORT` in `cognitive_engine/config.py` |
| Webcam not detected | Normal — simulation mode activates automatically |
| `mediapipe has no attribute 'solutions'` | Your mediapipe version changed its API. NeuralOS auto-detects this and uses simulation |
| `wmctrl: command not found` | `sudo apt install wmctrl` (Linux only, optional) |
| Port already in use | Change `SDK_PORT` / `API_PORT` in respective `config.py` files |
| Tests fail | `python -m pytest tests/ -v` — check the specific error. Usually a missing pip package |
| Permission denied for keyboard monitoring | macOS: grant Accessibility. Linux: add user to `input` group |
| Want to wipe all data | From the Privacy Vault tab in the UI, or: `python -c "from os_layer.core.privacy_vault import PrivacyVault; PrivacyVault().nuke()"` |
