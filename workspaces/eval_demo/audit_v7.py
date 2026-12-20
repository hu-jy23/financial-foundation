from pathlib import Path
import sys
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root))
import json,statistics as st,collections as co
es=json.JSONDecoder().raw_decode((root/'reports/答辩/v7/eval.html').read_text().split('const events=')[1])[0]
from workspaces.eval_demo.close_20261218 import score, WINDOWS
def pairs(w):
 for i,e in enumerate(es):
  for m in sorted({r['m'] for r in e['runs']}):
   d={r['g']:r for r in e['runs'] if r['m']==m and r['ok']}
   if all(g in d and score(d[g],w)!=None for g in ['G2','G3','G4']):
    yield i,m,[d[g] for g in ['G2','G3','G4']]

A=[[64,65],[92,93],[97,96],[105,104],[120,118],[124,123],[126,127]]
B=[[17,16],[26,25,24],[27,28],[33,32],[63,62],[69,70],[86,87,88,89,85],[100,101,102],[117,116],[129,130]]
C=[[22,21,20,19,15],[60,59,56,54,53],[82,81,80,79],[33,32,31,30]]
def result(w,mode):
 drop={i for group in A for i in group[1:]} if mode else set()
 ids={i:g[0] for g in (B if mode==2 else B+C if mode==3 else []) for i in g}
 blocks=co.defaultdict(list)
 for i,m,rs in pairs(w):
  if i not in drop:blocks[ids.get(i,i),m].append([score(r,w) for r in rs])
 out=[]
 for j in range(3):
  by_event=co.defaultdict(list)
  for (eid,m),rows in blocks.items():
   signals=[row[j][0] for row in rows if row[j][1]]
   by_event[eid].append((st.mean(signals) if signals else None,st.mean(row[j][0] for row in rows)))
  trades=[]; total=[]
  for values in by_event.values():
   active=[x for x,t in values if x!=None]
   if active:trades.append(st.mean(active))
   total.append(st.mean(t for x,t in values))
  out.append((len(trades),st.mean(trades),st.mean(total)))
 return len(blocks),len(by_event),out
def baseline(w,drop=()):
 cols=list(zip(*[[score(r,w) for r in rs] for i,_,rs in pairs(w) if i not in drop]))
 return len(cols[0]),len(set(i for i,m,r in pairs(w) if i not in drop)),[(sum(t for x,t in c),st.mean(x for x,t in c if t),st.mean(x for x,t in c)) for c in cols]
lines=['# 12 月 18 日美股收盘快照 · 重复计权复核','',
'固定使用 v7 的 135 条新闻。保留原始报价、预测、三组配对和行情有效性筛选。以下数字只衡量样本权重的影响，不代表可执行组合的损益。','',
'原表每条新闻 × 模型等权。只去重发行维持原权重。其余行先在同一事件、同一模型内平均，再在事件内平均模型，最后各事件等权。交易均值只含出手记录，含空仓均值包含所有入样记录，空仓记零。缺失行情沿用原表剔除规则。','',
'重发取最早一条，同时到达时按下方清单第一条。发布拆条保留不同内容，分开计算当时的预测后再取平均。宽口径另将同场讲话与财报后续指引归组。所有归组属于事后人工标注。','']
for w in WINDOWS:
 lines+=['## '+w,'','|口径|模型配对|事件数|G2|G3|G4|','|---|---:|---:|---:|---:|---:|']
 for label,(n,e,cols) in zip(['v7 原表','只去重发','仅平衡模型','去重发并平衡模型','按发布事件等权','宽口径'],[baseline(w),baseline(w,{g[1] for g in A})]+[result(w,m) for m in range(4)]):
  lines.append(f'|{label}|{n}|{e}|'+''.join(f'{x:+.3f}% / {t:+.3f}% ({k})|' for k,x,t in cols))
 lines+=['','每格依次为交易均值、含空仓均值、出手单元数。原表和只去重发按模型配对计数，其余按有交易的事件计数。','']
lines+=['## 人工归组清单','']
for label,groups in [('同一事实重发',A),('同一发布拆条',B),('更宽口径（美光替代原组）',C)]:
 lines+=['### '+label,'']
 for g in groups:
  lines+=['- '+' / '.join(f"{i} {es[i]['time'][5:16]} {es[i]['title'][:32]}" for i in g)]
 lines+=['']
lines+=['## 同模型同组的 30 分钟重叠持仓','','|组别|模型|标的|先后新闻序号|初次方向和时间|后续方向和时间|','|---|---|---|---|---|---|']
book=co.defaultdict(list)
for i,m,rs in pairs('30m'):
 for r in rs:
  for a in r['a']:book[r['g'],m,a['ticker']].append((a['start'],a['w']['30m'][2],i,a['side']))
for (g,m,t),pos in sorted(book.items()):
 for k,(s,end,i,side) in enumerate(sorted(pos)):
  for u,v,j,direction in sorted(pos)[k+1:]:
   if u<end:lines.append(f'|{g}|{m}|{t}|{i} → {j}|{side} {s[5:19]}|{direction} {u[5:19]}|')
Path(__file__).with_suffix('.md').write_text('\n'.join(lines)+'\n')
print('\n'.join(lines[8:16]+lines[-12:]))

