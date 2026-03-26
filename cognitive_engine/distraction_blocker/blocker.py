"""distraction_blocker/blocker.py — AI-driven distraction blocking."""
import os, sys, time, threading, json, random
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Set
# Use CE-local config (avoids collision with os_layer config)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ce_config import COGNITIVE_LOAD_THRESHOLD, DATA_DIR
from pathlib import Path

DISTRACTION_APPS = {
    "twitter":"social","x.com":"social","instagram":"social","facebook":"social",
    "reddit":"social","tiktok":"social","youtube":"video","netflix":"video",
    "twitch":"video","discord":"messaging","whatsapp":"messaging","telegram":"messaging",
    "slack":"messaging","spotify":"music","news":"news","hacker news":"news",
}
ALWAYS_ALLOW = {
    "terminal","vs code","vscode","pycharm","intellij","xcode","vim","emacs",
    "notion","obsidian","figma","zoom","google meet","calendar",
}

@dataclass
class BlockEvent:
    ts:float; app:str; category:str; reason:str; cognitive_load:float; was_overridden:bool=False

@dataclass
class BlockerState:
    is_active:bool=False; current_load:float=0.0
    blocked_apps:List[str]=field(default_factory=list)
    block_reason:str=""; session_blocks:int=0

class DistractionBlocker:
    MODES=["gentle","moderate","strict"]
    SUGGESTIONS=[
        "You've been focused — take a proper 5-min break instead.",
        "Finish your current task before checking this.",
        "Your brain is in flow. Don't break it!",
        "Schedule social media for after your focus block.",
    ]
    def __init__(self):
        self.state=BlockerState(); self._lock=threading.Lock()
        self._block_log:List[BlockEvent]=[]; self.mode="moderate"
        self._flow_start:Optional[float]=None; self._flow_app:Optional[str]=None
        self._user_blocked:Set[str]=set(); self._user_whitelist:Set[str]=set()
        self._load_rules()

    def evaluate(self, app_switching_to, cognitive_load, focus_score, current_app=""):
        with self._lock:
            self.state.current_load=cognitive_load
            if any(w in app_switching_to.lower() for w in ALWAYS_ALLOW):
                return self._allow(f"{app_switching_to} is a work tool")
            if app_switching_to.lower() in self._user_blocked:
                return self._block(app_switching_to,cognitive_load,"User-blocked",mode="strict")
            if app_switching_to.lower() in self._user_whitelist:
                return self._allow("User whitelisted")
            if not self._in_flow(focus_score):
                return self._allow("Not in a focus session")
            cat=self._cat(app_switching_to)
            if cat is None: return self._allow("Not a known distraction")
            if cognitive_load>COGNITIVE_LOAD_THRESHOLD and focus_score>0.7:
                return self._block(app_switching_to,cognitive_load,
                    f"Deep focus ({focus_score:.0%} focus)",mode="strict")
            elif focus_score>0.5:
                return self._block(app_switching_to,cognitive_load,
                    f"Focus session active",mode="moderate")
            return self._block(app_switching_to,cognitive_load,
                f"{app_switching_to} is a {cat} distraction",mode="gentle")

    def update_flow_state(self, focus_score, current_app):
        with self._lock:
            if focus_score>0.65:
                if self._flow_start is None: self._flow_start=time.time(); self._flow_app=current_app
            elif focus_score<0.4: self._flow_start=None; self._flow_app=None

    def get_state(self): return self.state
    def add_user_block(self,app): self._user_blocked.add(app.lower()); self._save_rules()
    def add_user_whitelist(self,app): self._user_whitelist.add(app.lower()); self._save_rules()
    def set_mode(self,mode): assert mode in self.MODES; self.mode=mode

    def get_block_log(self,last_n=20):
        return [{"time":e.ts,"app":e.app,"reason":e.reason,"load":e.cognitive_load,"overridden":e.was_overridden}
                for e in self._block_log[-last_n:]]

    def get_stats(self):
        ov=sum(1 for e in self._block_log if e.was_overridden)
        return {"total_blocks":len(self._block_log),"session_blocks":self.state.session_blocks,
                "overrides":ov,"override_rate":ov/max(len(self._block_log),1),
                "flow_duration_min":(time.time()-self._flow_start)/60 if self._flow_start else 0,
                "current_mode":self.mode}

    def _in_flow(self,fs):
        if self._flow_start is None: return fs>0.65
        return (time.time()-self._flow_start)>=300 or fs>0.75

    def _cat(self,app):
        al=app.lower()
        for p,c in DISTRACTION_APPS.items():
            if p in al: return c
        return None

    def _block(self,app,load,reason,mode=None):
        mode=mode or self.mode; wait={"gentle":0,"moderate":10,"strict":30}[mode]
        self._block_log.append(BlockEvent(ts=time.time(),app=app,
            category=self._cat(app) or "unknown",reason=reason,cognitive_load=load))
        self.state.session_blocks+=1; self.state.is_active=True; self.state.block_reason=reason
        if app not in self.state.blocked_apps: self.state.blocked_apps.append(app)
        return {"block":True,"reason":reason,"mode":mode,"override_wait_sec":wait,
                "suggestion":random.choice(self.SUGGESTIONS)}

    def _allow(self,reason):
        return {"block":False,"reason":reason,"mode":"none","override_wait_sec":0,"suggestion":""}

    def _save_rules(self):
        p=Path(DATA_DIR)/"blocker_rules.json"; p.parent.mkdir(parents=True,exist_ok=True)
        with open(p,"w") as f: json.dump({"blocked":list(self._user_blocked),"whitelisted":list(self._user_whitelist)},f)

    def _load_rules(self):
        p=Path(DATA_DIR)/"blocker_rules.json"
        if p.exists():
            d=json.load(open(p))
            self._user_blocked=set(d.get("blocked",[])); self._user_whitelist=set(d.get("whitelisted",[]))
