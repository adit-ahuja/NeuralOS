"""
knowledge/graph_builder.py
Second brain knowledge graph — builds, queries, generates insights.
Nodes: concepts/apps/files  Edges: co-occurrence + transitions
"""
import os,sys,re,json,time,logging,pickle,threading,collections
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
from config import (GRAPH_PATH,GRAPH_REBUILD_INTERVAL,MIN_EDGE_WEIGHT,
                    MAX_GRAPH_NODES,NLP_MIN_WORD_LEN,STOPWORDS)
from core.database import fetch_all,execute,executemany
logger=logging.getLogger("neuralOS.graph")
try:
    import networkx as nx; HAS_NX=True
except ImportError:
    logger.warning("networkx missing"); HAS_NX=False

class KnowledgeGraphBuilder:
    def __init__(self):
        self._G=nx.DiGraph() if HAS_NX else None
        self._lock=threading.Lock(); self._last_build=0.0

    def start(self):
        threading.Thread(target=self._loop,daemon=True,name="graph").start()

    def _loop(self):
        while True: self.rebuild(); time.sleep(GRAPH_REBUILD_INTERVAL)

    def rebuild(self):
        if not HAS_NX: return
        rows=fetch_all("SELECT ts,app_name,window_title,file_path,extra_json FROM activity_events ORDER BY ts DESC LIMIT 5000")
        G=nx.DiGraph(); prev=[]
        for r in rows:
            concepts=self._extract(r)
            for c in concepts:
                if c not in G: G.add_node(c,freq=0,last_seen=r["ts"],first_seen=r["ts"])
                G.nodes[c]["freq"]+=1; G.nodes[c]["last_seen"]=max(G.nodes[c]["last_seen"],r["ts"])
            for i,a in enumerate(concepts):
                for b in concepts[i+1:]:
                    if a!=b:
                        if G.has_edge(a,b): G[a][b]["weight"]+=1
                        else: G.add_edge(a,b,weight=1)
            for p in prev[-3:]:
                for c in concepts:
                    if p!=c:
                        if G.has_edge(p,c): G[p][c]["weight"]+=1
                        else: G.add_edge(p,c,weight=1,edge_type="transition")
            prev=concepts
        weak=[(u,v) for u,v,d in G.edges(data=True) if d.get("weight",1)<MIN_EDGE_WEIGHT]
        G.remove_edges_from(weak)
        if len(G.nodes)>MAX_GRAPH_NODES:
            keep={n for n,_ in sorted(G.nodes(data=True),key=lambda x:x[1].get("freq",0),reverse=True)[:MAX_GRAPH_NODES]}
            G.remove_nodes_from([n for n in G.nodes if n not in keep])
        with self._lock: self._G=G
        self._last_build=time.time()
        self._sync_db(G); self._save()
        logger.info("Graph: %d nodes %d edges",len(G.nodes),len(G.edges))

    # ── Context recall ─────────────────────────────────────────────────────
    def get_file_context(self,file_path):
        node=self._norm(os.path.basename(file_path))
        if not HAS_NX or not self._G or node not in self._G: return {"file":file_path,"related":[]}
        nbrs=sorted(self._G.neighbors(node),key=lambda n:self._G[node][n].get("weight",1),reverse=True)[:10]
        return {"file":file_path,"related_nodes":nbrs,"hint":f"Topics near '{node}' in your second brain."}

    # ── Summary ────────────────────────────────────────────────────────────
    def generate_summary(self,days=7):
        cutoff=time.time()-days*86400
        rows=fetch_all("SELECT window_title,app_name,file_path FROM activity_events WHERE ts>? LIMIT 3000",(cutoff,))
        freq=collections.Counter()
        for r in rows:
            for c in self._extract(r): freq[c]+=1
        top=freq.most_common(20)
        return {"period_days":days,"top_topics":[{"topic":t,"count":c} for t,c in top],
                "text":"In the last {} days you focused on: {}.".format(days,", ".join(t for t,_ in top[:5]))}

    # ── Gap detection ──────────────────────────────────────────────────────
    def detect_gaps(self):
        if not HAS_NX or not self._G: return []
        gaps=[]
        for node,data in self._G.nodes(data=True):
            if data.get("freq",0)>5:
                file_nbrs=[n for n in self._G.successors(node) if "." in n or "/" in n]
                if not file_nbrs:
                    gaps.append({"topic":node,"count":data["freq"],"insight":f"Researched '{node}' {data['freq']}x but no saved output found."})
        return gaps[:10]

    # ── Export for UI ──────────────────────────────────────────────────────
    def to_dict(self,max_nodes=200):
        if not HAS_NX or not self._G: return {"nodes":[],"edges":[]}
        top=sorted(self._G.nodes(data=True),key=lambda x:x[1].get("freq",0),reverse=True)[:max_nodes]
        ns={n for n,_ in top}
        return {"nodes":[{"id":n,"freq":d.get("freq",0),"last_seen":d.get("last_seen")} for n,d in top],
                "edges":[{"source":u,"target":v,"weight":d.get("weight",1)} for u,v,d in self._G.edges(data=True) if u in ns and v in ns]}

    def query(self,keyword,depth=2):
        if not HAS_NX or not self._G: return {"nodes":[],"edges":[]}
        kw=self._norm(keyword)
        if kw not in self._G: return {"nodes":[],"edges":[]}
        sub={kw}; frontier={kw}
        for _ in range(depth):
            nxt=set()
            for n in frontier: nxt.update(self._G.neighbors(n)); nxt.update(self._G.predecessors(n))
            sub.update(nxt); frontier=nxt
        sg=self._G.subgraph(sub)
        return {"nodes":[{"id":n,"freq":sg.nodes[n].get("freq",0)} for n in sg.nodes],
                "edges":[{"source":u,"target":v,"weight":d.get("weight",1)} for u,v,d in sg.edges(data=True)],"center":kw}

    # ── Helpers ─────────────────────────────────────────────────────────────
    def _extract(self,row):
        r2=dict(row) if not isinstance(row,dict) else row
        text=" ".join(filter(None,[r2.get("window_title"),r2.get("app_name"),r2.get("file_path"),self._unpack(r2.get("extra_json"))]))
        return [self._norm(t) for t in re.findall(r"[a-zA-Z][a-zA-Z0-9_-]*",text.lower()) if len(t)>=NLP_MIN_WORD_LEN and t not in STOPWORDS]

    @staticmethod
    def _unpack(ej):
        if not ej: return ""
        try: return json.loads(ej).get("snippet","")
        except: return ""

    @staticmethod
    def _norm(s): return re.sub(r"[_\-]+"," ",s.lower().strip())

    def _sync_db(self,G):
        execute("DELETE FROM graph_nodes")
        executemany("INSERT OR REPLACE INTO graph_nodes(node_id,label,node_type,frequency,last_seen,first_seen) VALUES(?,?,?,?,?,?)",
                    [(n,n,"concept",d.get("freq",0),d.get("last_seen",0),d.get("first_seen",0)) for n,d in G.nodes(data=True)])

    def _save(self):
        with self._lock:
            with open(GRAPH_PATH,"wb") as f: pickle.dump(self._G,f)

    def load(self):
        if not HAS_NX or not os.path.exists(GRAPH_PATH): return
        try:
            with open(GRAPH_PATH,"rb") as f: self._G=pickle.load(f)
        except Exception as e: logger.warning("graph load: %s",e)
