from pathlib import Path
import json,statistics as st,collections as co
from datetime import datetime
root=Path(__file__).resolve().parents[2]
folder=root/'reports/答辩/v7'
es=json.JSONDecoder().raw_decode((folder/'eval.html').read_text().split('const events=')[1])[0]
ws=['30m','1h','2h','4h','1d']
secs=[1800,3600,7200,14400,86400]
def ts(x):return datetime.fromisoformat(x).timestamp()
def proxy(a):
 t,n=a['ticker'],a['name']
 return t in ['CNY=X','511260.SS','159928.SZ'] or (t,n) in [('ZT=F','联邦基金期货'),('DX-Y.NYB','美元/日元'),('ES=F','标普500通信服务板块')]
def calc(gs,clean=True):
 counts=co.Counter();flat=co.Counter();items=[]
 for e in es:
  for m in sorted({r['m'] for r in e['runs']}):
   d={r['g']:r for r in e['runs'] if r['m']==m and r['ok']}
   if len(gs)>1 and not set(gs)<=d.keys():continue
   for g in gs:
    if g not in d:continue
    r=d[g];counts[g]+=1;flat[g]+=not r['signals']
    for j,a in enumerate(r['a']):
     if a['bad'] or not a['start'] or not a['ticker'] or (clean and proxy(a)):continue
     items.append((ts(a['start']),e['time'],e['id'],j,g,m,a))
 out=[]
 for g in gs:
  line=[g,str(counts[g]),f'{flat[g]/counts[g]:.1%}']
  for w,dur in zip(ws,secs):
   holds={};vals=[]
   for start,_,eid,j,group,m,a in sorted(items,key=lambda x:x[:-1]):
    key=m,a['ticker']
    if group!=g or start<holds.get(key,0):continue
    x=a['w'].get(w)
    holds[key]=ts(x[2]) if x and 0<=x[3]<=60 else start+dur
    if x and 0<=x[3]<=60:vals.append(x[0])
   line.append(f'{st.mean(vals):+.3f}% ({len(vals)})' if vals else '—')
  out.append('|'+ '|'.join(line)+'|')
 return out
lines=['# v7 收盘快照 · 标的等权复算','','每个可交易标的一单位资金，同次预测中的其他标的独立筛选。每个窗口独立回测。按入场时间排序，相同组、模型、代码持仓未结束时跳过后续信号（含反向）。同刻按新闻时间、事件 ID、标的顺序排序。无合格出场报价时按目标时长占用仓位，不计该笔收益。沿用 v7 的入场、方向及出场容差，未扣费用。','',
'配对只要求同一新闻、同一模型均成功作答，不要求共同出手。先选样本再模拟持仓。空仓率按未给出方向的成功作答计算。括号内为交易笔数。不同新闻或模型可能共享行情。','']
for clean in [True,False]:
 lines+=['## '+('另剔除疑似错配的代理报价' if clean else '仅沿用 v7 标的过滤，供对照'),'']
 if clean:lines+=['另排除离岸人民币对应 CNY=X、国债期货对应 511260.SS、消费 ETF 对应 159928.SZ、联邦基金期货对应 ZT=F、美元/日元对应美元指数、通信服务板块对应 ES=F。未逐笔独立核验全部市场报价。','']
 for name,gs in [('全量','12345'),('检索与图谱','23'),('图谱与联网','34'),('三组共同样本','234')]:
  rows=[calc(['G'+g],clean)[0] for g in gs] if name=='全量' else calc(['G'+g for g in gs],clean)
  lines+=['### '+name,'','|组别|成功作答|空仓率|30m|1h|2h|4h|1d|','|---|---:|---:|---:|---:|---:|---:|---:|']+rows+['']
(folder/'标的等权复算.md').write_text('\n'.join(lines))
print('\n'.join(l for l in lines if l.startswith('|G')))
