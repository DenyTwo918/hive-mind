"""Run the same public prompts in independent, read-only Codex sessions."""
import argparse, datetime, json, os, re, subprocess, tempfile
from pathlib import Path
import cases, functional

ROOT=Path(__file__).resolve().parent

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('model',choices=['gpt-6.3-astra','gpt-6.2-sol','gpt-6-luna'])
    args=parser.parse_args()
    model=args.model
    exe=Path(subprocess.check_output(['powershell','-NoProfile','-Command',"(Get-AppxPackage OpenAI.Codex | Select-Object -First 1).InstallLocation"],text=True).strip())/'app/resources/codex.exe'
    env={k:v for k,v in os.environ.items() if not k.startswith(('OPENAI_', 'CODEX_API','AZURE_OPENAI'))}
    status=subprocess.run([exe,'login','status'],env=env,capture_output=True,text=True,check=True)
    if 'Logged in using ChatGPT' not in status.stdout+status.stderr:
        raise RuntimeError('ChatGPT sign-in required')
    tmp=ROOT/'tmp'
    tmp.mkdir(exist_ok=True)
    checkpoint=tmp/(model+'.json')
    rows=json.loads(checkpoint.read_text()) if checkpoint.exists() else []
    for case in (cases.CASES+functional.CASES)[len(rows):]:
        with tempfile.TemporaryDirectory(dir=tmp) as cwd:
            last=tmp/(model+'.txt')
            last.unlink(missing_ok=True)
            cmd=[exe,'exec','--ephemeral','--ignore-user-config','--no-subagents','--skip-git-repo-check',
                 '--web-search','disabled','--sandbox','read-only','--model',model,'--effort','low',
                 '-c','forced_login_method="chatgpt"','-o',last,'-']
            r=subprocess.run(cmd,input=case['prompt'],env=env,cwd=cwd,timeout=150,capture_output=True,encoding='utf-8',errors='replace')
            transcript=r.stdout+'\n'+r.stderr
            if (r.returncode or 'model: '+model not in transcript or 'provider: openai' not in transcript
                or 'reasoning effort: low' not in transcript or re.search(r'(?m)^(exec|tool |mcp: |ERROR|WARNING: .*fallback)',transcript)):
                (tmp/(model+'.error')).write_text(transcript,encoding='utf-8')
                raise RuntimeError('Check private transcript for provider, tool use or errors')
            grade=cases.grade if 'fixes' in case else functional.grade
            row=dict(case=case['id'],track='patch' if 'fixes' in case else 'functional',passed=grade(case,last.read_text(encoding='utf-8')))
            rows.append(row)
            checkpoint.write_text(json.dumps(rows))
            print(model,row,flush=True)
            last.unlink()
    path=ROOT/'references'
    path.mkdir(exist_ok=True)
    (path/(model+'.json')).write_text(json.dumps(dict(model=model,effort='low',utc=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),cases=rows),indent=2)+'\n')

if __name__=='__main__':
    main()
