"""Build a single current-document reader with a fixed pre-batch Git diff."""
from pathlib import Path
from urllib.parse import urlsplit,unquote
from difflib import SequenceMatcher
from bs4 import BeautifulSoup,Tag,NavigableString
from markdown_it import MarkdownIt
import json,yaml,os,re,html,subprocess,tarfile,io
R=Path(__file__).resolve().parent;ROOT=R.parents[1];G=ROOT/'graph';O=R/'overlay'
run=json.loads((R/'run.json').read_text());baseline=json.loads((R/'baseline.json').read_text());M=MarkdownIt('commonmark',{'html':True}).enable('table')
raw=subprocess.check_output(['git','archive',baseline['commit'],'graph'],cwd=ROOT)
base={}
with tarfile.open(fileobj=io.BytesIO(raw)) as t:
 for f in t.getmembers():
  if f.isfile() and f.name.endswith('.md'):base[f.name.removeprefix('graph/')]=t.extractfile(f).read().decode()
paths=sorted(str(p.relative_to(O)) for p in O.rglob('*.md'));anchors={p:'doc-'+str(yaml.safe_load((O/p).read_text().split('---',2)[1])['id']) for p in paths}
E=lambda x:html.escape(str(x),quote=True)
def body(s):return s.split('---',2)[2] if s.startswith('---\n') else s
def render(rel,text):
 tokens=M.parse(body(text));origin=G/rel
 explicit=set(re.findall(r'\bid=[\"\']([^\"\']+)',body(text)));used=set(explicit)
 for i,t in enumerate(tokens):
  if t.type=='heading_open' and i+1<len(tokens):
   slug=re.sub(r'[^\w\- \u3400-\u9fff]','',tokens[i+1].content).lower().replace(' ','-')
   if slug and slug not in explicit:
    candidate=slug;n=1
    while candidate in used:n+=1;candidate=slug+'-'+str(n)
    used.add(candidate);t.attrSet('id',candidate)
 for t in tokens:
  for c in [t]+(t.children or []):
   attr='src' if c.type=='image' else 'href';raw=c.attrGet(attr)
   if not raw:continue
   u=urlsplit(raw)
   if u.scheme or u.netloc:continue
   target=Path(os.path.abspath(origin.parent/unquote(u.path))) if u.path else origin
   key=str(target.relative_to(G)) if target.is_relative_to(G) else None
   if attr=='href' and key in anchors:dest='#'+anchors[key]+('--'+u.fragment if u.fragment else '')
   else:dest=os.path.relpath(O/key if key and (O/key).exists() else target,R)+('#'+u.fragment if u.fragment else '')
   c.attrSet(attr,dest)
   if c.type=='image':c.attrSet('loading','lazy')
 s=M.renderer.render(tokens,M.options,{})
 return re.sub(r'(<(?:a|span|h[1-6])\b[^>]*?\bid=["\'])([^"\']+)',lambda m:m[1]+anchors[rel]+'--'+m[2],s)
def rewrite(soup,old,new):
 a=old.get_text();b=new.get_text();spans=[(j1,j2) for op,i1,i2,j1,j2 in SequenceMatcher(None,a,b,autojunk=False).get_opcodes() if op!='equal' and j1<j2]
 if not spans:new['class']=new.get('class',[])+['diff-mod'];return
 offset=0
 for node in list(new.find_all(string=True)):
  text=str(node);start=offset;offset+=len(text);cuts=[(max(a,start)-start,min(b,offset)-start) for a,b in spans if a<offset and b>start]
  if not cuts:continue
  pos=0
  for a,b in cuts:
   if pos<a:node.insert_before(NavigableString(text[pos:a]))
   tag=soup.new_tag('span',attrs={'class':'diff-mod'});tag.string=text[a:b];node.insert_before(tag);pos=b
  if pos<len(text):node.insert_before(NavigableString(text[pos:]))
  node.extract()
def diff(rel,text):
 fresh=render(rel,text)
 if rel not in base:return '<p class="diff-add">新增整篇</p><div class="diff-add new-entry">'+fresh+'</div>'
 old=BeautifulSoup(render(rel,base[rel]),'html.parser');new=BeautifulSoup(fresh,'html.parser');a=[x for x in old.contents if isinstance(x,Tag)];b=[x for x in new.contents if isinstance(x,Tag)];removed=[]
 for op,i1,i2,j1,j2 in SequenceMatcher(None,list(map(str,a)),list(map(str,b)),autojunk=False).get_opcodes():
  if op=='equal':continue
  before=a[i1:i2];after=b[j1:j2]
  for x in before:
   for tag in [x]+list(x.find_all(True)):tag.attrs.pop('id',None)
   for tag in x.select('a[href^="#"]'):
     for key,ns in anchors.items():
      href=tag['href']
      if href=='#'+ns or href.startswith('#'+ns+'--'):
       tag['href']=os.path.relpath(G/key,R)+('#'+href.split('--',1)[1] if '--' in href else '');break
   removed.append(str(x))
  paired=min(len(before),len(after)) if op=='replace' else 0
  for i,x in enumerate(after):
   if i<paired and x.name==before[i].name:rewrite(new,before[i],x)
   else:x['class']=x.get('class',[])+['diff-add']
 retired='<details class="deleted"><summary>删除／替换前内容</summary><div class="diff-remove">'+''.join(removed)+'</div></details>' if removed else ''
 return str(new)+retired
labels={'concept':'概念','subconcept':'子概念','relation':'关系','subrelation':'子关系','event':'事件分析','source':'来源记录'}
catalog=json.loads((R/'current_index.json').read_text());node_by_id={x['id']:x for k in ['concepts','mechanisms'] for g in catalog[k] for x in g['items']}
def parent_link(ident):
 item=node_by_id[ident];rel=item['path'].removeprefix('../');dest='#'+anchors[rel] if rel in anchors else os.path.relpath(G/rel,R)
 return '<a href="'+E(dest)+'">'+E(item['name'])+'</a>'
files={};cases=[];counts={}
for a in run['articles']:
 if a['status']!='adopted':continue
 p=R/'articles'/str(a['article_id'])/'delivery.json'
 if not p.exists():continue
 d=json.loads(p.read_text());links=[]
 if isinstance(d.get('summary'),list):d['summary']='；'.join(d['summary'])
 for f in d['files']:
  if f['path'] not in anchors:continue
  files[f['path']]=f;links.append(f'<li>{"新增" if f["operation"]=="new" else "修改"} · {labels[f["entry_kind"]]} <a href="#{anchors[f["path"]]}">{E(f["title"])}</a>：{E(f["why"])}</li>')
 audit=R/'articles'/str(a['article_id'])/'audit.md';review=f'<a href="articles/{a["article_id"]}/audit.md">独立审阅</a>' if audit.exists() else '审阅中'
 cases.append(f'<section id="article-{a["article_id"]}"><h2>#{a["rank"]:03} {E(a["title"].strip())}</h2><p>{E(d.get("summary",""))} · {review}</p><ul>{"".join(links)}</ul></section>')
docs=[]
for rel in paths:
 text=(O/rel).read_text();m=yaml.safe_load(text.split('---',2)[1]);kind='subconcept' if m['type']=='concept' and m.get('parent_ids') else 'concept' if m['type']=='concept' else 'subrelation' if m['type']=='mechanism' and m.get('parent_ids') else 'relation' if m['type']=='mechanism' else 'source' if m['type']=='source_note' else 'event'
 parent='父项：'+'、'.join(parent_link(x) for x in m.get('parent_ids',[])) if m.get('parent_ids') else ''
 docs.append(f'<details class="document" id="{anchors[rel]}"><summary><span>{"新增" if rel not in base else "修改"} · {labels[kind]}</span><strong>{E(m["title"])}</strong><small>{E(m["id"])}</small><span class="toggle"></span></summary><div class="doc"><p>{parent} <a href="{E("overlay/"+rel)}">Markdown制作稿</a></p>{diff(rel,text)}</div></details>')
css='''*{box-sizing:border-box}body{margin:0;background:#f6f4ee;color:#253a32;font:16px/1.8 system-ui,"Noto Sans CJK SC",sans-serif}main{max-width:1180px;margin:auto;padding:40px 24px}h1{font-size:36px}h2{font-size:24px}a{color:#246f63;overflow-wrap:anywhere}section{margin:40px 0}.legend{display:flex;gap:16px;flex-wrap:wrap}.legend span{padding:4px 10px}.diff-add{color:#17603d;background:#eaf5ec}.diff-add a{color:inherit}.diff-mod{color:#8b4200;background:#ffedcf}.diff-remove{color:#9d303b;background:#fdeef0;padding:12px;text-decoration:line-through}.diff-remove a{color:inherit}.deleted{border:1px solid #dcadb4;margin:24px 0;padding:10px}.deleted>summary{color:#9d303b}.new-entry{border-left:3px solid #398552;padding:12px}.document{background:#fffdf7;border:1px solid #d4ded5;margin:18px 0}.document>summary{display:flex;gap:14px;flex-wrap:wrap;align-items:baseline;padding:18px;cursor:pointer}.document>summary span,.document small{font-size:12px}.document strong{font-size:21px}.toggle::after{content:"展开全文"}.document[open]>summary .toggle::after{content:"收起全文"}.doc{padding:0 24px 24px;overflow-wrap:anywhere}.doc h1{font-size:28px}.doc h2{font-size:23px}img{max-width:100%;height:auto}table{display:block;overflow:auto;max-width:100%;border-collapse:collapse}th,td{padding:8px;border:1px solid #cdd8d0}pre{overflow:auto}blockquote{border-left:3px solid #bfd0c3;padding-left:16px;margin-left:0}.unchanged{border:1px solid #ccd5ce}@media(max-width:600px){main{padding:24px 12px}.doc{padding:0 14px 18px}h1{font-size:28px}}'''
adopted=sum(a['status']=='adopted' for a in run['articles'])
metas={rel:yaml.safe_load((O/rel).read_text().split('---',2)[1]) for rel in paths}
node_new=sum(rel not in base and m['type'] in ['concept','mechanism'] for rel,m in metas.items());node_update=sum(rel in base and m['type'] in ['concept','mechanism'] for rel,m in metas.items());event_count=sum(m['type']=='analysis_note' for m in metas.values());source_count=sum(m['type']=='source_note' for m in metas.values())
new_kinds={k:0 for k in ['concept','subconcept','relation','subrelation']}
for rel,m in metas.items():
 if rel in base or m['type'] not in ['concept','mechanism']:continue
 k=('subconcept' if m.get('parent_ids') else 'concept') if m['type']=='concept' else ('subrelation' if m.get('parent_ids') else 'relation')
 new_kinds[k]+=1
new_breakdown='、'.join(f'{labels[k]}{n}个' for k,n in new_kinds.items())
page=f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>前63篇补齐 · 33篇制作报告</title><style>{css}</style><main><h1>前63篇：补齐未制作的33篇</h1><p>采用 {adopted}/33 篇；正式graph保持275节点，制作稿尚未整合。新增{node_new}节点（{new_breakdown}）、修改{node_update}个已有节点，事件{event_count}篇、来源记录{source_count}份。对照固定Git基线 {baseline["commit"][:7]}（2026-11-18制作前）。</p><div class="legend"><span class="diff-add">绿色：新增</span><span class="diff-mod">橙色：改写</span><span class="diff-remove">红色：删除／替换前原文，默认折叠</span><span class="unchanged">原色：未改</span></div><p><a href="SELECTION.md">本批选文</a> · <a href="LOG.md">进度</a> · <a href="#documents">完整制作稿</a></p>{"".join(cases)}<section id="documents"><h2>唯一维护位置的完整稿</h2>{"".join(docs)}</section></main></html>'
reader_script='''<script>function reveal(hash){let t;try{t=document.getElementById(decodeURIComponent(hash.slice(1)))}catch{return}if(!t)return;for(let d=t.closest('details');d;d=d.parentElement?.closest('details'))d.open=true}document.addEventListener('click',e=>{const a=e.target.closest('a[href^="#"]');if(a)reveal(a.getAttribute('href'))});window.addEventListener('hashchange',()=>reveal(location.hash));reveal(location.hash);</script>'''
page=page.replace('</html>',reader_script+'</html>')
(R/'报告.html').write_text(page)
(R/'report_counts.json').write_text(json.dumps({'articles':33,'adopted':adopted,'documents':len(paths),'new_documents':sum(p not in base for p in paths),'modified_documents':sum(p in base for p in paths),'new_nodes':node_new,'new_node_types':new_kinds,'updated_nodes':node_update,'events':event_count,'sources':source_count},ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'adopted':adopted,'documents':len(paths)}))
