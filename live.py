import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TMP = ROOT / "tmp"
import sys,threading,os,atexit
events=[]
stop=threading.Event()
order=[]
gpu=''
class Stream:
    def __init__(self,out):
        self.out=out
        self.partial=''
    def write(self,text):
        self.partial+=text
        while '\n' in self.partial:
            line,self.partial=self.partial.split('\n',1)
            events.append(line)
        return self.out.write(text)
    def flush(self):
        self.out.flush()

def start(profile,models):
    global order,gpu
    order=models
    gpu=profile
    sys.stdout=Stream(sys.stdout)
    atexit.register(finish,'error')
    threading.Thread(target=monitor,daemon=True).start()

def snapshot():
    catalog=json.loads((ROOT/'catalog.json').read_bytes())
    model = ""
    phase = "starting"
    done = passed = 0

    for line in list(events):
        words = line.split()
        staged = words[:4] == ["Using", "verified", "staged", "file"]
        if len(words)==2 and words[0]=='Selected' and words[1] in catalog:
            model=words[1]
            done=passed=0
            phase='starting'
        elif staged and len(words) >= 5 and words[4] in catalog:
            model = words[4]
            done = passed = 0
            phase = "loading"
        elif len(words) >= 2 and words[0] in ("Fetching", "Testing", "Removed") and words[1] in catalog:
            next_model = words[1]
            if next_model != model or words[0] in ("Fetching", "Testing"):
                done = passed = 0
            model = next_model
            phase = {"Fetching": "downloading", "Testing": "testing", "Removed": "waiting"}[words[0]]

        elif len(words) >= 2 and words[1] in ("True", "False"):
            done += 1
            passed += words[1] == "True"
        elif line.startswith("Waiting"):
            phase = "waiting"
        elif line.startswith("Publishing"):
            phase = "publishing"
    running = not stop.is_set()
    total = catalog.get(model, {}).get("size", 0)
    downloaded = 0
    if model:
        sha = catalog[model]["sha256"]
        for path in (ROOT / "cache").glob(sha + "-*"):
            if path.suffix in (".part", ".gguf"):
                try:
                    with path.open('rb') as f:
                        downloaded=max(downloaded,os.fstat(f.fileno()).st_size)
                except OSError:
                    pass
        if phase in ("testing", "loading", "publishing", "waiting") and not downloaded and (ROOT.parent / "LocalAI" / "models" / catalog[model]["filename"]).exists():
            downloaded = total
    return dict(ts=int(time.time()), running=running, phase=phase, model=model, gpu=gpu,
                done=done, passed=passed, bytes=downloaded, total=total,
                queue_index=order.index(model)+1 if model in order else 0, queue_total=len(order))


lock=threading.Lock()
def emit(final=None):
    with lock:
        if stop.is_set(): return
        data=snapshot()
        if final:
            data.update(phase=final,running=False)
            stop.set()
        temp=TMP/'live.json.tmp'
        temp.write_text(json.dumps(data),encoding='utf-8')
        temp.replace(TMP/'live.json')

def monitor():
    while not stop.is_set():
        try: emit()
        except OSError: pass
        stop.wait(1)

def finish(phase):
    try: emit(phase)
    except OSError: pass
