"""Read-only audit of local records, SQLite, rendered chart and pushed Git tree."""
import argparse, contextlib, json, sqlite3, tempfile
from pathlib import Path
import bench, chart, cases, functional

def require(test, message):
    if not test:
        raise ValueError(message)

def audit(remote=False):
    catalog=json.loads((bench.ROOT/'catalog.json').read_text(encoding='utf-8'))
    prompts={c['id']:'patch' for c in cases.CASES}
    prompts.update({c['id']:'functional' for c in functional.CASES})
    complete=set()
    counts={'runs':0,'references':0}
    expected={'README.md','RESULTS.md','comparison.svg','catalog.json'}
    with contextlib.closing(sqlite3.connect(bench.DB.as_uri()+'?mode=ro',uri=True)) as db:
        require(db.execute('pragma quick_check').fetchone()==('ok',),'SQLite integrity')
        for folder in counts:
            for path in (bench.ROOT/folder).glob('*.json'):
                r=json.loads(path.read_text(encoding='utf-8'))
                expected.add(path.relative_to(bench.ROOT).as_posix())
                rows=r['cases']
                require(len(rows)==len(prompts) and {c['case']:c['track'] for c in rows}==prompts,path.name+' task set')
                require(all(type(c['passed']) is bool for c in rows),path.name+' score type')
                if folder=='runs':
                    require(path.stem==r['id'] and catalog[r['model']]['sha256']==r['sha256'],path.name+' model identity')
                    require(all(r[k]==v for k,v in bench.summarize(r).items()),path.name+' inconsistent totals')
                    raw=db.execute('SELECT record FROM runs WHERE id=?',(r['id'],)).fetchone()
                    require(raw and json.loads(raw[0])==r,path.name+' missing or stale SQLite record')
                    found=db.execute('SELECT task,passed,seconds,tps FROM scores WHERE run_id=?',(r['id'],)).fetchall()
                    require(sorted(found)==sorted((c['case'],c['passed'],c['seconds'],c['decode_tps']) for c in rows),path.name+' SQLite details')
                    if r['condition']=='idle-start':
                        complete.add((r['model'],r['gpu']))
                else:
                    found=db.execute('SELECT task,track,passed FROM hosted WHERE model=? AND utc=? AND effort=?',
                                     (r['model'],r['utc'],r['effort'])).fetchall()
                    require(sorted(found)==sorted((c['case'],c['track'],c['passed']) for c in rows),path.name+' hosted details')
                counts[folder]+=1
        require(db.execute('SELECT count(*) FROM runs').fetchone()[0]==counts['runs'],'Unmatched local runs')
    with tempfile.TemporaryDirectory(dir=bench.TMP) as folder:
        tmp=Path(folder)
        for group in counts:
            (tmp/group).mkdir()
            for f in (bench.ROOT/group).glob('*.json'):
                (tmp/group/f.name).write_bytes(f.read_bytes())
        chart.draw(tmp)
        require((tmp/'comparison.svg').read_bytes()==(bench.ROOT/'comparison.svg').read_bytes(),'Stale chart')
    if remote:
        bench.verify_remote()
        head=bench.command('git','rev-parse','HEAD')
        require(head==bench.command('git','ls-remote','origin','refs/heads/benchmarks').split()[0],'Unpushed results')
        tracked=set(bench.command('git','ls-tree','-r','--name-only',head).splitlines())
        require(expected<=tracked,'Missing published files')
        require(not bench.command('git','diff','--name-only',head,'--',*sorted(expected)),'Unpublished edits')
        require(not any(p.startswith(('runtime/','tmp/','data/','cache/')) or p.endswith(('.gguf','.log','.sqlite','.part')) for p in tracked),'Private files tracked')
        print('Verified public commit',head)
    print('Local records',counts['runs'],'Hosted references',counts['references'],'Idle model/GPU pairs',len(complete))
    for gpu in ('amd','b65'):
        missing=[model for model,meta in catalog.items() if meta['target'] in ('both',gpu)
                 and not any(m==model and ('6700 XT' if gpu=='amd' else 'B65') in g for m,g in complete)]
        print(gpu,'unmeasured:',', '.join(missing) or 'none')
    print('Managed cache files',sum(1 for _ in bench.CACHE.glob('*.gguf')),'partial downloads',sum(1 for _ in bench.CACHE.glob('*.part')))

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--remote',action='store_true')
    audit(parser.parse_args().remote)
