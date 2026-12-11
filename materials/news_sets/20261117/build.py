#!/usr/bin/env python3
"""Build a local news catalogue from reviewed collector records; no network access."""
from __future__ import annotations
import argparse
import copy
import csv
import hashlib
import html
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, unquote, urlparse
from html.parser import HTMLParser

BASE = Path(__file__).resolve().parent
REPO = BASE.parents[2]
INPUTS = [BASE/'collection'/n for n in ('ai.json','macro.json','asia_crypto.json')]
LABELS = {'same_event':'已入图同事件','related_background':'已有相关背景','not_found':'未找到同事件','uncertain':'重合待确认'}
CATEGORIES = {
    'AI产业与半导体':['AI01','AI02','AI03','AI04','AI05','AI09','AI12','AI14','AI15'],
    'AI基础设施与融资':['AI06','AI07','AI08','AI10','AI11','AI13'],
    '央行/利率/美元流动性':['MA01','MA02','MA04','MA05','MA06','MA07','MA08','MA09','MA12','MA14','MA15'],
    '能源与贵金属':['MA03','MA10','MA11','MA13'],
    '中国政策与房地产':['AC01','AC02','AC07','AC08','AC10','AC12','AC14'],
    '亚洲股市与杠杆':['AC03','AC05'],
    '稳定币与加密':['AC06','AC09','AC11','AC13']
}
H = lambda value: html.escape(str(value), quote=True)

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def distinct(items, key):
    result=[]; seen=set()
    for x in items:
        k=key(x)
        if k not in seen: result.append(x);seen.add(k)
    return result

def asset_key(a):
    if a.get('symbol') and a.get('venue'):
        return '|'.join(str(a.get(k,'')).upper() for k in ('instrument_type','venue','symbol'))
    return 'name|'+a['name']

def local_href(path):
    return quote('../../../'+path, safe='/')

def graph_label(path):
    return Path(path).stem

def precision_label(value):
    return {'day':'日','date':'日','date_only':'日','second':'秒','minute':'分钟','minute_display_timezone_assumed':'分钟（时区按页面惯例）'}.get(value,'按原页展示')

def publication_display(record):
    value=record.get('published_at')
    if value:
        try:
            dt=datetime.fromisoformat(value.replace('Z','+00:00'))
            pattern='%Y-%m-%d %H:%M:%S' if record.get('date_precision')=='second' else '%Y-%m-%d %H:%M'
            offset=dt.strftime('%z')
            return dt.strftime(pattern)+(f'（UTC{offset[:3]}:{offset[3:]}）' if offset else '（时区未标）')
        except ValueError:pass
    if record.get('displayed_publication_time'):
        return record['displayed_publication_time'].replace('T',' ').replace('(Asia/Shanghai页面时间)','（页面时间，按上海时区理解）')
    return (record.get('published_date') or '日期未取得')+'（无可靠时刻）'

def load_events():
    inputs=[read(p) for p in INPUTS]
    raw=[]
    for path,data in zip(INPUTS,inputs):
        for source in data['events']:
            e=copy.deepcopy(source)
            e['provenance']=[{'collection':str(path.relative_to(BASE)), 'id':e['id']}]
            e['merged_ids']=[]
            e['themes']=[e['theme']]
            raw.append(e)
    byid={e['id']:e for e in raw}
    if len(byid)!=len(raw):raise ValueError('Duplicate raw IDs')
    decisions=read(BASE/'dedup_decisions.json')
    absorbed=set()
    for decision in decisions['merges']:
        keep=byid[decision['keep']]
        keep['merged_ids']=[keep['id']]
        for oid in decision['merge']:
            if oid in absorbed:raise ValueError('ID merged twice: '+oid)
            other=byid[oid];absorbed.add(oid)
            keep['merged_ids'].append(oid)
            keep['provenance'].extend(other['provenance'])
            keep['themes'].extend(other['themes'])
            keep['sources']=distinct(keep['sources']+other['sources'],lambda x:x['url'])
            keep['entities']=list(dict.fromkeys(keep['entities']+other['entities']))
            keep['assets']=distinct(keep['assets']+other['assets'],lambda a:decision.get('asset_aliases',{}).get(a['name'],asset_key(a)))
            keep['graph_nodes']=distinct(keep['graph_nodes']+other['graph_nodes'],lambda x:x['path'])
            keep.setdefault('merged_record_details',[]).append({
                'id':oid,'title_zh':other['title_zh'],'facts':other['facts'],
                'published_date':other['published_date'],'graph_overlap':other['graph_overlap'],
                'notes':other.get('notes'),'existing_local_source':other.get('existing_local_source')})
            if other['graph_overlap']['status']=='same_event':
                keep['graph_overlap']={'status':'same_event','basis':'合并记录中已核到同一事件入图；'+other['graph_overlap']['basis']}
        keep['dedup_rationale']=decision['rationale']
        keep['themes']=list(dict.fromkeys(keep['themes']))
    events=sorted((e for e in raw if e['id'] not in absorbed),key=lambda e:(e['published_date'],e['published_at'] or '',e['id']))
    category_map={eid:category for category,ids in CATEGORIES.items() for eid in ids}
    curation=read(BASE/'curation.json')['events']
    for e in events:
        e['category']=category_map[e['id']]
        e['title_zh_kind']='本次整理概括'
        if e['id'] in curation:
            e['facts']=curation[e['id']]['facts']
            e['curator_notes']=curation[e['id']]['curator_notes']
    return inputs, raw, events, decisions

def split_records(events):
    public_keys=['id','title_zh','title_zh_kind','event_date','event_date_note','published_date','published_at','displayed_publication_time','date_precision','facts','sources','entities']
    annotation_keys=['id','category','theme','themes','assets','graph_nodes','graph_overlap','existing_local_source','notes','curator_notes','event_cluster','merged_ids','provenance','dedup_rationale','merged_record_details']
    news=[{k:e[k] for k in public_keys if k in e} for e in events]
    annotations=[{k:e[k] for k in annotation_keys if k in e} for e in events]
    source_keys={'title','url','publisher','author','language','published_date','published_at','displayed_publication_time','updated_at','date_precision','access','role','verified_at_utc'}
    for n,a,e in zip(news,annotations,events):
        n['sources']=[{k:v for k,v in s.items() if k in source_keys} for s in e['sources']]
        a['source_review_notes']=[{'url':s['url'],**{k:v for k,v in s.items() if k not in source_keys}} for s in e['sources']]
    return news, annotations

def stats(inputs,raw,events):
    sources=distinct([s for e in events for s in e['sources']],lambda s:s['url'])
    assets=distinct([a for e in events for a in e['assets']],asset_key)
    return {
        'collection_cutoff_utc':max(d['collection_time_utc'] for d in inputs),
        'scope':{'publication_start':'2026-06-01','publication_end':'2026-11-17','timezone_for_collection':'Asia/Shanghai','meaning':'主要报道页面标示发布时间；不声称事件在全球首次可知的时刻。'},
        'raw_records':len(raw),'news_records':len(events),
        'source_urls':len(sources),'source_attachments':sum(len(e['sources']) for e in events),
        'main_news_language':dict(Counter('zh' if e['sources'][0]['language'].startswith('zh') else e['sources'][0]['language'] for e in events)),
        'source_language':dict(Counter('zh' if s['language'].startswith('zh') else s['language'] for s in sources)),
        'source_publishers':dict(Counter(s['publisher'] for s in sources)),
        'months':dict(sorted(Counter(e['published_date'][:7] for e in events).items())),
        'categories':dict(Counter(e['category'] for e in events)),
        'graph_overlap':dict(Counter(e['graph_overlap']['status'] for e in events)),
        'graph_nodes':len({n['path'] for e in events for n in e['graph_nodes']}),
        'asset_or_observation_identities':len(assets),
        'verified_symbol_identities':len([a for a in assets if a.get('identity_verified') and a.get('symbol')]),
        'verified_symbol_list':[{'name':a['name'],'symbol':a['symbol'],'venue':a.get('venue'),'instrument_type':a['instrument_type'],'tradable':a.get('tradable')} for a in assets if a.get('identity_verified') and a.get('symbol')],
        'earliest_main_publication':min(e['published_date'] for e in events),
        'latest_main_publication':max(e['published_date'] for e in events),
        'input_sha256':{str(p.relative_to(BASE)):digest(p) for p in INPUTS},
        'dedup_decisions_sha256':digest(BASE/'dedup_decisions.json'),
        'curation_sha256':digest(BASE/'curation.json'),
        'capture_mode':'已核读短事实与原链接；未下载全文或图片；既有本地原件只链接复用。',
        'historical_version':'网页为本次核读版本，不保证历史首发正文；published_at与updated_at分别保存，date-only不推成分钟级输入。',
        'sampling':'图谱节点引导的人工首批样本，非完整日度新闻流或随机样本。',
        'market_data_collected':False,'browser_tested':False
    }

def render_md(events, info):
    out=['# 新闻集：按主要报道日期','',f"{info['news_records']}条去重新闻记录，{info['source_urls']}个来源链接；{info['earliest_main_publication']}—{info['latest_main_publication']}。",'','[可筛选浏览](index.html) · [范围与文件](README.md)','']
    month=None
    for e in events:
        if month!=e['published_date'][:7]:
            month=e['published_date'][:7];out+=['## '+month,'']
        out+=['### '+e['id']+' · '+e['title_zh'],'',f"报道：{publication_display(e)}；事件日：{e['event_date'] or '未锁定'}。分类：{e['category']}；{LABELS[e['graph_overlap']['status']]}。",'']
        out.extend('- '+fact for fact in e['facts'])
        out+=['','对象／观察量：'+('；'.join(a['name']+(f"（{a['symbol']}，{a.get('venue') or '场所待核'}）" if a.get('symbol') else '（未锁定交易代码）') for a in e['assets']) or '未锁定具体交易对象')+'。','']
        out+=['图谱：'+' · '.join(f"[{graph_label(n['path'])}]({local_href(n['path'])})" for n in e['graph_nodes'])+'。','']
        for s in e['sources']:out.append(f"- [{s['title']}]({s['url']}) — {s['publisher']}，{s.get('published_date') or '日期见原件'}，{s['role']}")
        if e['merged_ids']:out+=['','合并：'+','.join(e['merged_ids'])+'；'+e['dedup_rationale']+'。']
        if e.get('existing_local_source'):out+=['',f"[既有本地原文]({local_href(e['existing_local_source'])})"]
        out+=['']
    return '\n'.join(out)+'\n'

STYLE='''
:root{color-scheme:light;--ink:#192b3b;--muted:#566b79;--line:#d9e3e8;--bg:#f3f6f8;--accent:#076e73}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.7 system-ui,"Noto Sans CJK SC",sans-serif}a{color:#096b81;text-decoration:none}a:hover{text-decoration:underline}main{max-width:1180px;margin:auto;padding:36px 22px}h1{font-size:32px;margin:5px 0 12px}h2{font-size:21px;line-height:1.5;margin:8px 0}p{margin:8px 0}.intro,.card,.filters{background:white;border:1px solid var(--line);border-radius:12px;padding:22px;margin-bottom:18px}.eyebrow,.meta,.small{color:var(--muted);font-size:13px}.stats{display:flex;gap:12px;flex-wrap:wrap;margin:18px 0}.stat{border-left:3px solid var(--accent);padding:2px 16px}.stat b{font-size:24px;display:block}.filters{position:sticky;top:0;z-index:2;display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px;padding:14px}label{font-size:13px;color:var(--muted)}select,input{width:100%;border:1px solid #b9cbd3;border-radius:6px;padding:9px;background:white;color:var(--ink);font:inherit;font-size:14px}#query{grid-column:span 2}.card[hidden]{display:none}.badges{display:flex;gap:7px;flex-wrap:wrap}.badge{font-size:12px;background:#edf3f6;padding:3px 8px;border-radius:5px}.same{background:#fff0db}.facts{padding-left:23px}.assets,.nodes{display:flex;gap:7px;flex-wrap:wrap;margin:12px 0}.asset{background:#eef7f4;border:1px solid #d0e5dd;border-radius:6px;padding:5px 8px;font-size:13px;cursor:pointer}.asset small{display:block;color:var(--muted)}.node{background:#f0f4f9;padding:4px 8px;font-size:13px;border-radius:5px}summary{cursor:pointer;color:#285b6d}details{border-top:1px solid var(--line);padding-top:10px;margin-top:12px}.source{margin:8px 0}.note{color:var(--muted);font-size:13px}footer{padding:22px 0;font-size:13px;color:var(--muted)}@media(max-width:760px){main{padding:18px 12px}.filters{position:static;grid-template-columns:1fr}#query{grid-column:auto}h1{font-size:26px}.intro,.card{padding:16px}}
'''
SCRIPT='''
const cards=[...document.querySelectorAll('.card')];
const controls=['query','theme','asset','overlap','start','end','order'].map(id=>document.getElementById(id));
function applyFilters(){const [query,theme,asset,overlap,start,end,order]=controls;const q=query.value.trim().toLocaleLowerCase();let count=0;for(const c of cards){const ok=(!q||c.dataset.search.includes(q))&&(!theme.value||JSON.parse(c.dataset.themes).includes(theme.value))&&(!asset.value||JSON.parse(c.dataset.assets).includes(asset.value))&&(!overlap.value||c.dataset.overlap===overlap.value)&&(!start.value||c.dataset.date>=start.value)&&(!end.value||c.dataset.date<=end.value);c.hidden=!ok;if(ok)count++;}const reverse=order.value==='desc';[...cards].sort((a,b)=>reverse?b.dataset.date.localeCompare(a.dataset.date):a.dataset.date.localeCompare(b.dataset.date)).forEach(c=>document.getElementById('events').append(c));document.getElementById('visible').textContent=count;}
controls.forEach(c=>{c.addEventListener('input',applyFilters);c.addEventListener('change',applyFilters)});
document.querySelectorAll('.asset').forEach(b=>b.addEventListener('click',()=>{document.getElementById('asset').value=b.dataset.key;document.getElementById('order').value='asc';applyFilters();document.getElementById('filters').scrollIntoView({behavior:'smooth',block:'start'});}));
document.getElementById('reset').addEventListener('click',()=>{controls.forEach(c=>c.value=c.id==='order'?'asc':'');applyFilters()});applyFilters();
'''

def render_html(events, info):
    themes=list(CATEGORIES)
    assets=distinct([a for e in events for a in e['assets']],asset_key)
    options=lambda values:''.join(f'<option value="{H(key)}">{H(label)}</option>' for key,label in values)
    body=[]
    for e in events:
        data={'date':e['published_date'],'themes':json.dumps([e['category']],ensure_ascii=False),'assets':json.dumps([asset_key(a) for a in e['assets']],ensure_ascii=False),'overlap':e['graph_overlap']['status'],'search':' '.join([e['id'],e['category'],*e['themes'],e['title_zh'],*e['facts'],*e['entities'],*[a['name']+' '+str(a.get('symbol') or '') for a in e['assets']],*[graph_label(n['path']) for n in e['graph_nodes']]]).lower()}
        attrs=' '.join(f'data-{k}="{H(v)}"' for k,v in data.items())
        body+=[f'<article class="card" id="{H(e["id"])}" {attrs}>',f'<div class="meta">{H(e["id"])} · 报道 {H(publication_display(e))} · 事件 {H(e["event_date"] or "未锁定")} · 精度 {H(precision_label(e["date_precision"]))}</div>',f'<h2>{H(e["title_zh"])}</h2>', '<div class="badges">'+''.join('<span class="badge">'+H(t)+'</span>' for t in [e['category'],*e['themes']])+f'<span class="badge {"same" if e["graph_overlap"]["status"]=="same_event" else ""}">{H(LABELS[e["graph_overlap"]["status"]])}</span></div>','<ul class="facts">'+''.join('<li>'+H(f)+'</li>' for f in e['facts'])+'</ul>']
        body+=['<div class="assets">']
        for a in e['assets']:
            identity=(a.get('symbol') or '代码未核')+' · '+(a.get('venue') or '场所未锁定')
            role='观察变量' if a.get('tradable') is False else ('标识已核' if a.get('identity_verified') and a.get('symbol') else '标识待核')
            body.append(f'<button type="button" class="asset" data-key="{H(asset_key(a))}">{H(a["name"])}<small>{H(identity)} · {H(role)}</small></button>')
        body+=['</div>','<div class="nodes">'+''.join(f'<a class="node" href="{H(local_href(n["path"]))}" title="{H(n["reason"])}">{H(graph_label(n["path"]))}</a>' for n in e['graph_nodes'])+'</div>']
        for s in e['sources']:
            body.append(f'<p class="source"><a href="{H(s["url"])}" target="_blank" rel="noopener">{H(s["title"])}</a><br><span class="small">{H(s["publisher"])} · {H(s.get("published_date") or "日期见原件")} · {H(s["role"])} · {H(s["language"])}</span></p>')
        body+=['<details><summary>时间、图谱重合与来源核读备注</summary>',f'<p class="note">{H(e["event_date_note"])}</p>',f'<p class="note">{H(e["graph_overlap"]["basis"])}</p>',f'<p class="note">{H(e.get("notes", ""))}</p>']
        for s in e['sources']:body.append(f'<p class="note">{H(s["publisher"])}：{H(s.get("verification_note",""))}；发布时间 {H(publication_display(s))}；精度 {H(precision_label(s.get("date_precision")))}；更新 {H(s.get("updated_at") or "未取得")}；核读 {H(s.get("verified_at_utc", "未记录"))}</p>')
        if e.get('curator_notes'):body.append('<p class="note">整理者注释（未进入公共news）：'+H('；'.join(e['curator_notes']))+'</p>')
        if e['merged_ids']:body.append('<p class="note">合并 '+H(','.join(e['merged_ids']))+'：'+H(e['dedup_rationale'])+'</p>')
        if e.get('existing_local_source'):body.append(f'<p><a href="{H(local_href(e["existing_local_source"]))}">既有本地原文</a></p>')
        body+=['</details></article>']
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Graph News Set · 2026.06—11</title><style>{STYLE}</style></head><body><main><section class="intro"><div class="eyebrow">FINANCIAL FOUNDATION · NEWS SET · 2026-11-17</div><h1>新闻、时间与具体对象</h1><p>{info['earliest_main_publication']}—{info['latest_main_publication']}的首批核读新闻。按日期浏览，点击对象可串起连续信息；原文事实与图谱关联分别保存在两个JSONL文件。</p><div class="stats"><div class="stat"><b>{len(events)}</b>去重新闻记录</div><div class="stat"><b>{info['source_urls']}</b>来源链接</div><div class="stat"><b>{info['graph_nodes']}</b>相关图节点</div><div class="stat"><b>{info['graph_overlap'].get('same_event',0)}</b>已入图同事件</div></div><p class="note">本批保存短事实、出处和已有本地原件链接。网页是本次核读版本；仅有日期的报道不能直接用于分钟级模拟。图内重合与交易身份均逐项标注；未收集行情、收益或组合。</p><p><a href="NEWS_SET.md">完整Markdown清单</a> · <a href="news.jsonl">公共新闻JSONL</a> · <a href="annotations.jsonl">关联注释JSONL</a> · <a href="manifest.json">范围与统计</a> · <a href="README.md">说明与复建</a></p></section><section id="filters" class="filters"><label id="query">搜索标题、事实、代码或节点<input id="query-input" type="search" placeholder="CoreWeave、日元、融资、黄金…"></label><label>主题<select id="theme"><option value="">全部主题</option>{options((t,t) for t in themes)}</select></label><label>对象／观察量<select id="asset"><option value="">全部对象</option>{options((asset_key(a),a['name']+' '+(a.get('symbol') or '')) for a in assets)}</select></label><label>图内状态<select id="overlap"><option value="">全部状态</option>{options(LABELS.items())}</select></label><label>起始报道日<input id="start" type="date"></label><label>截至报道日<input id="end" type="date"></label><label>排序<select id="order"><option value="asc">时间从早到晚</option><option value="desc">时间从晚到早</option></select></label><p class="small">显示 <b id="visible">{len(events)}</b> / {len(events)} 条 · <button type="button" id="reset">重置</button></p></section><div id="events">{''.join(body)}</div><footer>主要报道日期来自原页或明确记录的元数据；未声称全球首次披露时间或历史首发版本。静态校验，未做浏览器视觉验证。</footer></main><script>{SCRIPT.replace("'query'", "'query-input'")}</script></body></html>'''

def build():
    inputs,raw,events,decisions=load_events()
    info=stats(inputs,raw,events)
    news,annotations=split_records(events)
    for path,records in [(BASE/'news.jsonl',news),(BASE/'annotations.jsonl',annotations)]:
        path.write_text(''.join(json.dumps(e,ensure_ascii=False)+'\n' for e in records),encoding='utf-8')
    save(BASE/'manifest.json',info)
    (BASE/'NEWS_SET.md').write_text(render_md(events,info),encoding='utf-8')
    (BASE/'index.html').write_text(render_html(events,info),encoding='utf-8')
    overlap='、'.join(f'{LABELS[k]}{v}条' for k,v in info['graph_overlap'].items())
    text=f'''# Graph相关新闻集 · 2026-11-17

[按日期／对象浏览](index.html) · [完整清单](NEWS_SET.md)

范围按“2026.05之后”取2026-06-01起。首批{len(events)}条去重新闻记录，主要报道覆盖{info['earliest_main_publication']}—{info['latest_main_publication']}；{info['source_urls']}个来源链接、{info['graph_nodes']}个图谱入口。{overlap}。原始{len(raw)}条记录经显式合并去重，决定见[dedup_decisions.json](dedup_decisions.json)。

- `news.jsonl`保存新闻事实、主体、各来源和时间；`annotations.jsonl`保存同ID的标的、图谱关联、核读备注与整理者判断。后续共同新闻输入可从前者选取；分层改动见`curation.json`。
- 中文新闻保留中文原题；英文原文保留英文标题，中文概括由本次整理写出。这里保存核读短事实与链接，已有本地原件直接复用；没有新建全文或图片库。
- 发布日、事件日、更新时间和核读时间分别保存。网页是本次读取版本，不保证历史首发正文；日期精度与行情时点仍需在具体测试前核对。`not_found`表示本轮未检到同一事件。
- 股票、外汇、期货合约族与政策率、收益率、指数等观察量逐项区分；代码未核则留空。本批没有采集交易行情或形成组合。

可据此选择同标的连续新闻，制作带信息截止的事件判断、每周概率题或日度组合试验。后续两组需共享新闻、标的池、成交规则与成本；历史测试另核当时图谱可见范围。当前是节点引导的首批样本，尚无完整日度覆盖。

复建：在仓库根目录运行 `python materials/news_sets/20261117/build.py`；只验证用 `--validate-only`。原始核读记录在`collection/`，日期、源与图路径检查见[maintenance/validation.json](maintenance/validation.json)。离线页未做浏览器视觉验证。
'''
    (BASE/'README.md').write_text(text,encoding='utf-8')
    with (BASE/'news_index.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['id','published_date','event_date','title_zh','subjects','graph_overlap','source_urls'])
        for e in events:w.writerow([e['id'],e['published_date'],e['event_date'],e['title_zh'],'; '.join(a['name'] for a in e['assets']),e['graph_overlap']['status'],'; '.join(s['url'] for s in e['sources'])])
    return events, info

class Links(HTMLParser):
    def __init__(self):super().__init__();self.hrefs=[];self.ids=[];self.external_resources=[]
    def handle_starttag(self,tag,attrs):
        d=dict(attrs)
        if d.get('id'):self.ids.append(d['id'])
        if tag=='a' and d.get('href'):self.hrefs.append(d['href'])
        if tag in ('script','link','img') and (d.get('src') or d.get('href')):self.external_resources.append(d.get('src') or d.get('href'))

def validate():
    inputs,raw,events,decisions=load_events();issues=[];checks=[]
    def ck(name,ok,detail=None):
        checks.append({'check':name,'passed':bool(ok),'detail':detail})
        if not ok:issues.append(name)
    ck('unique event ids',len({e['id'] for e in events})==len(events))
    for e in events:
        prefix=e['id']+': '
        try:datetime.strptime(e['published_date'],'%Y-%m-%d');dateok='2026-06-01'<=e['published_date']<='2026-11-17'
        except (ValueError,TypeError):dateok=False
        ck(prefix+'main publication in range',dateok)
        ck(prefix+'nonempty neutral facts',bool(e['facts']) and all(isinstance(f,str) and f for f in e['facts']))
        ck(prefix+'opened source',any(s.get('access')=='page_read' for s in e['sources']))
        ck(prefix+'source urls',all(urlparse(s['url']).scheme in ['http','https'] and urlparse(s['url']).netloc for s in e['sources']))
        ck(prefix+'graph paths',all((REPO/n['path']).is_file() for n in e['graph_nodes']))
        ck(prefix+'known overlap status',e['graph_overlap']['status'] in LABELS)
        ck(prefix+'unverified symbols are empty',all(a.get('symbol') is None for a in e['assets'] if not a.get('identity_verified')))
        ck(prefix+'observer not falsely tradable',all(a.get('tradable') is not True for a in e['assets'] if a['instrument_type'] in ['policy_rate','yield','yield_benchmark','index','equity_index','rate_spread','statistics']))
        if e.get('existing_local_source'):ck(prefix+'existing local source path',(REPO/e['existing_local_source']).is_file())
    news=[json.loads(x) for x in (BASE/'news.jsonl').read_text().splitlines() if x]
    annotations=[json.loads(x) for x in (BASE/'annotations.jsonl').read_text().splitlines() if x]
    ck('news/annotation IDs match',[x['id'] for x in news]==[x['id'] for x in annotations]==[x['id'] for x in events])
    ck('public news excludes graph/target annotations',all(not ({'graph_nodes','graph_overlap','assets','category','theme','notes','curator_notes','source_review_notes','merged_record_details'} & set(x)) for x in news))
    ck('public source metadata excludes curator review',all(not ({'verification_note','version_note'} & set(s)) for n in news for s in n['sources']))
    ck('public news facts preserved',all(n['facts']==e['facts'] for n,e in zip(news,events)))
    parser=Links();parser.feed((BASE/'index.html').read_text())
    ck('HTML unique IDs',len(parser.ids)==len(set(parser.ids)))
    ck('HTML no external resource dependencies',not parser.external_resources)
    bad=[]
    for href in parser.hrefs:
        u=urlparse(href)
        if not u.scheme and u.path and not (BASE/unquote(u.path)).resolve().exists():bad.append(href)
        elif not u.path and u.fragment and u.fragment not in parser.ids:bad.append(href)
    ck('HTML local links',not bad,bad)
    ck('all event cards present',all(e['id'] in parser.ids for e in events))
    info=read(BASE/'manifest.json')
    ck('raw input hashes unchanged',all(digest(BASE/path)==sha for path,sha in info['input_sha256'].items()))
    result={'passed':not issues,'checks':checks,'issues':issues,'events':len(events),'source_urls':info['source_urls'],'graph_nodes':info['graph_nodes'],'html_sha256':digest(BASE/'index.html'),'browser_visual_verified':False,'external_source_facts_reaudited_by_builder':False}
    save(BASE/'maintenance/validation.json',result)
    print(json.dumps({k:v for k,v in result.items() if k!='checks'},ensure_ascii=False,indent=2))
    return not issues

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--validate-only',action='store_true');a=p.parse_args()
    if not a.validate_only:build()
    raise SystemExit(0 if validate() else 1)
