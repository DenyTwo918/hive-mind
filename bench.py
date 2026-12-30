"""Serial local benchmark. Publish before removing a managed download."""
import shutil, contextlib, argparse, datetime, hashlib, json, re, sqlite3, statistics, subprocess, time, uuid
from pathlib import Path
import engine, fetch

ROOT=Path(__file__).resolve().parent
CACHE=ROOT/'cache'
RUNS=ROOT/'runs'
TMP=ROOT/'tmp'
DB=ROOT/'data'/'bench.sqlite'
REMOTE='DenyTwo918/hive-mind'

def command(*args):
    return subprocess.check_output(args,cwd=ROOT,text=True,timeout=120).strip()

def verify_remote():
    if command('git','branch','--show-current')!='benchmarks':
        raise RuntimeError('Expected benchmarks branch')
    for flag in ([],['--push']):
        if command('git','remote','get-url',*flag,'--all','origin')!='https://github.com/'+REMOTE+'.git':
            raise RuntimeError('Unexpected origin')
    if command('gh','repo','view',REMOTE,'--json','visibility','--jq','.visibility')!='PUBLIC':
        raise RuntimeError('Expected public benchmark repository')

def publish():
    verify_remote()
    if command('git','diff','--cached','--name-only'):
        raise RuntimeError('Refusing to publish staged changes')
    ref='refs/heads/benchmarks'
    remote=command('git','ls-remote','origin',ref).split()[0]
    pending=command('git','rev-parse','HEAD')!=remote
    files=['RESULTS.md','comparison.svg']
    allowed=set('id model repo filename sha256 revision build suite utc context temperature seed device gpu vram_mib free_mib load_s offloaded_layers cases condition patch functional median_tps input_tokens output_tokens seconds'.split())
    fields=set('case track passed seconds input_tokens output_tokens decode_tps finish'.split())
    for p in RUNS.glob('*.json'):
        r=json.loads(p.read_text())
        if (p.is_symlink() or not re.fullmatch(r'[a-f0-9]{32}\.json',p.name)
                or set(r)!=allowed or r['id']!=p.stem or any(set(c)!=fields for c in r['cases'])):
            raise RuntimeError('Unexpected public record fields')
        files.append('runs/'+p.name)
    if pending:
        if (command('git','rev-parse','HEAD^')!=remote
                or command('git','log','-1','--format=%s')!='Record Hive Mind Vulkan coding benchmarks'
                or set(command('git','diff','--name-only',remote,'HEAD').splitlines())-set(files)
                or command('git','diff','--name-only','HEAD','--',*files)):
            raise RuntimeError('Review pending commits before publishing')
    command('git','add','--',*files)
    staged=command('git','diff','--cached','--name-only').splitlines()
    if set(staged)-set(files):
        raise RuntimeError('Unexpected files')
    if staged:
        command('git','commit','-m','Record Hive Mind Vulkan coding benchmarks')
    command('git','push','origin','HEAD:'+ref)
    head=command('git','rev-parse','HEAD')
    if command('git','ls-remote','origin',ref).split()[0]!=head:
        raise RuntimeError('Remote verification failed')
    print('Verified remote',head,flush=True)

def summarize(r):
    rows=r['cases']
    rates=[c['decode_tps'] for c in rows if c['decode_tps']]
    return dict(patch=sum(c['passed'] for c in rows if c['track']=='patch'),
                functional=sum(c['passed'] for c in rows if c['track']=='functional'),
                median_tps=round(statistics.median(rates),2) if rates else None,
                input_tokens=sum(c['input_tokens'] for c in rows),
                output_tokens=sum(c['output_tokens'] for c in rows),
                seconds=round(sum(c['seconds'] for c in rows),2))

def index():
    records=sorted([json.loads(p.read_text()) for p in RUNS.glob('*.json')],key=lambda r:r['utc'])
    lines=['# Hive Mind Â· Vulkan coding runs','',
           '| UTC | Conditions | Model | GPU | Patch /8 | Functional /4 | Median decode tok/s | Input / output | Request time (s) |',
           '|---|---|---|---|---:|---:|---:|---:|---:|']
    with contextlib.closing(sqlite3.connect(DB)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, model TEXT, gpu TEXT, utc TEXT, suite TEXT, record TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS scores(run_id TEXT, task TEXT, passed INTEGER, seconds REAL, tps REAL, PRIMARY KEY(run_id,task))')
        db.execute('CREATE TABLE IF NOT EXISTS hosted(model TEXT, effort TEXT, utc TEXT, task TEXT, track TEXT, passed INTEGER, PRIMARY KEY(model,effort,utc,task))')
        for path in (ROOT/'references').glob('*.json'):
            ref=json.loads(path.read_text(encoding='utf-8'))
            db.executemany('INSERT OR REPLACE INTO hosted VALUES(?,?,?,?,?,?)',
                           [(ref['model'],ref['effort'],ref['utc'],c['case'],c['track'],c['passed']) for c in ref['cases']])
        for r in records:
            db.execute('INSERT OR REPLACE INTO runs VALUES(?,?,?,?,?,?)',(r['id'],r['model'],r['gpu'],r['utc'],r['suite'],json.dumps(r)))
            db.executemany('INSERT OR REPLACE INTO scores VALUES(?,?,?,?,?)',[(r['id'],c['case'],c['passed'],c['seconds'],c['decode_tps']) for c in r['cases']])
            lines.append('| {utc} | {condition} | [{model}](runs/{id}.json) | {gpu} | {patch} | {functional} | {median_tps} | {input_tokens} / {output_tokens} | {seconds} |'.format(**r))
    (ROOT/'RESULTS.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    import chart
    chart.draw(ROOT)
    return records

def idle(profile,size,wait):
    deadline=time.monotonic()+wait
    while True:
        hw=engine.detect(profile)
        if hw['free_mib']>=size/1048576+1300:
            from adapters import adapters
            ids=[luid for name,luid in adapters() if name==hw.get('gpu')]
            pattern='|'.join(ids) or 'luid_'
            query=("$ErrorActionPreference='Stop'; $desktop=@((Get-Process -Name dwm -ErrorAction SilentlyContinue).Id); "
                   "$usage=Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine -Filter 'UtilizationPercentage > 0' | "
                   "Where-Object { $_.Name -match '"+pattern+"' -and $_.Name -match 'engtype_(3D|Compute)' -and "
                   "$_.Name -match '^pid_([0-9]+)_' -and $desktop -notcontains [int]$Matches[1] } | "
                   "Measure-Object UtilizationPercentage -Sum; [int]$usage.Sum")
            if int(command('powershell','-NoProfile','-Command',query))<25:
                return hw
        if time.monotonic()>=deadline:
            raise RuntimeError('GPU busy or insufficient VRAM. Retry later.')
        print('Waiting for idle GPU',flush=True)
        time.sleep(min(60,max(0,deadline-time.monotonic())))

def staged_file(model,meta):
    receipt=TMP/'staged.json'
    if not receipt.is_file() or receipt.is_symlink():
        return None
    data=json.loads(receipt.read_bytes())
    sha=meta['sha256']
    if (data.get('model')!=model or data.get('sha256')!=sha or data.get('size')!=meta['size']
            or data.get('filename')!=meta['filename'] or not re.fullmatch('[a-f0-9]{40}',data.get('revision',''))):
        return None
    for path in CACHE.glob(sha+'-*.gguf'):
        if fetch._owned(path,sha,CACHE) and fetch._valid(path,sha,meta['size']):
            return path,data['revision']
    return None

def measure(model,meta,opts):
    hw=engine.detect(opts.gpu)
    sha=meta['sha256']
    version=subprocess.run([engine.SERVER,'--version'],capture_output=True,text=True,check=True)
    build=re.search(r'version: (.+)',version.stdout+version.stderr)[1]
    suite=hashlib.sha256(b''.join((ROOT/name).read_bytes().replace(b'\r\n',b'\n') for name in ['cases.py','functional.py','engine.py'])).hexdigest()
    prior=any(r['condition']=='idle-start' and (r['gpu'],r['sha256'],r['suite'],r['build'])==(hw['gpu'],sha,suite,build) for r in index())
    if not prior or opts.repeat:
        idle(opts.gpu,meta['size'],opts.idle_wait)
        path=opts.library/meta['filename']
        revision='local-verified'
        ready=staged_file(model,meta)
        if ready:
            path,revision=ready
            print('Using verified staged file',model,flush=True)
        elif not fetch._valid(path,sha,meta['size']):
            print('Fetching',model,flush=True)
            _,expected,length=fetch._metadata(meta['repo'],meta['filename'])
            if expected!=sha or length!=meta['size']:
                raise RuntimeError('Catalog changed before download')
            path,digest,revision,_=fetch.get(meta['repo'],meta['filename'],CACHE)
            if digest!=sha or path.stat().st_size!=meta['size']:
                raise RuntimeError('Catalog changed, review SHA and size')
        hw=idle(opts.gpu,meta['size'],opts.idle_wait)
        uid=uuid.uuid4().hex
        print('Testing',model,hw['gpu'],flush=True)
        record=dict(condition='idle-start',id=uid,model=model,repo=meta['repo'],filename=meta['filename'],sha256=sha,
                    revision=revision,build=build,suite=suite,utc=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
                    context=4096,temperature=0,seed=42,**hw,**engine.run(path,hw,TMP/(uid+'.log')))
        record.update(summarize(record))
        temp=RUNS/(uid+'.tmp')
        temp.write_text(json.dumps(record,indent=2)+'\n')
        temp.replace(RUNS/(uid+'.json'))
        index()
        print(model,summarize(record),flush=True)
    else:
        print('Already measured',model,flush=True)
    if opts.publish:
        print('Publishing',model,flush=True)
        publish()
        for path in CACHE.glob(sha+'-*.gguf'):
            if fetch.cleanup(path,sha,CACHE):
                receipt=TMP/'staged.json'
                if receipt.is_file() and not receipt.is_symlink() and json.loads(receipt.read_bytes()).get('sha256')==sha:
                    receipt.unlink()
                print('Removed verified benchmark download',model,flush=True)

def plan(models,catalog,library):
    pending=[]
    reclaimed=0
    peak=0
    for model in models:
        meta=catalog[model]
        local=fetch._valid(library/meta['filename'],meta['sha256'],meta['size'])
        ready=not local and staged_file(model,meta)
        if not local and not ready:
            pending.append(meta['size'])
            peak=max(peak,meta['size']-reclaimed)
        if ready:
            reclaimed+=meta['size']
        print(f"{model:24} {meta['size']/1e9:6.2f} GB  "+('verified library file' if local else 'verified staged file' if ready else 'download'))
    peak+=fetch.RESERVE
    free=shutil.disk_usage(ROOT).free
    print(f"Fresh run: up to {sum(pending)/1e9:.2f} GB transfer, {peak/1e9:.2f} GB free space needed for serial cleanup including reserve.")
    print(f"Disk free: {free/1e9:.2f} GB. This preview does not test GPU compatibility.")
    if free<peak:
        raise OSError('Insufficient free space for the largest individual download')
    return sum(pending),peak

def main():
    import msvcrt
    parser=argparse.ArgumentParser()
    parser.add_argument('--gpu',choices=['amd','b65'],required=True)
    parser.add_argument('--models',nargs='+')
    parser.add_argument('--library',type=Path,default=ROOT.parent/'LocalAI'/'models')
    parser.add_argument('--idle-wait',type=int,default=120)
    parser.add_argument('--publish',action='store_true')
    parser.add_argument('--repeat',action='store_true')
    parser.add_argument('--plan',action='store_true',help='Preview a fresh serial queue without GPU, network or publication')
    opts=parser.parse_args()
    catalog=json.loads((ROOT/'catalog.json').read_text())
    available=[k for k,v in catalog.items() if v['target'] in ('both',opts.gpu)]
    models=opts.models or sorted(available,key=lambda key: catalog[key]['target']=='both')
    if set(models)-set(available):
        parser.error('Unknown model or incompatible GPU')
    if opts.plan:
        plan(models,catalog,opts.library)
        return
    for d in (CACHE,RUNS,DB.parent,TMP):
        d.mkdir(exist_ok=True)
    with (TMP/'lock').open('a+b') as handle:
        msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        engine.detect(opts.gpu)
        import live
        live.start(opts.gpu,models)
        if opts.publish:
            verify_remote()
        for model in models:
            print('Selected',model,flush=True)
            measure(model,catalog[model],opts)
        live.finish('done')

if __name__=='__main__':
    main()
