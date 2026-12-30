"""Generate a self-contained English SVG for GitHub."""
from pathlib import Path
import json
from html import escape

ROOT=Path(__file__).resolve().parent
NAMES={'glm47-flash':'GLM-4.7 Flash','qwen36-27b-coder':'Qwen3.6 Coder 27B',
       'gemma4-12b':'Gemma 4 12B','qwen35-4b':'Qwen3.5 4B','qwen25-coder-3b':'Qwen2.5 Coder 3B',
       'qwen35-agentic-4b':'Agentic Coder 4B','qwen35-3d-coder':'3D Coder 4B','qwen3-coder-30b':'Qwen3 Coder 30B',
       'devstral-small-2':'Devstral Small 2','qwen36-35b':'Qwen3.6 35B','gpt-6.3-astra':'GPT-6.3 Astra','gpt-6.2-sol':'GPT-6.2 Sol','gpt-6-luna':'GPT-6 Luna'}
PUBLIC=[('Gemini 3 Pro',90.7),('GPT-5.2',87.7),('Claude Opus 4.5',84.8),('Qwen3.5 4B',55.8)]

def draw(root=ROOT):
    data={}
    for folder in ('references','runs'):
        for p in (root/folder).glob('*.json'):
            r=json.loads(p.read_text(encoding='utf-8'))
            if folder=='runs' and r['condition']!='idle-start': continue
            key=(r['model'],r.get('gpu','Cloud'))
            if key not in data or data[key]['utc']<r['utc']: data[key]=r
    rows=[]
    for (model,gpu),r in data.items():
        assert len(r['cases'])==12 and len({c['case'] for c in r['cases']})==12
        score=sum(c['passed'] for c in r['cases'])
        patch=sum(c['passed'] for c in r['cases'] if c['track']=='patch')
        label='Codex / Low' if gpu=='Cloud' else ('RX 6700 XT' if '6700' in gpu else 'Arc Pro B65')
        rows.append((score,model,label,patch,r.get('median_tps')))
    rows.sort(key=lambda t:(-t[0],t[1],t[2]))
    white='#f4f7fb'; muted='#afbed0'; green='#55e1ad'; blue='#a7b3ff'; base='#101923'; grid='#273647'
    y2=201+len(rows)*62
    h=y2+350
    svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1040" height="{h}" viewBox="0 0 1040 {h}" role="img" aria-labelledby="title"><title id="title">Coding accuracy on 12 tasks and separate published LiveCodeBench scores</title>']
    def box(x,y,w,h,fill,rad=4):
        svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rad}" fill="{fill}"/>')
    def text(x,y,value,size=16,color=white,weight=400,anchor='start'):
        svg.append(f'<text x="{x}" y="{y}" font-family="Arial, Helvetica, sans-serif" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{escape(str(value))}</text>')
    box(0,0,1040,h,base,20)
    text(40,39,'HIVE MIND    /    CODING BENCHMARKS',14,green,700)
    text(40,87,'How many coding tasks did each model solve?',34,white,700)
    text(40,119,'Same 12 prompts and scoring rules. Different runtimes and reasoning budgets. Higher is better.',17,muted)
    for x,label in [(40,'MODEL'),(292,'TASKS SOLVED'),(640,'TOTAL'),(743,'PATCH'),(825,'LOGIC'),(907,'TOKENS/S')]:
        text(x,163,label,14,muted,700)
    for i,(score,model,label,patch,tps) in enumerate(rows):
        y=198+i*62
        color=blue if label=='Codex / Low' else green
        text(40,y,NAMES[model],19,white,700)
        text(40,y+20,label,14,color)
        for j in range(12): box(292+27*j,y-12,22,22,color if j<score else grid,4)
        text(641,y+6,f'{score}/12',23,color,700)
        text(748,y+5,f'{patch}/8',18)
        text(830,y+5,f'{score-patch}/4',18)
        text(979,y+5,f'{tps:.1f}' if tps else '—',18,white,400,'end')
    box(40,y2-4,960,1,grid,0)
    text(40,y2+28,'Patch = exact JSON edits. Logic = tested Python expressions. Speed = median local decode rate.',16,muted)
    text(40,y2+57,'This small test checks instruction following and basic coding. It does not measure full project work.',16,muted)
    box(24,y2+86,992,244,'#192634',14)
    text(44,y2+123,'LiveCodeBench v6',24,white,700)
    text(974,y2+122,'PUBLISHED SCORES   /   SEPARATE TEST',14,muted,700,'end')
    for i,(label,score) in enumerate(PUBLIC):
        y=y2+159+i*35
        text(44,y,label,17)
        box(292,y-13,589,13,grid,6)
        box(292,y-13,round(589*score/100),13,green if i==3 else blue,6)
        text(974,y,f'{score:.1f}%',18,white,700,'end')
    text(44,y2+306,'Source: Qwen model cards. These scores are not measurements of the local GGUF files.',15,muted)
    svg.append('</svg>')
    (root/'comparison.svg').write_bytes(('\n'.join(svg)+'\n').encode())

if __name__=='__main__': draw()
