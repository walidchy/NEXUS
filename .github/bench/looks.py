"""Every moment in which a detector is not sure: how sure it is, and what the hearing writes of it, plainly and when it expects the name.
python looks.py HEADS OUT.json DATA what ...     what: a folder below DATA, or said:quiet, said:noisy"""
import sys, json, numpy as np; sys.path.insert(0,"scripts/wake"); sys.path.insert(0,"backend")
from collections import deque
from pathlib import Path
from multiprocessing import Pool
from apart import Said
from hear import Room, recording
import sherpa_onnx
from nexus.infrastructure.sound import RATE, BLOCK
from nexus.voice import assistant
from nexus.voice.wake import Ears, Head, Listener
PHRASES=("hey_jarvis","wake_up_jarvis","fi9_jarvis"); LOW=0.1; F=Path("models/ears/parakeet"); HOT="▁J ar vis"
def make(method,score): return sherpa_onnx.OfflineRecognizer.from_transducer(encoder=str(F/"encoder.int8.onnx"),decoder=str(F/"decoder.int8.onnx"),joiner=str(F/"joiner.int8.onnx"),tokens=str(F/"tokens.txt"),num_threads=1,model_type="nemo_transducer",decoding_method=method,hotwords_file="",hotwords_score=score,modeling_unit="",max_active_paths=4)
def begin(heads,data,said):
    global L,S,N,D; D=Path(data); known=[Head.load(Path(heads)/n) for n in ("wake.npz","fi9.npz")]; sure=assistant.levels(known,PHRASES)
    L=Listener(Ears(),known,sure,dict.fromkeys(sure,LOW)); S=Said(*map(Path,said)) if said else None; N=None
def follow(sound,rested=True):
    global P
    if rested: L.forget(); P=deque(maxlen=assistant._PAST)
    out=[]
    for b in range(0,len(sound)-BLOCK+1,BLOCK):
        block=sound[b:b+BLOCK]; P.append(block); h=L.hear(block)
        if h: out.append(((b+BLOCK)/RATE,h.phrase,float(h.score),h.sure,np.concatenate(P)))
    return out
def hours(job):
    folder,paths=job; got=[]; long=0
    for k,p in enumerate(paths):
        x=recording(Path(p)); got+=[dict(where=folder,file=Path(p).name,look=g) for g in follow(np.concatenate([x,np.zeros(RATE//2,np.int16)]),k==0)]; long+=len(x)
    return long/RATE/3600,got
def call(job):
    global N
    i,quiet,seed,test=job
    if N is None:
        t="-test" if test else ""; N=[recording(p) for p in sorted((D/f"noise{t}").glob("*.wav"))[:500]],[recording(p) for p in sorted((D/f"people{t}").glob("*.wav"))[:400]]
    room=Room(N[0],N[1],seed=seed); y,_=room.place(S.raw(i),clean=quiet); still=np.random.default_rng(seed).normal(0,max(1.0,float(np.std(y[:RATE//2]))),int(1.2*RATE))
    r=S.rows[i]; got=follow(np.concatenate([y,np.clip(still,-32768,32767).astype(np.int16)]))
    return dict(phrase=r["phrase"],language=r["language"],accent=r["accent"],voice=r["voice"],id=r["id"],quiet=quiet,looks=got)
def reader(method,score):
    global R; R=make(method,score)
def read(job):
    x,hot=job; s=R.create_stream(HOT) if hot else R.create_stream(); s.accept_waveform(RATE,np.concatenate([x.astype(np.float32)/32768,np.zeros(RATE//2,np.float32)])); R.decode_stream(s); return s.result.text
if __name__=="__main__":
    heads,out,data,*whats=sys.argv[1:]; D=Path(data); res={"hours":{},"looks":[],"calls":[]}; n=4
    for what in whats:
        if what.startswith("said:"):
            files=sorted(map(str,(D/"said-few").glob("voices-*.npz"))) or sorted(map(str,[*(D/"said").glob("*.npz"),*(D/"said-fi9").glob("*.npz")])); said=Said(*map(Path,files)); test=(D/"noise-test").is_dir()
            rows=[i for i,r in enumerate(said.rows) if r["phrase"] in PHRASES and r["language"] in ("fr","ar","en")]
            with Pool(n,begin,(heads,data,files)) as p: res["calls"]+=p.map(call,[(i,what=="said:quiet",(0 if what=="said:quiet" else 100000)+i,test) for i in rows],8)
        else:
            paths=sorted(map(str,(D/what).rglob("*.wav"))); np.random.default_rng(5).shuffle(paths)
            with Pool(n,begin,(heads,data,None)) as p: got=p.map(hours,[(what,paths[k::16]) for k in range(16)],1)
            res["hours"][what]=sum(g[0] for g in got); res["looks"]+=[x for g in got for x in g[1]]; print(what,round(res["hours"][what],2),"h",flush=True)
    every=[(c["looks"],k) for c in res["calls"] for k in range(len(c["looks"]))]+[(x,"look") for x in res["looks"]]; sounds=[h[k][4] for h,k in every]; texts={}
    import os; ways=[("plain","greedy_search",1.5,False),("hot2","modified_beam_search",2.0,True),("hot3","modified_beam_search",3.0,True),("hot4","modified_beam_search",4.0,True),("hot5","modified_beam_search",5.0,True)]; only=os.environ.get("WAYS","").split()
    for name,method,score,hot in [w for w in ways if not only or w[0] in only]:
        with Pool(n,reader,(method,score)) as p: texts[name]=p.map(read,[(x,hot) for x in sounds],8)
        print(name,len(sounds),"read; names",sum("arvis" in t for t in texts[name]),flush=True)
    for j,(h,k) in enumerate(every): at,phrase,score,sure,_=h[k]; p=h[k][4]; h[k]=dict(at=round(at,2),phrase=phrase,score=round(score,3),sure=sure,loud=[round(float(20*np.log10(np.sqrt((p[b:b+BLOCK].astype(float)**2).mean())+1))) for b in range(0,len(p),BLOCK)],**{name:texts[name][j] for name in texts})
    json.dump(res,open(out,"w"),ensure_ascii=False); print("done")
