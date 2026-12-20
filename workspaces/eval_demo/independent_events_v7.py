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

# Zero-based indices in the frozen v7 edition, in dispatch order (audit_v7).
repeats=[[64,65],[92,93],[97,96],[105,104],[120,118],[124,123],[126,127]]
releases=[[17,16],[26,25,24],[27,28],[33,32],[63,62],[69,70],[86,87,88,89,85],[100,101,102],[117,116],[129,130]]
story={i:c[0] for c in repeats for i in c}
event={i:c[0] for c in repeats+releases for i in c}
order={i:j for c in repeats for j,i in enumerate(c)}
def calc(g):
    seen=set()
    answered=set()
    traded=set()
    items=[]
    for i in sorted(range(len(es)),key=lambda i:(es[i]['time'],order.get(i,0))):
        e=es[i]
        for r in e['runs']:
            m=r['m']
            key=(story.get(i,i),m)
            if r['g']!=g or not r['ok'] or key in seen:continue
            seen.add(key)
            eid=event.get(i,i)
            answered.add(eid)
            if not r['signals']:continue
            traded.add(eid)
            for j,a in enumerate(r['a']):
                if not a['bad'] and a['start'] and a['ticker'] and not proxy(a):
                    items.append((ts(a['start']),e['time'],e['id'],j,i,m,a))
    line=[g,str(len(answered)),str(len(traded))]
    for w,dur in zip(ws,secs):
        locked={}
        assets=co.defaultdict(list)
        for start,_,_,_,i,m,a in sorted(items,key=lambda x:x[:-1]):
            key=m,a['ticker']
            if start<locked.get(key,0):continue
            x=a['w'].get(w)
            valid=x and 0<=x[3]<=60
            locked[key]=ts(x[2]) if valid else start+dur
            if valid:assets[i,m].append(x[0])
        updates=co.defaultdict(list)
        for (i,m),v in assets.items():updates[event.get(i,i),m].append(st.mean(v))
        models=co.defaultdict(list)
        for (eid,m),v in updates.items():models[eid].append(st.mean(v))
        vals=[st.mean(v) for v in models.values()]
        line.append(f'{st.mean(vals):+.3f}% ({len(vals)})' if vals else '—')
    return '|'+ '|'.join(line)+'|'

lines=['# 各组独立取样 · 去重事件等权','','收盘快照共 135 条新闻，按 audit_v7 的 7 组重发和 10 组发布拆条归为 113 个事件。每组独立计算，成功作答与出手按事件去重，括号为有有效收益的事件数。','','|组别|成功作答|出手|30m|1h|2h|4h|1d|','|---|---:|---:|---:|---:|---:|---:|---:|']
lines.extend(calc('G'+str(i)) for i in range(1,6))
lines+=['','同一事实重发时，各组各模型保留首次成功作答。一次预测先平均有效标的，再平均同一事件内该模型的不同更新，然后平均事件内出手的模型，最后每个事件等权。空仓和无有效价格的预测不参与均值。','',
'逐标的过滤异常行情及已知疑似代理错配；同一组同一模型同一代码在持仓期内不重复开仓。各组新闻、模型及可计价窗口可能不同，属于描述性统计。']
print('\n'.join(lines))
(folder/'各组独立事件等权.md').write_text('\n'.join(lines)+'\n',encoding='utf8')

