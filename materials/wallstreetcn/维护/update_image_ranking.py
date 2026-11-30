"""Refresh the image-ranked reading list from local materials and formal integration records."""
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import quote
import argparse,json,html,re,os
ROOT=Path(__file__).resolve().parents[3]
LIB=ROOT/'materials/wallstreetcn'
SCALE=ROOT/'workspaces/wallstreetcn_scaling'
p=argparse.ArgumentParser();p.add_argument('--updated-on',default=datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat());args=p.parse_args()
manifest=json.loads((LIB/'维护/manifest.json').read_text());batch=json.loads((SCALE/'formal_integration.json').read_text());run=json.loads((SCALE/'revision/run.json').read_text())
assert batch['status']=='integrated'
done={}
for t in run['tasks']:
 if t['status']!='revised':continue
 d=json.loads((ROOT/t['delivery']).read_text());event=next(f for f in d['files'] if f['entry_kind']=='event')
 assert (ROOT/'graph'/event['path']).is_file()
 done[int(t['article_id'])]=event['path']
articles=sorted(manifest['articles'],key=lambda a:(a['images'],a['page_display_time'][:10],a['article_id']),reverse=True)
staged={}
top63=ROOT/'workspaces/wallstreetcn_top63_20261118'
if (top63/'run.json').exists():
 for a in json.loads((top63/'run.json').read_text())['articles']:
  if a['status']!='adopted' or a['article_id'] in done:continue
  delivery=json.loads((top63/'articles'/str(a['article_id'])/'delivery.json').read_text())
  assert delivery['review_status']=='adopted'
  assert all((top63/'overlay'/f['path']).is_file() for f in delivery['files'])
  staged[a['article_id']]=True
ids={a['article_id'] for a in articles};assert set(done)<=ids and len(done)==batch['articles']
old=LIB/'按图片数量排序.md'
if old.exists():
 before=[int(m[1]) for m in re.finditer(r'^\| \d+ \|.*?\| (\d{7}) \|',old.read_text(),re.M)]
 assert not before or before==[a['article_id'] for a in articles],'Ordering changed; inspect material metadata before renumbering'
E=lambda s:html.escape(str(s),quote=True)
rows=[];md=[]
for rank,a in enumerate(articles,1):
 complete=a['article_id'] in done;ready=a['article_id'] in staged;code=1 if complete else 2 if ready else 0;state='已接入graph' if complete else '已制作 · 待整合' if ready else '未制作';url=quote(a['path'],safe='/');day=a['page_display_time'][:10];result=f'../../workspaces/{"wallstreetcn_scaling" if complete else "wallstreetcn_top63_20261118"}/报告.html#article-{a["article_id"]}'
 assert (LIB/a['path']).is_file()
 badge=f'<span style="color:{"#167044" if complete else "#245e9c"};font-weight:600">{"🟢" if complete else "🔵"} {state}</span>' if code else '未制作'
 if code:badge+=f' · [成品]({result})'
 md.append(f'| {rank:03} | {a["images"]} | [{a["title"].strip()}]({url}) | {a["category"]} | {day} | {a["article_id"]} | {badge} |')
 result_link=f'<a class="result" href="{E(result)}">查看成品</a>' if code else ''
 rows.append(f'<tr class="{"done" if complete else "staged" if ready else "todo"}" data-done="{code}" data-date="{day}"><td>{rank:03}</td><td>{a["images"]}</td><td><a href="{E(url)}">{E(a["title"].strip())}</a><small>{a["article_id"]}</small></td><td>{E(a["category"])}</td><td>{day}</td><td>{E(a.get("byline") or "—")}</td><td><span class="badge">{state}</span>{result_link}</td></tr>')
count=len(articles);completed=len(done);prepared=len(staged);remaining=count-completed-prepared;images=sum(a['images'] for a in articles)
intro=f'共{count}篇，正文图片引用{images}处；已制作并正式接入graph **{completed}篇**，已制作待整合 **{prepared}篇**，未制作 **{remaining}篇**。更新日期：{args.updated_on}。'
text='# 华尔街见闻文章：按正文图片数量降序\n\n'+intro+'\n\n[打开彩色筛选版](按图片数量排序.html)：绿色表示已接入graph，蓝色表示已制作待整合，可筛选状态及起始日期。保留全部文章和原序号，按本地正文图片引用次数降序；同图数按页面显示日期、文章ID降序。同篇重复图片分别计次，图片化表格计入。\n\n状态依据正式接入清单与本批独立审阅后的采用记录；下载和其他试验中的引用不算完成。文章链接打开原文，“成品”链接进入对应报告。\n\n| 序号 | 图数 | 文章 | 主题 | 页面日期 | 文章ID | 制作状态 |\n| ---: | ---: | --- | --- | --- | --- | --- |\n'+'\n'.join(md)+'\n'
old.write_text(text)
css='''*{box-sizing:border-box}body{margin:0;background:#f6f7f9;color:#25313b;font:15px/1.7 system-ui,"Noto Sans CJK SC",sans-serif}main{max-width:1500px;margin:auto;padding:34px 24px}h1{font-size:28px;margin:0 0 12px}a{color:#245d83;text-underline-offset:3px}p{margin:10px 0}.legend{color:#52606c}.dot{color:#167044;font-weight:600}.filters{display:flex;gap:14px;flex-wrap:wrap;align-items:center;background:white;padding:16px;margin:22px 0 10px;border:1px solid #dce2e6;border-radius:8px}input,select{font:inherit;padding:6px 9px;border:1px solid #bdc8d0;border-radius:4px}input[type=search]{width:300px;max-width:100%}.table{overflow:auto;border:1px solid #dce2e6;background:white}table{width:100%;border-collapse:collapse}th,td{border-bottom:1px solid #dde4e8;text-align:left;padding:10px 12px;vertical-align:top}th{background:#eaf0f4;white-space:nowrap}td:nth-child(1),td:nth-child(2),td:nth-child(5){white-space:nowrap}td:nth-child(3){min-width:300px}td:nth-child(7){min-width:155px}small{display:block;color:#73808a;font-size:12px}.done{background:#e8f5ed}.done td:first-child{border-left:4px solid #248353}.done td:nth-child(3)>a,.done .badge{color:#14683e}.done .badge{font-weight:650}.staged{background:#eaf2fc}.staged td:first-child{border-left:4px solid #3678bb}.staged .badge{color:#245e9c;font-weight:650}.todo .badge{color:#677580}.result{display:block;font-size:13px}tr[hidden]{display:none}#count{color:#52606c;margin:10px 0}@media(max-width:600px){main{padding:22px 12px}h1{font-size:23px}.filters{align-items:stretch;flex-direction:column}input[type=search]{width:100%}}'''
script='''const rows=[...document.querySelectorAll('tbody tr')], state=document.querySelector('#state'), search=document.querySelector('#search'), since=document.querySelector('#since');function apply(){let n=0,d=0,p=0;for(const r of rows){const hit=(state.value==='all'||r.dataset.done===state.value)&&(!since.value||r.dataset.date>=since.value)&&r.textContent.toLowerCase().includes(search.value.trim().toLowerCase());r.hidden=!hit;if(hit){n++;d+=Number(r.dataset.done==='1');p+=Number(r.dataset.done==='2')}}document.querySelector('#count').textContent=`当前显示 ${n} 篇：已接入 ${d} 篇，待整合 ${p} 篇，未制作 ${n-d-p} 篇。序号保留原清单位置。`}for(const e of [state,search,since])e.addEventListener('input',apply);apply();'''
page=f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>华尔街见闻 · 图片数量排序与制作进度</title><style>{css}</style></head><body><main><h1>华尔街见闻：按图片数量排序</h1><p>共 {count} 篇 · 已接入 {completed} 篇 · 待整合 {prepared} 篇 · 未制作 {remaining} 篇 · 更新于 {args.updated_on}</p><p class="legend"><span class="dot">绿色：已制作并接入正式graph</span>；<span style="color:#245e9c">蓝色：已制作、已审阅，待整合</span>；白色：未制作。图片数量沿用本地原文，序号与旧清单一致。</p><p><a href="按图片数量排序.md">Markdown清单</a> · <a href="index.html">材料库</a> · <a href="../../workspaces/wallstreetcn_scaling/报告.html">已完成30篇的制作报告</a></p><div class="filters"><label>制作状态 <select id="state"><option value="all">全部 {count} 篇</option><option value="0">未制作 {remaining} 篇</option><option value="1">已接入 {completed} 篇</option><option value="2">待整合 {prepared} 篇</option></select></label><label>起始日期 <input type="date" id="since" aria-label="起始日期"></label><input id="search" type="search" placeholder="搜索标题、主题、署名或ID" aria-label="搜索文章"></div><p id="count" aria-live="polite"></p><div class="table"><table><thead><tr><th>原序号</th><th>图数 ↓</th><th>文章</th><th>主题</th><th>页面日期</th><th>网页署名</th><th>制作状态</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div><p class="legend">绿色依据正式接入记录，蓝色依据本批逐篇审阅及采用记录；下载或在其他试验中引用不算完成。页面日期沿用本地版本，不代表原研报首次公开时间。</p></main><script>{script}</script></body></html>'''
(LIB/'按图片数量排序.html').write_text(page)
print(json.dumps({'articles':count,'completed':completed,'staged':prepared,'remaining':remaining,'image_occurrences':images},ensure_ascii=False))
