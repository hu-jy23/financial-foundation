"""Rebuild the offline evaluation edition from local race and quote records."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
STORE = Path(sys.argv[1]) if len(sys.argv)>1 else HERE.parents[2]/'wt-recent/workspaces/live_eval_20261214/store'
windows = {'30m':1800,'1h':3600,'2h':7200,'4h':14400,'1d':86400}

def pack(a):
    reasons = []
    ticker = a.get('ticker')
    if a.get('asset_class')=='yield' or '收益率' in a['asset'] or 'CDS' in a['asset'].upper():
        reasons.append('利率或信用衍生品')
    if not 0 < (a.get('entry_delay_sec') or 0) <= 60:
        reasons.append('无入场价或入场延迟')
    out = dict(name=a['asset'],ticker=ticker,side=a['direction'],entry=a.get('entry_price'),
               start=a.get('entry_ts_iso'),bad=reasons,w={})
    for k,seconds in windows.items():
        x = (a.get('windows') or {}).get(k,{})
        if x.get('status')=='filled' and x.get('signed_ret') is not None:
            delta=x['exit_ts_utc']-a['entry_ts_utc']-seconds
            out['w'][k]=[x['signed_ret']*100,x['exit_price'],x['exit_ts_iso'],delta]
    return out

events=[]
for path in sorted((STORE/'races').glob('*.json')):
    if path.stem.startswith('live-') and path.stem<'live-20261214-130119-':
        continue
    race=json.loads(path.read_bytes())
    if race.get('mock'):continue
    ev=race['event']
    file=STORE/'quotes'/path.name
    quotes=json.loads(file.read_bytes()) if file.exists() else {}
    by_id={r['run_id']:r['assets'] for r in quotes.get('runs',[])}
    runs=[]
    for r in race['runs']:
        p=r.get('prediction') or {}
        signals=[a for a in p.get('affected_assets',[]) if a['direction'] in ('bullish','bearish')]
        assets=[pack(a) for a in by_id.get(r['run_id'],[]) if a['direction'] in ('bullish','bearish')]
        runs.append(dict(g=r['mode'],m=r['model_family'],ok=r['status']=='ok' and bool(p),
                         t=r['latency_sec'],v=p.get('surprise_verdict'),prior=p.get('prior_expectation_anchor'),
                         why=p.get('core_transmission'),signals=[a['asset'] for a in signals],a=assets))
    events.append(dict(id=path.stem,title=ev['title'],body=ev.get('body'),time=race['cutoff_ts'],runs=runs))
events.sort(key=lambda e:e['time'],reverse=True)
if not events:raise ValueError('No evaluation records')
payload=json.dumps(events,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
out=HERE/'index.html'
out.write_text((HERE/'template.html').read_text(encoding='utf8').replace('/*DATA*/[]',payload),encoding='utf8')
print(out,len(events),sum(len(e['runs']) for e in events))

