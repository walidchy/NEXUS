"""Greedy against beam search on sentences with known words: mistakes in a hundred words, seconds, and names that nobody said."""
import sys, numpy as np, time, tarfile, io, re, unicodedata; sys.path.insert(0,"scripts/wake"); sys.path.insert(0,"backend")
from pathlib import Path
from hear import recording
import sherpa_onnx, soundfile
from rapidfuzz.distance import Levenshtein
folder=Path("models/ears/parakeet"); D=Path("read"); COUNT,PATHS,SCORE,HOT=int(sys.argv[1]),int(sys.argv[2]),float(sys.argv[3]),sys.argv[4]=="hot"
def make(method,score=1.5,paths=4): return sherpa_onnx.OfflineRecognizer.from_transducer(encoder=str(folder/"encoder.int8.onnx"),decoder=str(folder/"decoder.int8.onnx"),joiner=str(folder/"joiner.int8.onnx"),tokens=str(folder/"tokens.txt"),num_threads=1,model_type="nemo_transducer",decoding_method=method,hotwords_file="",hotwords_score=score,modeling_unit="",max_active_paths=paths)
def norm(t): t=unicodedata.normalize("NFC",t.lower()).replace("’","'"); return re.findall(r"[\w']+",re.sub(r"[-]"," ",t))
sets={}
for l in ("fr_fr","en_us"):
    text={r[1]:r[3] for r in (x.split("\t") for x in (D/f"{l}.tsv").read_text(encoding="utf-8").splitlines())}; got=[]
    with tarfile.open(D/f"{l}-test.tar.gz") as a:
        for m in a:
            n=Path(m.name).name
            if n in text: x,r=soundfile.read(io.BytesIO(a.extractfile(m).read()),dtype="float32"); got.append((x,text[n]))
            if len(got)>=COUNT: break
    sets[l]=got
def read(rec,x,hot=None): s=rec.create_stream(hot) if hot else rec.create_stream(); s.accept_waveform(16000,np.concatenate([x,np.zeros(8000,np.float32)])); t=time.process_time(); rec.decode_stream(s); return s.result.text,time.process_time()-t
def run(name,rec,hot):
    for l,got in sets.items():
        e=w=0; t=0; names=0; empty=0
        for x,ref in got:
            y,s=read(rec,x,hot); a,b=norm(ref),norm(y); e+=Levenshtein.distance(a,b); w+=len(a); t+=s; names+="jarvis" in y.lower(); empty+=not b
        print(f"{name:28} {l} {len(got)} sentences: {e/w*100:.2f} wrong of a hundred words, {t/sum(len(x) for x,_ in got)*16000:.3f} s a second, empty {empty}, names {names}",flush=True)
rec=make("modified_beam_search" if PATHS else "greedy_search",SCORE,max(PATHS,1)); run(f"paths {PATHS} score {SCORE if HOT else '-'}",rec,"▁J ar vis" if HOT else None)
