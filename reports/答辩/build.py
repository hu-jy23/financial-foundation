from pathlib import Path
import json,statistics as st
here=Path(__file__).resolve().parent
repo=here.parents[1]
from pathlib import Path
import json
b=json.loads((repo/'../wt-recent/workspaces/showcase/dist/index.html').read_text().split('window.__STATIC_BOOTSTRAP__=')[1].split(';window.__STATIC_RACES__')[0])
g=b['graph']
ev=(repo/'workspaces/eval_demo/index.html').read_text()
events=json.JSONDecoder().raw_decode(ev.split('const events=')[1])[0]

pairs=[]
for e in events:
 for m in sorted({r['m'] for r in e['runs']}):
  a={r['g']:r for r in e['runs'] if r['m']==m and r['ok']}
  if all(k in a for k in ['G2','G3','G4']):pairs.append([a[k] for k in ['G2','G3','G4']])
speeds=[round(st.mean(r['t'] for r in col),1) for col in zip(*pairs)]
def score(r,w):
 if not r['signals']:return 0,False
 assets=r['a']
 if len(assets)!=len(r['signals']) or len(set(a['ticker'] for a in assets))!=len(assets):return
 if any(a['bad'] or w not in a['w'] or not 0<=a['w'][w][3]<=60 for a in assets):return
 return st.mean(a['w'][w][0] for a in assets),True
stats={}
for w in ['30m','1h','2h','4h','1d']:
 rows=[[score(r,w) for r in row] for row in pairs]
 rows=[x for x in rows if None not in x]
 stats[w]=[len(rows),[ [st.mean(x for x,t in col),sum(t for x,t in col),st.mean(x for x,t in col if t) if any(t for x,t in col) else None] for col in zip(*rows)]]
case=next(e for e in events if 'OpenAI寻求额外信贷' in e['title'])
payload=dict(graph=[{k:n[k] for k in ['name','excerpt','kind','exps']} for n in g['nodes']],edges=g['edges'],speed=speeds,n=len(pairs),stats=stats,case=case,ev=ev)
out=here/'index.html'
out.write_text((here/'slides.html').read_text().replace('/*PAYLOAD*/{}',json.dumps(payload,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')))
print(out,speeds,len(pairs),stats)

