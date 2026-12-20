"""Produce the Dec 18 NY close edition from local, read-only evaluation records."""
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
import json, sys, subprocess, shutil, os

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
STORE=ROOT.parent/'wt-recent/workspaces/live_eval_20261214/store'
CUT=datetime.fromisoformat('2026-12-19T05:00:00+08:00')
LABEL='2026.12.19 05:00 北京时间'
WINDOWS=('30m','1h','2h','4h','1d')
OUT=ROOT/'reports/答辩/v7'
WEB=ROOT/'workspaces/website'

def put(path,text):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.pending')
    tmp.write_text(text,encoding='utf8')
    tmp.replace(path)

def read(p):
    return json.loads(p.read_bytes())

def freeze(folder):
    for name in ('races','quotes'):
        (folder/name).mkdir()
    for path in sorted((STORE/'races').glob('*.json')):
        if path.stem.startswith('live-') and path.stem<'live-20261214-130119-':continue
        race=read(path)
        if race.get('mock') or any(datetime.fromisoformat(t)>CUT for t in
            [race['cutoff_ts'],race['event'].get('detected_at'),race['event'].get('published_at')] if t):continue
        race['runs']=[r for r in race['runs'] if r.get('finished_at') and datetime.fromisoformat(r['finished_at'])<=CUT]
        if not race['runs']:continue
        put(folder/'races'/path.name,json.dumps(race))
        qpath=STORE/'quotes'/path.name
        if not qpath.exists():continue
        quotes=read(qpath)
        for run in quotes['runs']:
            for a in run['assets']:
                if (a.get('entry_ts_utc') or 0)>CUT.timestamp():
                    for k in ('entry_price','entry_ts_utc','entry_ts_iso','entry_delay_sec'):a[k]=None
                for k,x in a.get('windows',{}).items():
                    if not a.get('entry_ts_utc') or not x.get('exit_ts_utc') or x['exit_ts_utc']+60>CUT.timestamp():
                        a['windows'][k]={}
        put(folder/'quotes'/path.name,json.dumps(quotes))
    for f in ['build.py','template.html']:shutil.copyfile(HERE/f,folder/f)
    subprocess.run([sys.executable,'-B',str(folder/'build.py'),str(folder)],check=True)
    ev=(folder/'index.html').read_text()
    events=json.JSONDecoder().raw_decode(ev.split('const events=',1)[1])[0]
    return events,ev.replace('评测特刊','收盘版').replace('使用 12 月 14 日','截至 '+LABEL+'。仅统计已完成的作答及收盘前已结束的分钟线。使用 12 月 14 日').replace(' · 北京时间\'',' · 截至 '+LABEL+"'")

def score(r,w):
    if not r['signals']:return 0,False
    a=r['a']
    if len(a)!=len(r['signals']) or len(set(x['ticker'] for x in a))!=len(a):return None
    if any(x['bad'] or w not in x['w'] or not 0<=x['w'][w][3]<=60 for x in a):return None
    return mean(x['w'][w][0] for x in a),True

def compute(events):
    pairs=[]
    for e in events:
        for m in sorted({r['m'] for r in e['runs']}):
            runs={r['g']:r for r in e['runs'] if r['m']==m and r['ok']}
            if all(g in runs for g in ('G2','G3','G4')):pairs.append([runs[g] for g in ('G2','G3','G4')])
    speed=[round(mean(r['t'] for r in col),1) for col in zip(*pairs)]
    stats={}
    for w in WINDOWS:
        rows=[[score(r,w) for r in pair] for pair in pairs]
        rows=[row for row in rows if None not in row]
        stats[w]=[len(rows),[[mean(x for x,t in col),sum(t for x,t in col),mean(x for x,t in col if t) if any(t for x,t in col) else None] for col in zip(*rows)]]
    return dict(speed=speed,n=len(pairs),stats=stats)

def deck(ev,summary):
    src=(ROOT/'reports/答辩/v6/index.html').read_text()
    head,body=src.split('const D=',1)
    data,end=json.JSONDecoder().raw_decode(body)
    data.update(ev=ev,**{k:summary[k] for k in ('speed','stats','n')})
    tail=body[end:].replace('87 条新闻，1,003 次作答尝试',f"{summary['events']} 条新闻，{summary['runs']:,} 次作答尝试").replace('203 组配对中有',str(summary['n'])+' 组配对中有').replace('2026.12.14 – 12.17　·　实时新闻快照','2026.12.14 至 '+LABEL).replace('模拟收益　各组排名随持有期变化','模拟收益　不同持有期的表现').replace('图谱让 AI 更快作答','图谱组平均用时 '+str(summary['speed'][1])+' 秒').replace('图谱组平均用时 \' + D.speed[1] + \' 秒，联网深研用时','联网深研平均用时')
    return head.replace('· V6 ·','· V7 ·')+'const D='+json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')+tail

def summary_html(d):
    s='<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>经纬 · 实验评测</title><style>body{max-width:920px;margin:6vh auto;padding:0 4%;color:#183b35;background:#f8f5eb;font:16px/1.8 system-ui}table{width:100%;border-collapse:collapse;text-align:right}td,th{border-bottom:1px solid #ccc;padding:8px}td:first-child{text-align:left}a{color:#a43e20}div{overflow:auto}h1{font-family:serif}</style><a href="./">← 经纬 · 金融认知地图</a><h1>新闻发布后，AI 的预测表现</h1>'
    s+=f"<p>截至 {LABEL}　·　{d['events']} 条新闻　·　{d['runs']:,} 次作答　·　{d['n']} 组配对</p>"
    s+='<p>同一条新闻、同一基座模型，三种方法都成功作答才纳入比较。每次预测内各标的等权，空仓计零，未扣交易费用。</p><h2>各持有期平均模拟收益</h2><div><table><tr><th>方法</th><th>平均用时</th>'+''.join('<th>'+w+'</th>' for w in WINDOWS)+'</tr>'
    for i,name in enumerate(['混合检索','双层图谱','联网深研']):
        s+=f"<tr><td>{name}</td><td>{d['speed'][i]} 秒</td>"+''.join(f"<td>{d['stats'][w][1][i][0]:+.3f}%</td>" for w in WINDOWS)+'</tr>'
    return s+'<tr><td colspan=2>有效配对</td>'+''.join(f"<td>{d['stats'][w][0]}</td>" for w in WINDOWS)+'</tr></table></div><p>各持有期分别筛选。缺价、超过时间容差、重复标的及利率或 CDS 等不适用的记录按整组剔除。未到期的交易不计入该期收益。</p>'

def main():
    preview='--preview' in sys.argv
    if not preview and datetime.now(timezone.utc)<CUT:raise SystemExit('Market still open')
    if not preview and (OUT/'summary.json').exists():return
    with TemporaryDirectory() as tmp:
        events,ev=freeze(Path(tmp))
    d=dict(cutoff=CUT.isoformat(),latest=events[0]['time'],events=len(events),runs=sum(len(e['runs']) for e in events),**compute(events))
    slides=deck(ev,d)
    web=summary_html(d)
    print(json.dumps(d,ensure_ascii=False))
    if preview:return
    put(OUT/'index.html',slides)
    put(OUT/'eval.html',ev)
    put(HERE/'index.html',ev)
    for folder in ('public','dist'):
        put(WEB/folder/'eval.html',web)
    for path in (WEB/'index.html',WEB/'dist/index.html'):
        link='<a href="./eval.html" style="position:fixed;right:1.2rem;bottom:1.2rem;z-index:20;padding:.55rem 1rem;border-radius:2rem;color:#fff;background:#183b35;text-decoration:none">实验评测 ↗</a>'
        if path.exists():
            html=path.read_text()
            if 'href="./eval.html"' not in html:put(path,html.replace('</body>',link+'</body>'))
    put(OUT/'summary.json',json.dumps(d,indent=2))

if __name__=='__main__':main()

