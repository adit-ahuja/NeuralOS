import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
"""predictor/next_action.py — Predict next app/file/tool."""
import time
from dataclasses import dataclass
from datetime import datetime
from typing import List, Dict, Optional
import sys; from ce_config import PREDICTION_TOPK, PREDICTION_CONFIDENCE_MIN

@dataclass
class Prediction:
    type:str; target:str; confidence:float; reason:str; icon:str="🔮"

CONTEXT_RULES=[
    {"if_app":"gmail","suggest":"google calendar","reason":"Checking email often leads to calendar","confidence":0.65},
    {"if_app":"slack","suggest":"vs code","reason":"After Slack, developers return to code","confidence":0.70},
    {"if_app":"notion","suggest":"vs code","reason":"Note-taking often precedes coding","confidence":0.55},
    {"if_app":"figma","suggest":"vs code","reason":"Design → implementation flow","confidence":0.60},
    {"if_app":"terminal","suggest":"vs code","reason":"Terminal and editor commonly paired","confidence":0.80},
    {"if_app":"vs code","suggest":"terminal","reason":"Running code after editing","confidence":0.75},
    {"if_app":"browser","suggest":"notion","reason":"Research → note-taking","confidence":0.50},
    {"if_app":"zoom","suggest":"notion","reason":"Meeting → notes","confidence":0.72},
    {"if_app":"zoom","suggest":"google calendar","reason":"Checking schedule after call","confidence":0.60},
    {"if_app":"spotify","suggest":"vs code","reason":"Music → focus work pattern","confidence":0.65},
]

class NextActionPredictor:
    def __init__(self, cognitive_model=None, pattern_learner=None):
        self.cognitive_model=cognitive_model; self.pattern_learner=pattern_learner
        self._recent:List[Prediction]=[]

    def predict(self, current_app="", context=None):
        preds:List[Prediction]=[]
        if self.cognitive_model:
            for p in self.cognitive_model.predict_next_app():
                if p["confidence"]>=PREDICTION_CONFIDENCE_MIN:
                    preds.append(Prediction("app",p["app"],p["confidence"],
                        f"Your personal model predicts {p['app']} next","🤖"))
        preds.extend(self._context_rules(current_app))
        if self.pattern_learner:
            preds.extend(self._routine_preds(context))
        if self.cognitive_model:
            for cp in self.cognitive_model.get_workflow_suggestions(current_app,top_k=3):
                if not any(p.target==cp["app"] for p in preds):
                    preds.append(Prediction("app",cp["app"],cp["probability"]*0.8,
                        f"You often open {cp['app']} after {current_app}","🔗"))
        seen:Dict[str,Prediction]={}
        for p in preds:
            k=p.target.lower()
            if k not in seen or p.confidence>seen[k].confidence: seen[k]=p
        result=sorted(seen.values(),key=lambda p:p.confidence,reverse=True)[:PREDICTION_TOPK]
        self._recent=result; return result

    def _context_rules(self,app):
        al=app.lower()
        return [Prediction("app",r["suggest"],r["confidence"],r["reason"],"💡")
                for r in CONTEXT_RULES if r["if_app"] in al]

    def _routine_preds(self,context):
        if not context or not self.pattern_learner: return []
        hour=context.get("hour",datetime.now().hour); wd=context.get("weekday",datetime.now().weekday())
        return [Prediction("app",r["primary_app"],r["confidence"]*0.9,"Time-of-day routine","📅")
                for r in self.pattern_learner.detect_routines()
                if r["weekday"]==wd and r["hour"]==hour]

    def get_recent(self):
        return [{"type":p.type,"target":p.target,"confidence":p.confidence,"reason":p.reason,"icon":p.icon}
                for p in self._recent]
