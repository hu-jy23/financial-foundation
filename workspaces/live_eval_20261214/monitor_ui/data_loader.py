"""Read-only projections for live evaluation. Never import the daemon."""
import datetime as dt
import json
import math
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from statistics import fmean

ROOT = Path(__file__).resolve().parents[1]
GRAPH = ROOT.parents[1]/'graph'
DB = ROOT/'rag/index/rag.sqlite'
WINDOWS = ('30m','1h','2h','4h','6h','12h','1d','2d','3d','4d','1w')
SECRET = re.compile(r'(?i)cookie|authorization|bearer\s|api[_ -]?key|access[_-]?token|sk-[\w-]{12,}|[a-z0-9]{24,}\.[a-z0-9_-]{8,}')


def clean(x):
    if isinstance(x, str):
        return '\n'.join('[敏感内容已隐藏]' if SECRET.search(l) else l for l in x.split('\n'))
    if isinstance(x, dict):
        return {k:clean(v) for k,v in x.items() if not SECRET.search(k)}
    if isinstance(x, list):
        return list(map(clean,x))
    if isinstance(x,float) and not math.isfinite(x):
        return None
    return x


def parse(s):
    try:
        d=json.loads(s)
        return d if isinstance(d,dict) else {}
    except (ValueError,TypeError):
        return {}


def read(p):
    try:
        return p.read_text(errors='replace') if not p.is_symlink() else ''
    except OSError:
        return ''


def stream(p):
    return [d for line in read(p).splitlines() if (d:=parse(line))]


def tail(p):
    if p.is_symlink():
        return []
    try:
        with p.open('rb') as fd:
            end=fd.seek(0,2)
            buf=b''
            while end and buf.count(b'\n')<=200:
                size=min(end,16384)
                end-=size
                fd.seek(end)
                buf=fd.read(size)+buf
            return buf.decode(errors='replace').splitlines()[-200:]
    except OSError:
        return []


def epoch(s):
    try:
        return dt.datetime.fromisoformat(s).timestamp()
    except (TypeError,ValueError,OverflowError):
        return 0


def objects(xs):
    return [x for x in xs if isinstance(x,dict)] if isinstance(xs,list) else []


def avg(xs):
    values=[x for x in xs if isinstance(x,(float,int)) and math.isfinite(x)]
    return fmean(values) if values else None


def stats(rows,session):
    assets=[a for r in rows for a in r['assets'] if not session or a.get('session_type')==session]
    def performance(items):
        output={}
        for key in WINDOWS:
            ws=[(a.get('windows') or {}).get(key) or {} for a in items]
            ws=[w for w in ws if w.get('status')=='filled' and isinstance(w.get('signed_ret'),(float,int))]
            output[key]=[avg(w['signed_ret'] for w in ws),avg(w.get('hit') for w in ws if w['signed_ret'] != 0),len(ws)]
        return output
    res={'n':len(rows),'valid':avg(r['valid'] for r in rows),
         'lat':avg(r.get('latency_sec') for r in rows),'tools':avg(r.get('tool_calls') for r in rows),
         'tokens':avg((r.get('prompt_tokens') or 0)+(r.get('completion_tokens') or 0)
                      for r in rows if r.get('prompt_tokens') is not None or r.get('completion_tokens') is not None),
         'fallback':sum(r['fallback'] for r in rows),'perf':performance(assets)}
    res['has_tier']=any(a.get('tier') for a in assets)
    for tier in ('first_order','second_order'):
        subset=[a for a in assets if a.get('tier')==tier]
        res[tier]=dict(count=len(subset)/len(rows) if rows else None,perf=performance(subset))
    return res


def lookup(ids):
    if not ids or not DB.exists():
        return {}
    out={}
    try:
        # No sidecar creation on an idle WAL database.
        wal=DB.with_name(DB.name+'-wal')
        active=wal.exists() and wal.stat().st_size
        if active and not DB.with_name(DB.name+'-shm').exists():
            return {}
        uri=DB.as_uri()+'?mode=ro'+('' if active else '&immutable=1')
        with closing(sqlite3.connect(uri,uri=True,timeout=0.15)) as db:
            db.row_factory=sqlite3.Row
            db.execute('PRAGMA query_only=ON')
            for key in ids:
                row=db.execute('SELECT doc_id,title,author,published_at_iso published_at,substr(body_text,1,850) preview,url FROM docs WHERE doc_id=?',(key,)).fetchone()
                if row:
                    out[key]=dict(row)
    except (OSError,sqlite3.Error):
        pass
    return out


def previews(key):
    if key.startswith(('https:', 'http:', 'article:')):
        return []
    kind,_,ident=key.partition(':')
    if kind in ('exp','claim','shock'):
        folder={'exp':'expectations','claim':'claims','shock':'shocks'}[kind]
        root=GRAPH/'50_recent'
        paths=[root/'shocks.jsonl'] if kind=='shock' else [
            file for file in (root/folder).glob('*.jsonl')
            if ident.replace('/','／').startswith(file.stem)]
        return [dict(path=str(file.relative_to(GRAPH)),preview=json.dumps(item,ensure_ascii=False,indent=2))
                for file in paths for item in stream(file) if item.get(kind+'_id')==ident]
    name=key.split('#')[0].split(':')[-1]
    name=(name.split('/')[-1] if name.endswith('.md') else name.replace('/','／')).removesuffix('.md').removesuffix('.full')
    out=[]
    for folder in ('10_concepts','20_mechanisms','50_recent/views'):
        path=GRAPH/folder/(name+'.md')
        if len(name.encode())>235 or not name or not path.is_file() or path.is_symlink():
            continue
        text=re.sub(r'^---\s*\n.*?\n---\s*\n','',read(path),flags=re.S)
        out.append(dict(path=folder+'/'+path.name,preview=text[:3000]))
    return out


def decision(r):
    row={k:r.get(k) for k in ('run_id','model_family','mode','status','valid')}
    if not row['valid']:
        return row
    signals=objects(r['prediction']['affected_assets'])
    row['signals']=[[a.get('ticker') or a.get('asset'),a.get('direction')] for a in signals]
    row['valid']=len(signals)==len(r['prediction']['affected_assets'])
    row['perf']={}
    for key in WINDOWS:
        values=[]
        for a in r['assets']:
            if a.get('direction') not in ('bullish','bearish'):
                continue
            w=(a.get('windows') or {}).get(key) or {}
            if w.get('status')=='filled' and isinstance(w.get('signed_ret'),(float,int)):
                values.append(w['signed_ret'])
        if values:
            row['perf'][key]=[avg(values),len(values)]
    return row


class Store:
    def __init__(self,root):
        self.root=Path(root)
        self.replay=ROOT/'store_replay_v2'
        self.v2=self.root.resolve()==(ROOT/'store').resolve() and self.replay.is_dir()
        self.since=epoch('2026-12-14T13:01:19+08:00') if self.v2 else 0

    def retired(self,key):
        return self.v2 and key.startswith('live-') and key<'live-20261214-130119-'

    def messages(self):
        return stream(self.root/'corpus_stream.jsonl')

    def record(self,folder,key):
        if not re.fullmatch(r'[\w.-]{1,200}',key):
            return {}
        if self.retired(key):
            return {}
        base=self.replay if self.v2 and key.startswith('replay-') else self.root
        return parse(read(base/folder/(key+'.json')))

    def events(self):
        items={}
        for folder in ('events','races'):
            for path in (p for base in ([self.replay,self.root] if self.v2 else [self.root]) for p in (base/folder).glob('*.json')):
                key=path.stem
                if key in items:
                    continue
                e=self.record('events',key) or self.record('races',key).get('event')
                if isinstance(e,dict) and e.get('event_id'):
                    items[key]=e
        return items

    def race(self,key,run_id=None):
        race=self.record('races',key)
        quote=self.record('quotes',key)
        event=self.record('events',key) or race.get('event') or {}
        qmap={q.get('run_id'):q for q in objects(quote.get('runs'))}
        runs=[]
        for r in objects(race.get('runs')):
            if run_id and r.get('run_id')!=run_id:
                continue
            pred=r.get('prediction')
            pred=pred if isinstance(pred,dict) else {}
            r['prediction']=pred
            r['valid']=r.get('status')=='ok' and all(k in pred for k in (
                'surprise_verdict','prior_expectation_anchor','core_transmission','affected_assets','watch_next')) and isinstance(pred.get('affected_assets'),list)
            r['fallback']='chat_fc_fallback_r1' in str(r.get('effort')) or bool(
                race.get('ds_fallback_route1') and r.get('model_family')=='deepseek' and r.get('mode') in ('G2','G3'))
            q=qmap.get(r.get('run_id'),{})
            assets=objects(q.get('assets'))
            for a in objects(pred.get('affected_assets')):
                if not any((a.get('asset') and a.get('asset')==b.get('asset')) or
                           (a.get('ticker') and a.get('ticker')==b.get('ticker')) for b in assets):
                    assets.append(a)
            r.update(assets=assets,summary=q.get('summary'))
            if run_id:
                refs=[x for x in r.get('retrieved_refs') or [] if isinstance(x,str)]
                article_ids=[k.split(':')[-1] for k in refs if k.startswith('article:')]
                docs=lookup(refs if r.get('mode')=='G2' else
                            ['wscn-'+kind+'-'+i for i in article_ids for kind in ('vip','free')])
                for i in article_ids:
                    docs['article:'+i]=docs.get('wscn-vip-'+i) or docs.get('wscn-free-'+i)
                r['sources']=[dict(ref=k,doc=docs.get(k),pages=previews(k) if r.get('mode') in ('G3','G5') else []) for k in refs]
                r['context']=(race.get('context_meta') or {}).get(r.get('mode'))
                return r
            for field in ('raw_output','retrieved_refs','error_msg'):
                r.pop(field,None)
            runs.append(r)
        if run_id:
            return {}
        quote.pop('runs',None)
        return dict(event=event,runs=runs,quote=quote,**{k:v for k,v in race.items() if k not in ('runs','event')})

    def overview(self):
        hb=parse(read(self.root/'daemon_heartbeat.json'))
        pid=read(self.root/'daemon.pid').strip()
        alive=False
        if pid.isdigit() and int(pid)>0 and pid==str(hb.get('pid')):
            try:
                os.kill(int(pid),0)
                alive=True
            except (OSError,OverflowError):
                pass
        events=self.events()
        runs=[]
        recent=[]
        for key,e in events.items():
            race=self.race(key)
            rs=race['runs']
            runs.extend(rs)
            recent.append(dict(id=key,title=e.get('title'),time=e.get('detected_at'),n=len(rs),
                               decisions=[decision(r) for r in rs],ok=race.get('ok_count'),quote=race['quote']))
        groups={m:[r for r in runs if r.get('mode')==m] for m in ('G1','G2','G3','G4','G5')}
        if not groups['G5']:
            del groups['G5']
        if self.v2 and not groups['G4']:
            del groups['G4']
        for r in runs:
            groups.setdefault(str(r.get('model_family'))+' / '+str(r.get('mode')),[]).append(r)
        return dict(heartbeat=hb,alive=alive,pid=pid,age=time_age(hb.get('updated_at')),
                    corpus=len(self.messages()),total=len(runs),
                    recent=sorted(recent,key=lambda x:epoch(x['time']),reverse=True),
                    groups={s or 'all':{k:stats(v,s) for k,v in sorted(groups.items())}
                            for s in ('','continuous_intraday','overnight_next_open')})

    def feed(self):
        events=self.events()
        by_id={}
        for key,e in events.items():
            prefix='macro' if 'macro' in str(e.get('source_kind')) else 'live'
            by_id[f"wscn-{prefix}-{e.get('source_id')}"]=key
        vip={x.get('doc_id') for x in stream(self.root/'evolution_queue.jsonl') if x.get('route')=='pipeline_b' or x.get('pipeline')=='B'}
        result=self.messages()
        for d in result:
            key=by_id.get(d.get('doc_id'))
            if key:
                event=events.pop(key,{})
                d.update({k:v for k,v in event.items() if k not in d})
            d['vip']=d.get('doc_id') in vip or d.get('source_kind')=='vip_article'
        result.extend(events.values())
        for d in result:
            if d.get('event_id'):
                r=self.record('races',d['event_id'])
                d.update(done=len(objects(r.get('runs'))),ok=r.get('ok_count'))
        return sorted(result,key=lambda x:epoch(x.get('published_at')),reverse=True)

    def ops(self):
        return dict(log=[l for l in tail(self.root/'daemon.log') if not self.v2 or l[:20]>='[2026-12-14 13:01:19'],
                    queue=[x for x in stream(self.root/'evolution_queue.jsonl') if not self.v2 or
                           (not self.retired(x.get('event_id') or '') and epoch(x.get('enqueued_at'))>=self.since)])


def time_age(value):
    import time
    return round(time.time()-epoch(value)) if epoch(value) else None
