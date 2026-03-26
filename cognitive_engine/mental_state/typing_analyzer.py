"""mental_state/typing_analyzer.py — Keystroke dynamics → cognitive load."""
import os, sys, time, threading
from collections import deque
from dataclasses import dataclass
from typing import Optional
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ce_config import TYPING_WINDOW_SECONDS, TYPING_SAMPLE_RATE

try:
    from pynput import keyboard; PYNPUT_AVAILABLE=True
except ImportError:
    PYNPUT_AVAILABLE=False

@dataclass
class TypingState:
    timestamp:float=0.0; wpm:float=0.0; error_rate:float=0.0
    inter_key_interval_ms:float=0.0; iki_variance:float=0.0
    burst_rate:float=0.0; pause_count:int=0
    cognitive_load:float=0.5; is_idle:bool=False

class TypingAnalyzer:
    PAUSE_THRESHOLD_SEC=2.0; BURST_GAP=0.5

    def __init__(self):
        self.running=False; self._lock=threading.Lock()
        self.current_state=TypingState(timestamp=time.time())
        self._key_times:deque=deque(); self._backspace_times:deque=deque()
        self._iki_buffer:deque=deque(maxlen=100)
        self._last_key_time:Optional[float]=None
        self._pause_count=0; self._in_pause=False

    def start(self):
        self.running=True
        target=self._run_listener if PYNPUT_AVAILABLE else self._run_simulated
        if not PYNPUT_AVAILABLE: print("[TypingAnalyzer] pynput not available — simulation mode")
        threading.Thread(target=target,daemon=True).start()
        threading.Thread(target=self._compute_loop,daemon=True).start()
        print("[TypingAnalyzer] Started")

    def stop(self): self.running=False

    def get_state(self) -> TypingState:
        with self._lock: return self.current_state

    def get_cognitive_load(self) -> float: return self.get_state().cognitive_load

    def _run_listener(self):
        def on_press(key):
            if not self.running: return False
            self._record(time.time(), key==keyboard.Key.backspace)
        with keyboard.Listener(on_press=on_press) as l: l.join()

    def _run_simulated(self):
        import random
        while self.running:
            self._record(time.time(), random.random()<0.05)
            time.sleep(max(0.05, 0.2+random.gauss(0,0.03)))

    def _record(self, ts, is_bs):
        cutoff=ts-TYPING_WINDOW_SECONDS
        self._key_times.append(ts)
        while self._key_times and self._key_times[0]<cutoff: self._key_times.popleft()
        if is_bs:
            self._backspace_times.append(ts)
            while self._backspace_times and self._backspace_times[0]<cutoff: self._backspace_times.popleft()
        if self._last_key_time:
            iki=(ts-self._last_key_time)*1000
            if iki<5000: self._iki_buffer.append(iki)
            gap=ts-self._last_key_time
            if gap>self.PAUSE_THRESHOLD_SEC:
                if not self._in_pause: self._pause_count+=1; self._in_pause=True
            else: self._in_pause=False
        self._last_key_time=ts

    def _compute_loop(self):
        while self.running:
            s=self._compute()
            with self._lock: self.current_state=s
            time.sleep(TYPING_SAMPLE_RATE/1000)

    def _compute(self) -> TypingState:
        ts=time.time(); kc=len(self._key_times)
        wpm=(kc/5)/(TYPING_WINDOW_SECONDS/60) if kc>0 else 0
        err=len(self._backspace_times)/max(kc,1)
        ikis=list(self._iki_buffer)
        avg_iki=float(np.mean(ikis)) if len(ikis)>=3 else 200.0
        iki_var=float(np.var(ikis)) if len(ikis)>=3 else 0.0
        is_idle=self._last_key_time is None or ts-self._last_key_time>30
        load=self._load(wpm,err,avg_iki,iki_var,self._pause_count,is_idle)
        return TypingState(timestamp=ts,wpm=round(wpm,1),error_rate=round(err,3),
            inter_key_interval_ms=round(avg_iki,1),iki_variance=round(iki_var,1),
            burst_rate=self._burst_rate(),pause_count=self._pause_count,
            cognitive_load=round(load,3),is_idle=is_idle)

    def _burst_rate(self):
        if len(self._key_times)<2: return 0.0
        times=list(self._key_times); bursts=0; in_burst=False
        for i in range(1,len(times)):
            if times[i]-times[i-1]<self.BURST_GAP:
                if not in_burst: bursts+=1; in_burst=True
            else: in_burst=False
        return bursts/(TYPING_WINDOW_SECONDS/60)

    def _compute_burst_rate(self): return self._burst_rate()

    def _load(self, wpm, err, avg_iki, iki_var, pauses, is_idle):
        if is_idle: return 0.3
        wpm_s=float(np.clip(1-abs(wpm-60)/100,0,1))
        err_s=float(np.clip(err*5,0,1))
        var_s=float(np.clip(iki_var/10000,0,1))
        pau_s=float(np.clip(pauses/10,0,1))
        return float(np.clip(0.30*err_s+0.25*var_s+0.25*pau_s+0.20*(1-wpm_s),0,1))
