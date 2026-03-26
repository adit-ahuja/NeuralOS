"""mental_state/webcam_analyzer.py — Facial cues → focus score. Frames never stored."""
import os, sys, time, threading
from dataclasses import dataclass
from typing import Optional
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ce_config import WEBCAM_INDEX, WEBCAM_FPS

try:
    import cv2
    import mediapipe as mp
    # Newer mediapipe (>= 0.10.x) moved face_mesh out of .solutions
    # Verify the exact API we need is actually present
    _ = mp.solutions.face_mesh
    MEDIAPIPE_AVAILABLE = True
except (ImportError, AttributeError):
    MEDIAPIPE_AVAILABLE = False

@dataclass
class FaceState:
    timestamp:float=0.0; blink_rate:float=0.0
    gaze_stability:float=1.0; head_stillness:float=1.0
    mouth_tension:float=0.0; eye_openness:float=1.0
    microsleep_detected:bool=False; focus_score:float=0.5; confidence:float=0.0

class WebcamAnalyzer:
    L_TOP=159;L_BOT=145;L_LEFT=33;L_RIGHT=133
    R_TOP=386;R_BOT=374;R_LEFT=362;R_RIGHT=263
    EAR_THRESH=0.21

    def __init__(self):
        self.running=False; self.current_state=FaceState()
        self._lock=threading.Lock()
        self._blink_ts=[]; self._eye_closed_since=None
        self._gaze_hist=[]; self._head_hist=[]
        if not MEDIAPIPE_AVAILABLE: print("[WebcamAnalyzer] mediapipe not installed — simulation mode")

    def start(self):
        self.running=True
        threading.Thread(target=self._run,daemon=True).start()
        print("[WebcamAnalyzer] Started")

    def stop(self): self.running=False

    def get_state(self) -> FaceState:
        with self._lock: return self.current_state

    def get_focus_score(self) -> float: return self.get_state().focus_score

    def _run(self):
        if not MEDIAPIPE_AVAILABLE:
            self._simulate()
            return
        try:
            cap = cv2.VideoCapture(WEBCAM_INDEX)
            if not cap.isOpened():
                self._simulate()
                return
            mp_fm = mp.solutions.face_mesh
            interval = 1.0 / WEBCAM_FPS
            with mp_fm.FaceMesh(max_num_faces=1, refine_landmarks=True,
                    min_detection_confidence=0.5, min_tracking_confidence=0.5) as fm:
                while self.running:
                    t0 = time.time()
                    ret, frame = cap.read()
                    if not ret:
                        time.sleep(0.5)
                        continue
                    s = self._extract(fm.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)), frame.shape)
                    with self._lock:
                        self.current_state = s
                    sl = interval - (time.time() - t0)
                    if sl > 0:
                        time.sleep(sl)
            cap.release()
        except Exception:
            # Any runtime failure (missing camera, mediapipe API mismatch, etc.)
            # → fall back to simulation so the rest of the system keeps running
            self._simulate()

    def _simulate(self):
        t=0
        while self.running:
            t+=0.2; focus=float(np.clip(0.65+0.1*np.sin(t/30)+np.random.normal(0,0.05),0.1,1.0))
            with self._lock:
                self.current_state=FaceState(timestamp=time.time(),
                    blink_rate=15+np.random.normal(0,3),gaze_stability=focus,
                    head_stillness=focus*0.9+0.1,mouth_tension=max(0,1-focus-0.2),
                    eye_openness=focus*0.7+0.3,focus_score=focus,confidence=0.7)
            time.sleep(1.0/WEBCAM_FPS)

    def _extract(self, results, shape):
        ts=time.time()
        if not results.multi_face_landmarks: return FaceState(timestamp=ts,confidence=0.0,focus_score=0.5)
        lm=results.multi_face_landmarks[0].landmark; h,w=shape[:2]
        def p(i): l=lm[i]; return np.array([l.x*w,l.y*h,l.z])
        ear=(self._ear(p(self.L_TOP),p(self.L_BOT),p(self.L_LEFT),p(self.L_RIGHT))+
             self._ear(p(self.R_TOP),p(self.R_BOT),p(self.R_LEFT),p(self.R_RIGHT)))/2
        is_blink=ear<self.EAR_THRESH
        if is_blink:
            if self._eye_closed_since is None: self._eye_closed_since=ts
        else:
            if self._eye_closed_since:
                if ts-self._eye_closed_since>0.1: self._blink_ts.append(ts)
                self._eye_closed_since=None
        self._blink_ts=[t for t in self._blink_ts if ts-t<60]
        ms=self._eye_closed_since is not None and ts-self._eye_closed_since>0.5
        eo=float(np.clip(ear/0.35,0,1))
        nose=p(1)
        self._gaze_hist.append(nose[:2])
        if len(self._gaze_hist)>30: self._gaze_hist.pop(0)
        self._head_hist.append(nose)
        if len(self._head_hist)>30: self._head_hist.pop(0)
        gs=self._stab(self._gaze_hist); hs=self._stab(self._head_hist)
        upper=np.array([lm[13].x*w,lm[13].y*h]); lower=np.array([lm[14].x*w,lm[14].y*h])
        mt=float(np.clip(1-np.linalg.norm(upper-lower)/20,0,1))
        sc=self._score(len(self._blink_ts),gs,hs,mt,eo,ms)
        return FaceState(timestamp=ts,blink_rate=len(self._blink_ts),gaze_stability=gs,
            head_stillness=hs,mouth_tension=mt,eye_openness=eo,
            microsleep_detected=ms,focus_score=sc,confidence=0.9)

    def _ear(self,top,bot,left,right):
        v=np.linalg.norm(top[:2]-bot[:2]); ho=np.linalg.norm(left[:2]-right[:2])
        return v/ho if ho>0 else 0
    def _stab(self,hist):
        if len(hist)<3: return 1.0
        return float(np.clip(1-np.mean(np.var(np.array(hist),axis=0))/200,0,1))
    def _score(self,br,gs,hs,mt,eo,ms):
        bs=float(np.clip(1-abs(br-15)/30,0,1))
        s=0.30*gs+0.20*hs+0.20*eo+0.15*bs+0.15*(1-mt)
        return float(np.clip(s*0.5 if ms else s,0,1))
