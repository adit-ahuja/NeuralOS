#!/usr/bin/env python3
"""
start.py — NeuralOS Unified Launcher
Starts both the Cognitive Engine (Person 1, port 8765)
and the OS Layer (Person 2, ports 7700+7701) in one command.

Usage:
  python start.py                 # full system
  python start.py --no-webcam     # skip webcam (use typing only)
  python start.py --no-tracker    # skip OS-level window tracking
  python start.py --os-only       # OS layer only (no cognitive engine)
  python start.py --ce-only       # cognitive engine only
  python start.py --dev           # development mode: verbose logs
"""

import os, sys, time, argparse, subprocess, threading, signal, logging

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s — %(message)s",
)
logger = logging.getLogger("neuralOS.launcher")

BANNER = """
╔══════════════════════════════════════════════════╗
║           NeuralOS  —  Full System               ║
║                                                  ║
║  Cognitive Engine   →  http://localhost:8765     ║
║  OS Layer SDK       →  http://localhost:7700     ║
║  Overlay UI         →  http://localhost:7701     ║
╚══════════════════════════════════════════════════╝
"""

processes = []


def run_cognitive_engine(args):
    """Start Person 1's cognitive engine in-process (same Python interpreter)."""
    ce_dir = os.path.join(ROOT, "cognitive_engine")
    sys.path.insert(0, ce_dir)

    # Patch WEBCAM_FPS to 0 if --no-webcam
    if args.no_webcam:
        import cognitive_engine.config as ce_cfg
        ce_cfg.WEBCAM_FPS = 0

    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "ce_main", os.path.join(ce_dir, "main.py")
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.start()


def run_os_layer(args):
    """Start Person 2's OS layer in-process."""
    os_dir = os.path.join(ROOT, "os_layer")
    sys.path.insert(0, os_dir)

    # Inject args for os_layer argparse to pick up
    sys.argv = ["os_layer/main.py"]
    if args.no_tracker: sys.argv.append("--no-tracker")
    if args.os_only:    sys.argv.append("--no-p1")

    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "os_main", os.path.join(os_dir, "main.py")
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)


def main():
    parser = argparse.ArgumentParser(description="NeuralOS Unified Launcher")
    parser.add_argument("--no-webcam",  action="store_true", help="Disable webcam analysis")
    parser.add_argument("--no-tracker", action="store_true", help="Disable OS window tracking")
    parser.add_argument("--os-only",    action="store_true", help="Start OS layer only")
    parser.add_argument("--ce-only",    action="store_true", help="Start cognitive engine only")
    parser.add_argument("--dev",        action="store_true", help="Verbose logging")
    args = parser.parse_args()

    if args.dev:
        logging.getLogger().setLevel(logging.DEBUG)

    print(BANNER)

    threads = []

    if not args.os_only:
        logger.info("Starting Cognitive Engine on port 8765…")
        t_ce = threading.Thread(
            target=run_cognitive_engine, args=(args,),
            daemon=True, name="cognitive_engine"
        )
        t_ce.start()
        threads.append(t_ce)
        time.sleep(2)   # give CE time to bind port before OS layer polls it

    if not args.ce_only:
        logger.info("Starting OS Layer on ports 7700/7701…")
        t_os = threading.Thread(
            target=run_os_layer, args=(args,),
            daemon=True, name="os_layer"
        )
        t_os.start()
        threads.append(t_os)

    logger.info("NeuralOS is live. Open http://localhost:7701 in your browser.")
    logger.info("Press Ctrl+C to stop.")

    def _shutdown(sig, frame):
        logger.info("Shutting down NeuralOS…")
        sys.exit(0)

    signal.signal(signal.SIGINT,  _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    try:
        while True:
            time.sleep(1)
            if not any(t.is_alive() for t in threads):
                logger.error("All threads died unexpectedly. Exiting.")
                sys.exit(1)
    except SystemExit:
        pass


if __name__ == "__main__":
    main()
