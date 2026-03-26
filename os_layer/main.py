"""os_layer/main.py — NeuralOS OS Layer. Run via: python start.py"""
import os,sys,time,logging,argparse,threading
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0,ROOT); sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
os.makedirs(os.path.expanduser("~/.neuralOS"),exist_ok=True)
logging.basicConfig(level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s — %(message)s",
    handlers=[logging.StreamHandler(),
              logging.FileHandler(os.path.expanduser("~/.neuralOS/os_layer.log"))])
logger=logging.getLogger("neuralOS.os_layer")

parser=argparse.ArgumentParser()
parser.add_argument("--no-tracker",action="store_true")
parser.add_argument("--no-p1",action="store_true")
parser.add_argument("--sdk-only",action="store_true")
parser.add_argument("--sdk-port",type=int,default=7700)
parser.add_argument("--overlay-port",type=int,default=7701)
args=parser.parse_args()

from core.database import init_db; init_db()
from core.activity_tracker import ActivityTracker
from core.data_pipeline import DataPipeline
from core.privacy_vault import PrivacyVault
from workspace.layout_engine import LayoutEngine
from workspace.layout_predictor import LayoutPredictor
from workspace.project_memory import ProjectMemory
from knowledge.graph_builder import KnowledgeGraphBuilder
from knowledge.insight_generator import InsightGenerator
from sdk.cognitive_bridge import CognitiveBridge
from sdk.context_protocol import ContextProtocol
from sdk.person1_bridge import Person1Bridge
import sdk.api_server as api_server
import ui.overlay_server as overlay_server
from ui.session_replay import SessionReplay

logger.info("=== NeuralOS OS Layer booting ===")
vault=PrivacyVault(); vault.purge_old()
pipeline=DataPipeline(); project_memory=ProjectMemory()
layout_engine=LayoutEngine(project_memory); layout_predictor=LayoutPredictor(layout_engine)
graph_builder=KnowledgeGraphBuilder(); insight_gen=InsightGenerator(graph_builder)
cognitive_bridge=CognitiveBridge(layout_engine); context_protocol=ContextProtocol(pipeline)
session_replay=SessionReplay(insight_gen)
p1_bridge=None if args.no_p1 else Person1Bridge(cognitive_bridge=cognitive_bridge,data_pipeline=pipeline)

cognitive_bridge.on_state_change(lambda s: overlay_server.push_event("cognitive_state",s))
orig=layout_engine.apply_layout
def _patched(state,trigger="manual",reason=""):
    orig(state,trigger,reason); overlay_server.push_event("layout_change",{"layout":state,"trigger":trigger,"reason":reason})
layout_engine.apply_layout=_patched

api_server.inject(pipeline,graph_builder,insight_gen,layout_engine,layout_predictor,vault,context_protocol,cognitive_bridge,p1_bridge=p1_bridge)
overlay_server.inject(cognitive_bridge,layout_engine,layout_predictor,vault,graph_builder,insight_gen,session_replay,p1_bridge=p1_bridge)

if not args.sdk_only:
    if not args.no_tracker: ActivityTracker().start()
    pipeline.start(); graph_builder.load(); graph_builder.start(); layout_predictor.start()
    if p1_bridge: p1_bridge.start(); logger.info("Person1Bridge → http://127.0.0.1:8765")
    else: logger.info("Running without cognitive engine (--no-p1)")

threading.Thread(target=lambda:api_server.run(),daemon=True).start()
threading.Thread(target=lambda:overlay_server.run(port=args.overlay_port),daemon=True).start()
logger.info("SDK → http://127.0.0.1:%d | Overlay → http://127.0.0.1:%d",args.sdk_port,args.overlay_port)
try:
    while True: time.sleep(1)
except KeyboardInterrupt: logger.info("OS Layer shutting down.")
