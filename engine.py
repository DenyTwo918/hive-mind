"""llama.cpp Vulkan only. Every run owns one loopback server and one GPU."""
import json, os, re, secrets, socket, subprocess, time, urllib.request
from pathlib import Path
import cases, functional
CASES=cases.CASES+functional.CASES

BASE = Path(__file__).resolve().parent
SERVER = BASE/'runtime'/'llama-server.exe'
NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))
def detect(profile):
    p = subprocess.run([SERVER, '--list-devices'], capture_output=True, timeout=30, check=True)
    lines = (p.stdout+p.stderr).decode(errors='replace')
    for dev, name, total, free in re.findall(r'(Vulkan\d+): (.+?) \((\d+) MiB, (\d+) MiB free\)', lines):
        if re.search({'b65':r'\bB65\b','amd':r'\b6700 XT\b'}[profile], name,re.I):
            return dict(device=dev,gpu=name,vram_mib=int(total),free_mib=int(free))
    raise RuntimeError(f'{profile} GPU absent. No CPU fallback.')

def run(path,hw,log):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    key=secrets.token_hex(24)
    def call(endpoint, body=None, timeout=120):
        req=urllib.request.Request('http://127.0.0.1:'+str(port)+endpoint,
            None if body is None else json.dumps(body).encode(),
            {'Content-Type':'application/json','Authorization':'Bearer '+key})
        with NO_PROXY.open(req,timeout=timeout) as r:
            return json.load(r)
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(('LLAMA_','HF_','OPENAI_','HIVE_'))}
    args=[SERVER,'-m',path,'--host','127.0.0.1','--port',str(port),'--api-key',key,
          '--device',hw['device'],'--split-mode','none','--main-gpu','0',
          '-ngl','all','--fit','off','-c','4096','-np','1','--reasoning','off','--no-webui','-lv','4']
    start=time.monotonic()
    with log.open('wb') as stream:
        proc=subprocess.Popen(args,stdout=stream,stderr=subprocess.STDOUT,env=env,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            while time.monotonic()-start<210:
                if proc.poll() is not None: raise RuntimeError('Model load failed, inspect private runtime log')
                try:
                    if call('/health',timeout=2).get('status')=='ok': break
                except OSError: pass
                time.sleep(.5)
            else: raise TimeoutError('Model startup timeout')
            load_s=round(time.monotonic()-start,3)
            logs=log.read_text(errors='replace')
            offload=re.findall(r'offloaded (\d+)/(\d+) layers to GPU',logs)
            if not offload or int(offload[-1][0])==0 or offload[-1][0]!=offload[-1][1] or f"using device {hw['device']} ({hw['gpu']})" not in logs:
                raise RuntimeError('Full GPU offload unverified')
            rows=[]
            for case in CASES:
                if proc.poll() is not None: raise RuntimeError('Server exited')
                begin=time.monotonic()
                result=call('/v1/chat/completions',dict(model='local',messages=[dict(role='user',content=case['prompt'])],
                    seed=42,temperature=0,max_tokens=256,stream=False,cache_prompt=False,
                    chat_template_kwargs={'enable_thinking':False}))
                seconds=time.monotonic()-begin
                choice=result['choices'][0]
                reply=choice['message'].get('content') or ''
                usage=result['usage']
                metrics=result.get('timings',{})
                track='patch' if 'fixes' in case else 'functional'
                row=dict(case=case['id'],track=track,passed=(cases if track=='patch' else functional).grade(case,reply),seconds=round(seconds,4),
                    input_tokens=usage['prompt_tokens'],output_tokens=usage['completion_tokens'],
                    decode_tps=metrics.get('predicted_per_second'),finish=choice['finish_reason'])
                rows.append(row)
                print(case['id'],row['passed'],row['seconds'],flush=True)
            return dict(load_s=load_s,offloaded_layers=int(offload[-1][0]),cases=rows)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try: proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()



