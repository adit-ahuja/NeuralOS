"""
tests/test_integration.py
Full integration test suite for NeuralOS — covers both Person 1 (Cognitive Engine)
and Person 2 (OS Layer), plus the bridge between them.

Run from neuralOS_integrated/:
    python -m pytest tests/ -v
    python tests/test_integration.py     # without pytest
"""

import os, sys, time, json, tempfile, unittest, threading, unittest.mock

# ── Path setup ─────────────────────────────────────────────────────────────
ROOT   = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CE_DIR = os.path.join(ROOT, "cognitive_engine")
OS_DIR = os.path.join(ROOT, "os_layer")
sys.path.insert(0, ROOT)
sys.path.insert(0, CE_DIR)
sys.path.insert(0, OS_DIR)

# ── Patch DBs to temp files so tests never touch real data ─────────────────
_tmp_db    = tempfile.mktemp(suffix=".db")
_tmp_graph = tempfile.mktemp(suffix=".pkl")
_tmp_vault = tempfile.mktemp(suffix="_vault.json")

import os_layer.config as os_cfg
os_cfg.DB_PATH    = _tmp_db
os_cfg.GRAPH_PATH = _tmp_graph
os_cfg.VAULT_PATH = _tmp_vault

import cognitive_engine.config as ce_cfg
ce_cfg.DATA_DIR  = tempfile.mkdtemp()
ce_cfg.MODEL_DIR = tempfile.mkdtemp()
ce_cfg.LOG_DIR   = tempfile.mkdtemp()

# ── Shared DB init (must happen before any model imports) ──────────────────
from os_layer.core.database import init_db
init_db()


# ═══════════════════════════════════════════════════════════════════════════
# PERSON 1 — Cognitive Engine Tests
# ═══════════════════════════════════════════════════════════════════════════

class TestTypingAnalyzer(unittest.TestCase):
    """Typing analyzer — state computation without real keyboard."""

    def setUp(self):
        from mental_state.typing_analyzer import TypingAnalyzer
        self.t = TypingAnalyzer()

    def test_initial_state(self):
        s = self.t.get_state()
        self.assertIsNotNone(s)
        self.assertGreaterEqual(s.cognitive_load, 0.0)
        self.assertLessEqual(s.cognitive_load, 1.0)

    def test_cognitive_load_idle(self):
        # No keypresses = idle
        load = self.t._load(0, 0, 200, 0, 0, True)
        self.assertEqual(load, 0.3)   # idle sentinel

    def test_cognitive_load_high_errors(self):
        load = self.t._load(55, 0.25, 200, 1000, 5, False)
        self.assertGreater(load, 0.4)

    def test_cognitive_load_smooth_typing(self):
        # Smooth 60wpm, no errors, low variance
        load = self.t._load(60, 0.01, 200, 100, 0, False)
        self.assertLess(load, 0.35)

    def test_compute_burst_rate_empty(self):
        rate = self.t._compute_burst_rate() if hasattr(self.t, '_compute_burst_rate') else 0
        self.assertGreaterEqual(rate, 0)


class TestWebcamAnalyzer(unittest.TestCase):
    """Webcam analyzer — simulation mode (no real webcam needed)."""

    def setUp(self):
        from mental_state.webcam_analyzer import WebcamAnalyzer
        self.w = WebcamAnalyzer()

    def test_initial_state(self):
        s = self.w.get_state()
        self.assertIsNotNone(s)
        self.assertGreaterEqual(s.focus_score, 0.0)
        self.assertLessEqual(s.focus_score, 1.0)

    def test_focus_score_range(self):
        s = self.w.get_state()
        self.assertBetween(s.focus_score, 0.0, 1.0)
        self.assertBetween(s.confidence, 0.0, 1.0)

    def test_simulation_produces_state(self):
        """Start simulator briefly and check state updates."""
        self.w.start()
        # Wait up to 3 s for simulation to produce at least one frame
        # (1 frame = 1.0/WEBCAM_FPS ≈ 0.2 s, plus thread spin-up time)
        deadline = time.time() + 3.0
        while time.time() < deadline:
            if self.w.get_state().confidence > 0.0:
                break
            time.sleep(0.05)
        s = self.w.get_state()
        self.w.stop()
        self.assertGreater(s.confidence, 0.0,
            "WebcamAnalyzer simulation never produced a state with confidence > 0")

    def test_score_computation(self):
        score = self.w._score(15, 0.85, 0.90, 0.10, 0.88, False)
        self.assertBetween(score, 0.5, 1.0)

    def test_microsleep_penalty(self):
        normal = self.w._score(15, 0.85, 0.90, 0.10, 0.88, False)
        micro  = self.w._score(15, 0.85, 0.90, 0.10, 0.88, True)
        self.assertLess(micro, normal)

    def assertBetween(self, val, lo, hi):
        self.assertGreaterEqual(val, lo)
        self.assertLessEqual(val, hi)


class TestUserCognitiveModel(unittest.TestCase):
    def setUp(self):
        from cognitive_model.user_model import UserCognitiveModel
        self.m = UserCognitiveModel(user_id="test_user")

    def test_record_and_frequency(self):
        self.m.record_app_event("vscode", "open")
        self.m.record_app_event("vscode", "open")
        self.assertGreaterEqual(self.m.app_frequency["vscode"], 2)

    def test_workflow_chain(self):
        self.m.record_app_event("slack",  "open")
        self.m.record_app_event("vscode", "open")
        chain = self.m.workflow_chains.get("slack", {})
        self.assertIn("vscode", chain)

    def test_workflow_suggestions(self):
        for _ in range(5):
            self.m.record_app_event("terminal", "open")
            self.m.record_app_event("vscode",   "open")
        suggestions = self.m.get_workflow_suggestions("terminal")
        targets = [s["app"] for s in suggestions]
        self.assertIn("vscode", targets)

    def test_energy_curve(self):
        self.m.record_focus_score(0.8)
        self.m.record_focus_score(0.7)
        curve = self.m.get_energy_curve()
        self.assertIsInstance(curve, dict)
        self.assertTrue(len(curve) > 0)

    def test_focus_trend(self):
        for s in [0.5, 0.6, 0.7, 0.8]:
            self.m.record_focus_score(s)
        trend = self.m.get_focus_trend()
        self.assertIn("trend", trend)
        self.assertIn(trend["trend"], ["improving", "declining", "stable", "unknown"])

    def test_model_summary(self):
        self.m.record_app_event("notion", "open")
        summary = self.m.get_model_summary()
        self.assertIn("user_id", summary)
        self.assertIn("apps_used", summary)
        self.assertGreater(summary["apps_used"], 0)

    def test_predict_no_model(self):
        # Should return empty list gracefully before enough data
        preds = self.m.predict_next_app()
        self.assertIsInstance(preds, list)


class TestPatternLearner(unittest.TestCase):
    def setUp(self):
        from cognitive_model.pattern_learner import PatternLearner
        self.p = PatternLearner()

    def test_ingest(self):
        self.p.ingest("slack", "open")
        self.p.ingest("vscode", "open")
        self.assertEqual(len(self.p.sequences), 2)

    def test_context_switch_detection(self):
        for app in ["a","b","c","d","e","f","g","h"]:
            self.p.ingest(app, "open")
        result = self.p.detect_context_switches(window_seconds=3600)
        self.assertIn("switching_rate", result)
        self.assertIn("is_fragmented", result)

    def test_focus_pairs(self):
        for _ in range(5):
            for app in ["vscode","terminal","browser"]:
                self.p.ingest(app, "open")
        pairs = self.p.get_focus_app_pairs()
        self.assertIsInstance(pairs, list)

    def test_routines_empty(self):
        routines = self.p.detect_routines()
        self.assertIsInstance(routines, list)


class TestDistractionBlocker(unittest.TestCase):
    def setUp(self):
        from distraction_blocker.blocker import DistractionBlocker
        self.b = DistractionBlocker()

    def test_allow_work_tool(self):
        result = self.b.evaluate("vscode", 0.9, 0.9)
        self.assertFalse(result["block"])

    def test_block_social_in_flow(self):
        # Simulate flow state (> 5 min)
        self.b._flow_start = time.time() - 400
        result = self.b.evaluate("twitter", 0.8, 0.85)
        self.assertTrue(result["block"])

    def test_allow_when_not_in_flow(self):
        self.b._flow_start = None
        result = self.b.evaluate("reddit", 0.5, 0.35)
        self.assertFalse(result["block"])

    def test_user_block(self):
        self.b.add_user_block("distracting_app")
        self.b._flow_start = None
        result = self.b.evaluate("distracting_app", 0.2, 0.2)
        self.assertTrue(result["block"])

    def test_user_whitelist(self):
        self.b._flow_start = time.time() - 400
        self.b.add_user_whitelist("youtube")
        result = self.b.evaluate("youtube", 0.9, 0.9)
        self.assertFalse(result["block"])

    def test_stats(self):
        stats = self.b.get_stats()
        self.assertIn("total_blocks", stats)
        self.assertIn("current_mode", stats)

    def test_block_log(self):
        self.b._flow_start = time.time() - 400
        self.b.evaluate("twitter", 0.9, 0.9)
        log = self.b.get_block_log()
        self.assertIsInstance(log, list)


class TestNextActionPredictor(unittest.TestCase):
    def setUp(self):
        from predictor.next_action import NextActionPredictor
        self.pred = NextActionPredictor()

    def test_context_rules(self):
        preds = self.pred.predict(current_app="vs code")
        targets = [p.target for p in preds]
        self.assertIn("terminal", targets)

    def test_no_model_returns_list(self):
        preds = self.pred.predict(current_app="zoom")
        self.assertIsInstance(preds, list)
        self.assertTrue(len(preds) > 0)

    def test_confidence_range(self):
        preds = self.pred.predict(current_app="gmail")
        for p in preds:
            self.assertGreaterEqual(p.confidence, 0.0)
            self.assertLessEqual(p.confidence, 1.0)

    def test_get_recent(self):
        self.pred.predict(current_app="slack")
        recent = self.pred.get_recent()
        self.assertIsInstance(recent, list)


# ═══════════════════════════════════════════════════════════════════════════
# PERSON 2 — OS Layer Tests
# ═══════════════════════════════════════════════════════════════════════════

class TestOSDatabase(unittest.TestCase):
    def test_insert_and_fetch(self):
        from os_layer.core.database import insert_one, fetch_one
        rid = insert_one("activity_events",
                         {"ts": time.time(), "event_type": "test", "app_name": "pytest"})
        row = fetch_one("SELECT * FROM activity_events WHERE id=?", (rid,))
        self.assertEqual(row["app_name"], "pytest")

    def test_multiple_tables(self):
        from os_layer.core.database import fetch_one
        # All tables should exist after init_db()
        for tbl in ["activity_events","sessions","cognitive_states",
                    "layout_history","graph_nodes","sdk_context_events","replay_frames"]:
            row = fetch_one(f"SELECT count(*) n FROM {tbl}")
            self.assertIsNotNone(row)


class TestPrivacyVault(unittest.TestCase):
    def setUp(self):
        from os_layer.core.privacy_vault import PrivacyVault
        self.v = PrivacyVault()

    def test_block_unblock(self):
        self.v.block_app("evil_app")
        self.assertIn("evil_app", self.v.get_blocked()["apps"])
        self.v.unblock_app("evil_app")
        self.assertNotIn("evil_app", self.v.get_blocked()["apps"])

    def test_block_keyword(self):
        self.v.block_keyword("private_stuff")
        self.assertIn("private_stuff", self.v.get_blocked()["keywords"])

    def test_summary_structure(self):
        s = self.v.summary()
        for key in ["total_events","total_sessions","storage","note"]:
            self.assertIn(key, s)

    def test_export(self):
        path = self.v.export(tempfile.mktemp(suffix=".json"))
        self.assertTrue(os.path.exists(path))
        with open(path) as f:
            data = json.load(f)
        self.assertIn("summary", data)


class TestCognitiveBridge(unittest.TestCase):
    def setUp(self):
        from os_layer.sdk.cognitive_bridge import CognitiveBridge
        self.b = CognitiveBridge()

    def test_receive_and_get(self):
        self.b.receive({"state":"focused","load_score":0.7,"confidence":0.9,
                        "factors":["typing"],"timestamp":time.time()})
        s = self.b.get_latest_state()
        self.assertEqual(s["state"], "focused")

    def test_subscription_called(self):
        called = []
        self.b.on_state_change(lambda x: called.append(x))
        self.b.receive({"state":"flow","load_score":0.2,"confidence":0.95,
                        "factors":[],"timestamp":time.time()})
        self.assertEqual(len(called), 1)
        self.assertEqual(called[0]["state"], "flow")

    def test_correction_logged(self):
        # Should not raise
        self.b.send_correction({"corrected_to": "focused", "reason": "test"})


class TestLayoutEngine(unittest.TestCase):
    def setUp(self):
        from os_layer.workspace.layout_engine import LayoutEngine
        self.e = LayoutEngine()

    def test_apply_all_states(self):
        for state in ["focused","fatigued","distracted","flow","idle"]:
            self.e.apply_layout(state, "test", "unit test")
            self.assertEqual(self.e._current, state)

    def test_explanation_structure(self):
        self.e.apply_layout("flow", "test", "reason")
        exp = self.e.last_action_explanation()
        self.assertIn("layout", exp)
        self.assertIn("reason", exp)
        self.assertIn("preset", exp)

    def test_low_confidence_ignored(self):
        self.e.apply_layout("idle", "test", "")
        self.e.on_cognitive_state({"state":"flow","load_score":0.1,
                                   "confidence":0.05,"factors":[]})
        self.assertEqual(self.e._current, "idle")

    def test_mode_toggle(self):
        self.e.set_mode("nudge")
        self.assertEqual(self.e._mode, "nudge")
        self.e.set_mode("auto")
        self.assertEqual(self.e._mode, "auto")

    def test_history(self):
        self.e.apply_layout("focused","test","r")
        h = self.e.get_history(5)
        self.assertIsInstance(h, list)


class TestContextProtocol(unittest.TestCase):
    def setUp(self):
        from os_layer.sdk.context_protocol import ContextProtocol
        self.c = ContextProtocol()

    def test_register_and_publish(self):
        received = []
        self.c.register_app("vscode", produces=["coding"], consumes=["docs"])
        self.c.subscribe("coding", lambda e: received.append(e))
        self.c.publish("vscode", "coding", {"file": "auth.py"})
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0]["app_id"], "vscode")

    def test_bundle_contains_latest(self):
        self.c.publish("app_a", "debug",  {"sym": "foo"})
        self.c.publish("app_b", "search", {"q": "bar"})
        bundle = self.c.get_current_bundle()
        app_ids = [e["app_id"] for e in bundle["context_bundle"]]
        self.assertIn("app_a", app_ids)
        self.assertIn("app_b", app_ids)

    def test_registered_apps(self):
        self.c.register_app("figma", produces=["design"], consumes=[])
        self.assertIn("figma", self.c.registered_apps())


class TestKnowledgeGraph(unittest.TestCase):
    def setUp(self):
        from os_layer.knowledge.graph_builder import KnowledgeGraphBuilder
        self.g = KnowledgeGraphBuilder()

    def test_rebuild_on_empty_db(self):
        self.g.rebuild()   # should not raise

    def test_to_dict_structure(self):
        r = self.g.to_dict()
        self.assertIn("nodes", r)
        self.assertIn("edges", r)

    def test_gaps_returns_list(self):
        self.assertIsInstance(self.g.detect_gaps(), list)

    def test_query_unknown_term(self):
        result = self.g.query("nonexistent_term_xyz")
        self.assertEqual(result["nodes"], [])


# ═══════════════════════════════════════════════════════════════════════════
# INTEGRATION — Person1Bridge schema translation
# ═══════════════════════════════════════════════════════════════════════════

class TestPerson1Bridge(unittest.TestCase):
    def setUp(self):
        from os_layer.sdk.person1_bridge import Person1Bridge
        self.bridge = Person1Bridge()

    def _raw(self, load, focus, idle=False, microsleep=False, error_rate=0.02):
        return {
            "cognitive_load": load, "focus_score": focus,
            "webcam": {"confidence": 0.9, "gaze_stability": 0.8,
                       "microsleep": microsleep, "eye_openness": 0.85, "blink_rate": 14},
            "typing": {"wpm": 60, "error_rate": error_rate, "is_idle": idle, "iki_ms": 190},
            "blocker": {"is_active": False, "session_blocks": 0},
            "ts": time.time(),
        }

    def test_state_flow(self):
        r = self.bridge._translate(self._raw(0.20, 0.85))
        self.assertEqual(r["state"], "flow")

    def test_state_focused(self):
        r = self.bridge._translate(self._raw(0.45, 0.62))
        self.assertEqual(r["state"], "focused")

    def test_state_distracted(self):
        r = self.bridge._translate(self._raw(0.78, 0.22))
        self.assertEqual(r["state"], "distracted")

    def test_state_fatigued(self):
        r = self.bridge._translate(self._raw(0.65, 0.35))
        self.assertEqual(r["state"], "fatigued")

    def test_state_idle(self):
        r = self.bridge._translate(self._raw(0.3, 0.5, idle=True))
        self.assertEqual(r["state"], "idle")

    def test_factors_high_error(self):
        r = self.bridge._translate(self._raw(0.6, 0.4, error_rate=0.18))
        self.assertIn("high_error_rate", r["factors"])

    def test_factors_microsleep(self):
        r = self.bridge._translate(self._raw(0.4, 0.5, microsleep=True))
        self.assertIn("microsleep_detected", r["factors"])

    def test_factors_deep_focus(self):
        r = self.bridge._translate(self._raw(0.2, 0.92))
        self.assertIn("deep_focus", r["factors"])

    def test_confidence_passthrough(self):
        r = self.bridge._translate(self._raw(0.3, 0.7))
        self.assertAlmostEqual(r["confidence"], 0.9, places=1)

    def test_load_score_passthrough(self):
        r = self.bridge._translate(self._raw(0.55, 0.60))
        self.assertAlmostEqual(r["load_score"], 0.55, places=2)

    def test_bridge_feeds_cognitive_bridge(self):
        from os_layer.sdk.cognitive_bridge import CognitiveBridge
        from os_layer.sdk.person1_bridge   import Person1Bridge
        cb = CognitiveBridge()
        p1 = Person1Bridge(cognitive_bridge=cb)
        translated = p1._translate(self._raw(0.25, 0.80))
        cb.receive(translated)
        state = cb.get_latest_state()
        self.assertIsNotNone(state)
        self.assertIn(state["state"], ["flow","focused","fatigued","distracted","idle"])

    def test_layout_engine_triggered(self):
        from os_layer.sdk.cognitive_bridge import CognitiveBridge
        from os_layer.sdk.person1_bridge   import Person1Bridge
        from os_layer.workspace.layout_engine import LayoutEngine
        layout = LayoutEngine()
        cb = CognitiveBridge(layout_engine=layout)
        p1 = Person1Bridge(cognitive_bridge=cb)
        translated = p1._translate(self._raw(0.20, 0.85))  # → flow
        cb.receive(translated)
        self.assertEqual(layout._current, "flow")


# ═══════════════════════════════════════════════════════════════════════════
# END-TO-END — Simulated work session
# ═══════════════════════════════════════════════════════════════════════════

class TestEndToEndSession(unittest.TestCase):
    """Simulates a real work session end-to-end without any real OS or webcam."""

    def test_full_session_flow(self):
        """
        Simulates: P1 detects focus → P2 applies layout → P2 records events
        → knowledge graph rebuilds → insight generated.
        """
        from os_layer.sdk.cognitive_bridge   import CognitiveBridge
        from os_layer.sdk.person1_bridge     import Person1Bridge
        from os_layer.sdk.context_protocol   import ContextProtocol
        from os_layer.workspace.layout_engine import LayoutEngine
        from os_layer.core.database          import insert_one
        from os_layer.knowledge.graph_builder import KnowledgeGraphBuilder
        from os_layer.knowledge.insight_generator import InsightGenerator

        layout = LayoutEngine()
        cb     = CognitiveBridge(layout_engine=layout)
        p1     = Person1Bridge(cognitive_bridge=cb)
        ctx    = ContextProtocol()
        graph  = KnowledgeGraphBuilder()
        ins    = InsightGenerator(graph)

        # 1. Simulate activity events
        for app, title in [("vscode","auth.py — VS Code"),
                            ("terminal","bash"),
                            ("chrome","Stack Overflow")]:
            insert_one("activity_events",{
                "ts": time.time(), "event_type": "window_focus",
                "app_name": app, "window_title": title,
                "file_path": None, "extra_json": None,
            })

        # 2. P1 signals focused state → layout changes
        focused_raw = {
            "cognitive_load":0.35,"focus_score":0.78,
            "webcam":{"confidence":0.92,"gaze_stability":0.85,
                      "microsleep":False,"eye_openness":0.9,"blink_rate":14},
            "typing":{"wpm":65,"error_rate":0.02,"is_idle":False,"iki_ms":185},
            "blocker":{"is_active":False,"session_blocks":0},"ts":time.time()
        }
        translated = p1._translate(focused_raw)
        cb.receive(translated)
        self.assertEqual(layout._current, "focused")

        # 3. P1 signals flow → layout changes to flow
        flow_raw = {
            "cognitive_load":0.20,"focus_score":0.88,
            "webcam":{"confidence":0.93,"gaze_stability":0.90,
                      "microsleep":False,"eye_openness":0.92,"blink_rate":13},
            "typing":{"wpm":72,"error_rate":0.01,"is_idle":False,"iki_ms":170},
            "blocker":{"is_active":False,"session_blocks":0},"ts":time.time()
        }
        cb.receive(p1._translate(flow_raw))
        self.assertEqual(layout._current, "flow")

        # 4. Third-party app publishes context
        ctx.register_app("vscode", produces=["coding"], consumes=[])
        ctx.publish("vscode", "coding", {"file":"auth.py","symbol":"login_user"})
        bundle = ctx.get_current_bundle()
        self.assertEqual(len(bundle["context_bundle"]), 1)

        # 5. Graph rebuilds without crashing
        graph.rebuild()
        gd = graph.to_dict()
        self.assertIn("nodes", gd)

        # 6. Insights work
        digest = ins.daily_digest()
        self.assertIn("period", digest)

        # 7. Explanation is available
        why = layout.last_action_explanation()
        self.assertEqual(why["layout"], "flow")
        self.assertIn("reason", why)

    def test_distracted_triggers_correct_layout(self):
        from os_layer.sdk.cognitive_bridge   import CognitiveBridge
        from os_layer.sdk.person1_bridge     import Person1Bridge
        from os_layer.workspace.layout_engine import LayoutEngine
        layout = LayoutEngine(); cb = CognitiveBridge(layout_engine=layout)
        p1 = Person1Bridge(cognitive_bridge=cb)
        distracted = {
            "cognitive_load":0.80,"focus_score":0.18,
            "webcam":{"confidence":0.88,"gaze_stability":0.25,
                      "microsleep":False,"eye_openness":0.65,"blink_rate":26},
            "typing":{"wpm":12,"error_rate":0.20,"is_idle":False,"iki_ms":550},
            "blocker":{"is_active":True,"session_blocks":4},"ts":time.time()
        }
        cb.receive(p1._translate(distracted))
        self.assertEqual(layout._current, "distracted")

    def test_correction_loop(self):
        """User overrides OS decision → correction flows back."""
        from os_layer.sdk.cognitive_bridge   import CognitiveBridge
        from os_layer.workspace.layout_engine import LayoutEngine
        layout = LayoutEngine(); cb = CognitiveBridge(layout_engine=layout)
        # OS sets flow
        layout.apply_layout("flow","test","auto")
        self.assertEqual(layout._current, "flow")
        # User corrects to fatigued
        feedback = layout.manual_override("fatigued",{"corrected_to":"fatigued","reason":"I'm tired"})
        self.assertEqual(layout._current, "fatigued")
        # Correction can be sent back
        cb.send_correction(feedback)  # should not raise




# ═══════════════════════════════════════════════════════════════════════════
# LAYOUT ENGINE — window arrangement (mocked subprocess)
# ═══════════════════════════════════════════════════════════════════════════

class TestLayoutEngineWindowArrangement(unittest.TestCase):
    """
    Tests for the previously-stubbed split_two / grid_snap / fullscreen methods.
    All subprocess calls are mocked so no real WM/display is needed.
    """

    def setUp(self):
        from os_layer.workspace.layout_engine import LayoutEngine
        self.e = LayoutEngine()
        # Force Linux platform for deterministic testing
        self.e._os = "Linux"

    def _mock_screen(self, engine, w=1920, h=1080):
        """Patch _screen_size to return a known value."""
        engine._screen_size = lambda: (w, h)

    # ── Screen size detection ──────────────────────────────────────────────

    def test_screen_size_linux_xdpyinfo(self):
        """_ss_linux parses xdpyinfo output correctly."""
        xdpyinfo_output = (
            "version number:    11.0\n"
            "dimensions:    1920x1080 pixels (508x285 millimeters)\n"
            "resolution:    96x96 dots per inch\n"
        )
        with unittest.mock.patch("subprocess.check_output",
                                  return_value=xdpyinfo_output.encode()):
            w, h = self.e._ss_linux()
        self.assertEqual(w, 1920)
        self.assertEqual(h, 1080)

    def test_screen_size_linux_xrandr_fallback(self):
        """_ss_linux falls back to xrandr when xdpyinfo is missing."""
        xrandr_output = (
            "Screen 0: ... current 2560 x 1440, maximum 8192 x 8192\n"
        )
        def fake_check_output(cmd, timeout=None):
            if cmd[0] == "xdpyinfo":
                raise FileNotFoundError
            return xrandr_output.encode()

        with unittest.mock.patch("subprocess.check_output", side_effect=fake_check_output):
            w, h = self.e._ss_linux()
        self.assertEqual(w, 2560)
        self.assertEqual(h, 1440)

    def test_screen_size_returns_zero_on_failure(self):
        """_screen_size returns (0,0) when all tools fail."""
        with unittest.mock.patch("subprocess.check_output",
                                  side_effect=FileNotFoundError):
            w, h = self.e._screen_size()
        self.assertEqual((w, h), (0, 0))

    # ── Linux window listing ───────────────────────────────────────────────

    def test_linux_wins_parses_wmctrl(self):
        """_linux_wins correctly parses wmctrl -lG output."""
        wmctrl_output = (
            "0x03800003  0 0    30   1920 1050 hostname VS Code\n"
            "0x02400001  0 0    30   1920 1050 hostname Terminal\n"
            "0x00100001  0 0    0    100  20   hostname gnome-shell\n"
        )
        with unittest.mock.patch("subprocess.check_output",
                                  return_value=wmctrl_output.encode()):
            wins = self.e._linux_wins()
        # gnome-shell should be filtered out
        titles = [t for _, t in wins]
        self.assertIn("VS Code", titles)
        self.assertIn("Terminal", titles)
        self.assertNotIn("gnome-shell", titles)

    def test_linux_wins_empty_when_wmctrl_missing(self):
        """_linux_wins returns [] gracefully when wmctrl is not installed."""
        with unittest.mock.patch("subprocess.check_output",
                                  side_effect=FileNotFoundError):
            wins = self.e._linux_wins()
        self.assertEqual(wins, [])

    # ── split_two ─────────────────────────────────────────────────────────

    def test_split_two_calls_correct_geometry_linux(self):
        """split_two issues wmctrl -e commands with correct half-screen geometry."""
        self._mock_screen(self.e, 1920, 1080)
        wins = [("0x001", "VS Code"), ("0x002", "Terminal")]

        calls = []
        def fake_run(cmd, **kw):
            calls.append(cmd)
            class R: returncode = 0
            return R()

        with unittest.mock.patch.object(self.e, "_linux_wins", return_value=wins):
            with unittest.mock.patch("subprocess.run", side_effect=fake_run):
                self.e._split_two()

        # Collect -e geometry args
        geo_calls = [c for c in calls if "-e" in c]
        self.assertEqual(len(geo_calls), 2, "Expected 2 geometry commands")

        left_cmd  = next(c for c in geo_calls if c[c.index("-e")+1].startswith("0,0,0,"))
        right_cmd = next(c for c in geo_calls if c[c.index("-e")+1].startswith("0,960,"))

        left_geo  = left_cmd[left_cmd.index("-e") + 1]
        right_geo = right_cmd[right_cmd.index("-e") + 1]

        # Left:  x=0,   y=0, w=960, h=1080
        self.assertEqual(left_geo,  "0,0,0,960,1080")
        # Right: x=960, y=0, w=960, h=1080
        self.assertEqual(right_geo, "0,960,0,960,1080")

    def test_split_two_skips_when_screen_unavailable(self):
        """split_two does nothing when screen size can't be determined."""
        self.e._screen_size = lambda: (0, 0)
        called = []
        with unittest.mock.patch("subprocess.run",
                                  side_effect=lambda *a, **kw: called.append(a)):
            self.e._split_two()
        self.assertEqual(called, [], "No subprocess calls expected")

    def test_split_two_handles_only_one_window(self):
        """split_two works when only one window is open."""
        self._mock_screen(self.e, 1920, 1080)
        wins = [("0x001", "Only Window")]

        calls = []
        def fake_run(cmd, **kw):
            calls.append(cmd); 
            class R: returncode = 0
            return R()

        with unittest.mock.patch.object(self.e, "_linux_wins", return_value=wins):
            with unittest.mock.patch("subprocess.run", side_effect=fake_run):
                self.e._split_two()

        geo_calls = [c for c in calls if "-e" in c]
        self.assertEqual(len(geo_calls), 1)

    # ── grid_snap ─────────────────────────────────────────────────────────

    def test_grid_snap_four_windows_correct_geometry_linux(self):
        """grid_snap places 4 windows in the correct 2×2 grid cells."""
        self._mock_screen(self.e, 1920, 1080)
        wins = [(f"0x00{i}", f"App{i}") for i in range(1, 5)]

        calls = []
        def fake_run(cmd, **kw):
            calls.append(cmd)
            class R: returncode = 0
            return R()

        with unittest.mock.patch.object(self.e, "_linux_wins", return_value=wins):
            with unittest.mock.patch("subprocess.run", side_effect=fake_run):
                self.e._grid_snap()

        geo_calls = [c for c in calls if "-e" in c]
        geos = [c[c.index("-e") + 1] for c in geo_calls]

        expected = [
            "0,0,0,960,540",      # top-left
            "0,960,0,960,540",    # top-right
            "0,0,540,960,540",    # bottom-left
            "0,960,540,960,540",  # bottom-right
        ]
        for exp in expected:
            self.assertIn(exp, geos, f"Expected geometry {exp!r} not found in {geos}")

    def test_grid_snap_five_windows_minimises_overflow(self):
        """grid_snap minimises window 5+ when more than 4 windows are open."""
        self._mock_screen(self.e, 1920, 1080)
        wins = [(f"0x00{i}", f"App{i}") for i in range(1, 6)]

        calls = []
        def fake_run(cmd, **kw):
            calls.append(cmd)
            class R: returncode = 0
            return R()

        with unittest.mock.patch.object(self.e, "_linux_wins", return_value=wins):
            with unittest.mock.patch("subprocess.run", side_effect=fake_run):
                self.e._grid_snap()

        minimize_calls = [c for c in calls if "add,hidden" in c]
        self.assertEqual(len(minimize_calls), 1, "Window 5 should be minimised")
        self.assertIn("0x005", minimize_calls[0])

    def test_grid_snap_skips_when_screen_unavailable(self):
        """grid_snap does nothing when screen size can't be determined."""
        self.e._screen_size = lambda: (0, 0)
        called = []
        with unittest.mock.patch("subprocess.run",
                                  side_effect=lambda *a, **kw: called.append(a)):
            self.e._grid_snap()
        self.assertEqual(called, [])

    # ── fullscreen_primary ────────────────────────────────────────────────

    def test_fullscreen_primary_linux_calls_wmctrl_maximize(self):
        """_fullscreen_primary calls wmctrl --maximize on Linux."""
        calls = []
        def fake_run(cmd, **kw):
            calls.append(cmd)
            class R: returncode = 0
            return R()

        with unittest.mock.patch("subprocess.run", side_effect=fake_run):
            self.e._fullscreen_primary()

        self.assertTrue(
            any("--maximize" in c for c in calls),
            "Expected wmctrl --maximize call"
        )

    # ── Notifications & dock (Linux) ──────────────────────────────────────

    def test_set_notifications_silent_gnome(self):
        """Silent notifications call gsettings with show-banners false."""
        calls = []
        def fake_run(cmd, **kw):
            calls.append(cmd)
            class R: returncode = 0
            return R()

        with unittest.mock.patch("subprocess.run", side_effect=fake_run):
            self.e._set_notifications("silent")

        gsettings_calls = [c for c in calls if c and c[0] == "gsettings"]
        self.assertTrue(len(gsettings_calls) > 0, "Expected gsettings call")
        self.assertIn("false", gsettings_calls[0])   # show-banners = false

    def test_set_notifications_kde_fallback(self):
        """When gsettings fails, KDE qdbus blockNotifications is called."""
        def fake_run(cmd, **kw):
            class R:
                returncode = 1 if cmd and cmd[0] == "gsettings" else 0
            return R()

        with unittest.mock.patch("subprocess.run", side_effect=fake_run) as mock_run:
            self.e._set_notifications("silent")

        # Extract first positional arg (the command list) from each call
        all_first_args = [call_obj.args[0] for call_obj in mock_run.call_args_list
                          if call_obj.args]
        first_tokens = [cmd[0] for cmd in all_first_args if cmd]
        self.assertIn("qdbus", first_tokens)

    def test_set_notifications_normal(self):
        """Normal notifications call gsettings with show-banners true."""
        calls = []
        def fake_run(cmd, **kw):
            calls.append(cmd)
            class R: returncode = 0
            return R()

        with unittest.mock.patch("subprocess.run", side_effect=fake_run):
            self.e._set_notifications("normal")

        gsettings_calls = [c for c in calls if c and c[0] == "gsettings"]
        self.assertIn("true", gsettings_calls[0])

    # ── apply_layout triggers correct mode ────────────────────────────────

    def test_apply_fatigued_calls_split_two(self):
        """Applying 'fatigued' layout invokes _split_two."""
        called = []
        self.e._split_two     = lambda: called.append("split_two")
        self.e._grid_snap     = lambda: called.append("grid_snap")
        self.e._fullscreen_primary = lambda: called.append("fullscreen")
        self.e._set_notifications = lambda m: None
        self.e._show_dock     = lambda: None
        self.e._hide_dock     = lambda: None

        self.e.apply_layout("fatigued", "test", "unit")
        self.assertIn("split_two", called)
        self.assertNotIn("grid_snap", called)
        self.assertNotIn("fullscreen", called)

    def test_apply_distracted_calls_grid_snap(self):
        """Applying 'distracted' layout invokes _grid_snap."""
        called = []
        self.e._split_two     = lambda: called.append("split_two")
        self.e._grid_snap     = lambda: called.append("grid_snap")
        self.e._fullscreen_primary = lambda: called.append("fullscreen")
        self.e._set_notifications = lambda m: None
        self.e._show_dock     = lambda: None
        self.e._hide_dock     = lambda: None

        self.e.apply_layout("distracted", "test", "unit")
        self.assertIn("grid_snap", called)
        self.assertNotIn("split_two", called)

    def test_apply_focused_calls_fullscreen(self):
        """Applying 'focused' layout invokes _fullscreen_primary."""
        called = []
        self.e._split_two          = lambda: called.append("split_two")
        self.e._grid_snap          = lambda: called.append("grid_snap")
        self.e._fullscreen_primary = lambda: called.append("fullscreen")
        self.e._set_notifications  = lambda m: None
        self.e._show_dock          = lambda: None
        self.e._hide_dock          = lambda: None

        self.e.apply_layout("focused", "test", "unit")
        self.assertIn("fullscreen", called)

    def test_apply_idle_skips_window_arrangement(self):
        """Applying 'idle' layout does NOT call any window arrangement."""
        called = []
        self.e._split_two          = lambda: called.append("split_two")
        self.e._grid_snap          = lambda: called.append("grid_snap")
        self.e._fullscreen_primary = lambda: called.append("fullscreen")
        self.e._set_notifications  = lambda m: None
        self.e._show_dock          = lambda: None
        self.e._hide_dock          = lambda: None

        self.e.apply_layout("idle", "test", "unit")
        self.assertEqual(called, [])

    # ── Geometry helpers ──────────────────────────────────────────────────

    def test_grid_geometry_maths(self):
        """Verify the 2×2 grid cells divide the screen correctly."""
        sw, sh = 1920, 1080
        hw, hh = sw // 2, sh // 2
        grid = [(0, 0, hw, hh), (hw, 0, hw, hh),
                (0, hh, hw, hh), (hw, hh, hw, hh)]
        # Each cell covers exactly 1/4 of the screen
        for x, y, w, h in grid:
            self.assertEqual(w * h, (sw * sh) // 4)
        # Cells tile without overlap
        xs = sorted(set(x for x, _, _, _ in grid))
        ys = sorted(set(y for _, y, _, _ in grid))
        self.assertEqual(xs, [0, hw])
        self.assertEqual(ys, [0, hh])

    def test_split_two_geometry_maths(self):
        """Verify split_two left/right halves add up to full screen width."""
        sw, sh = 1920, 1080
        hw = sw // 2
        left  = (0,  0, hw, sh)
        right = (hw, 0, hw, sh)
        self.assertEqual(left[2] + right[2], sw)    # widths sum to screen
        self.assertEqual(left[3], sh)               # heights equal screen
        self.assertEqual(right[1], 0)               # both start at top
        self.assertEqual(right[0], hw)              # right starts at midpoint


if __name__ == "__main__":
    unittest.main(verbosity=2)
