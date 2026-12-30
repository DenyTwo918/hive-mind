"""Stage the next B65 model before installation. No inference or publication."""
import json
import bench, fetch

def stage(model,meta):
    if meta['target']!='b65':
        raise ValueError('This command stages a B65-specific candidate only')
    sha=meta['sha256']
    size=meta['size']
    library=bench.ROOT.parent/'LocalAI'/'models'/meta['filename']
    if fetch._valid(library,sha,size):
        print('Verified existing library copy',model)
        return
    for path in bench.CACHE.glob('*'):
        if path.suffix in ('.part','.gguf') and not path.name.startswith(sha+'-'):
            raise RuntimeError('Finish the existing staged model first')
    revision,digest,length=fetch._metadata(meta['repo'],meta['filename'])
    if (digest,length)!=(sha,size):
        raise ValueError('Catalog changed before download')
    print('Staging',model,size,revision,flush=True)
    path,digest,rev,owned=fetch.get(meta['repo'],meta['filename'],bench.CACHE)
    if not owned or digest!=sha or path.stat().st_size!=size:
        raise ValueError('Unexpected staged file')
    receipt=dict(model=model,sha256=digest,revision=rev,size=size,filename=meta['filename'])
    (bench.TMP/'staged.json').write_text(json.dumps(receipt,indent=2))
    print('Verified GGUF',model,rev,digest,flush=True)

if __name__=='__main__':
    import msvcrt
    for folder in (bench.CACHE,bench.TMP):
        folder.mkdir(exist_ok=True)
    with (bench.TMP/'lock').open('a+b') as handle:
        msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        catalog=json.loads((bench.ROOT/'catalog.json').read_bytes())
        key=next(k for k,v in catalog.items() if v['target']=='b65')
        stage(key,catalog[key])
