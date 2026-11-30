"""Validate the partial batch graph without changing the formal graph."""
from pathlib import Path
from functools import lru_cache
from urllib.parse import urlsplit,unquote
from collections import Counter
from markdown_it import MarkdownIt
from bs4 import BeautifulSoup
import json,hashlib,os,re,yaml
R=Path(__file__).resolve().parent;ROOT=R.parents[1];G=ROOT/'graph';O=R/'overlay'
run=json.loads((R/'run.json').read_text());index=json.loads((R/'current_index.json').read_text());baseline=json.loads((R/'baseline.json').read_text())
issues=[];checks=0;coverage=0;seen_ids={};parser=MarkdownIt('commonmark',{'html':True}).enable('table')
concepts={x['id']:x for g in index['concepts'] for x in g['items']};relations={x['id']:x for g in index['mechanisms'] for x in g['items']};nodes={**concepts,**relations}
@lru_cache(None)
def text(p):return p.read_text()
def meta(p):return yaml.safe_load(text(p).split('---',2)[1])
def resolve(path):
 if path.is_relative_to(G):
  overlay=O/path.relative_to(G)
  if overlay.exists():return overlay
 return path
@lru_cache(None)
def anchors(p):
 s=text(p);heads=re.findall(r'^#{1,6}\s+(.+?)\s*#*$',s,re.M)
 return set(re.findall(r'(?:id|name)=["\']([^"\']+)',s))|{re.sub(r'[^\w\-\s\u3400-\u9fff]','',h.lower()).replace(' ','-') for h in heads}
def check_url(raw,origin):
 global checks
 u=urlsplit(raw)
 if u.scheme or u.netloc:return
 checks+=1;target=resolve(Path(os.path.abspath(origin.parent/unquote(u.path))) if u.path else origin)
 if not target.exists():issues.append({'missing':raw,'from':str(origin.relative_to(ROOT))});return
 if u.fragment and target.suffix=='.md' and unquote(u.fragment) not in anchors(target):issues.append({'fragment':raw,'from':str(origin.relative_to(ROOT))})
for p in sorted(O.rglob('*.md')):
 rel=str(p.relative_to(O));m=meta(p);origin=G/rel
 if m['id'] in seen_ids:issues.append({'duplicate_id':m['id'],'files':[seen_ids[m['id']],rel]})
 seen_ids[m['id']]=rel
 if m['type'] in ['concept','mechanism']:
  if m['id'] not in nodes:issues.append({'unregistered':m['id']})
 for key,allowed in [('node_ids',concepts),('related_mechanism_ids',relations),('parent_ids',concepts if m['type']=='concept' else relations)]:
  for ident in m.get(key,[]):
   if ident not in allowed:issues.append({'unknown_id':ident,'file':rel,'field':key})
 for lg in m.get('logic_groups',[]):
  if lg['anchor'] not in anchors(p):issues.append({'logic_anchor':lg['anchor'],'file':rel})
  for ident in lg.get('node_ids',[]):
   if ident not in concepts:issues.append({'unknown_logic_node':ident,'file':rel})
 for token in parser.parse(re.sub(r'\\\((?:.|\n)*?\\\)|\\\[(?:.|\n)*?\\\]', '', text(p))):
  for child in [token]+(token.children or []):
   url=child.attrGet('href') or child.attrGet('src')
   if url:check_url(url,origin)
 before=G/rel
 if before.exists():
  old=meta(before)
  if old.get('draft_author')!=m.get('draft_author'):issues.append({'original_author_changed':rel})
  lost=set(old.get('source_ids',[]))-set(m.get('source_ids',[]))
  if lost:issues.append({'old_sources_lost':rel,'ids':sorted(lost)})
for a in run['articles']:
 if a['status']!='adopted':continue
 d=json.loads((R/'articles'/str(a['article_id'])/'delivery.json').read_text())
 for f in d['files']:
  p=O/f['path'];m=meta(p)
  if any(m.get(k)!=f[k] for k in ['id','type','title']):issues.append({'delivery_identity':f['path']})
  if f['entry_kind'] in ['subconcept','subrelation'] and (not m.get('parent_ids') or m.get('parent_ids')!=f.get('parent_ids')):issues.append({'delivery_parent':f['path']})
 for c in d.get('coverage',[]):
  for path in c.get('paths',[c['path']] if c.get('path') else []):coverage+=1;check_url(path,G/'placeholder.md')
# Parent ancestry must remain acyclic in the composed graph.
def check_ancestry(ident,trail):
 if ident in trail:
  issues.append({'parent_cycle':list(trail)+[ident]});return
 for parent in nodes[ident].get('parent_ids',[]):
  if parent in nodes:check_ancestry(parent,trail+(ident,))
for ident in nodes:check_ancestry(ident,())
# Preserve all adopted contributions on pages shared by multiple articles.
proof_path=R/'contribution_proof.json'
proof=json.loads(proof_path.read_text()) if proof_path.exists() else {}
for a in run['articles']:
 if a['status']!='adopted':continue
 article=R/'articles'/str(a['article_id']);delivery=json.loads((article/'delivery.json').read_text())
 for f in delivery['files']:
  draft=article/f['draft_path']
  if not draft.exists():continue
  m=meta(draft);entry=proof.setdefault(f['path'],{'source_ids':[],'article_ids':[]})
  entry['source_ids']=sorted(set(entry['source_ids'])|set(m.get('source_ids',[])))
  entry['article_ids']=sorted(set(entry['article_ids'])|{a['article_id']})
for rel,entry in proof.items():
 p=O/rel
 if p.exists():
  lost=set(entry['source_ids'])-set(meta(p).get('source_ids',[]))
  if lost:issues.append({'adopted_sources_lost':rel,'ids':sorted(lost)})
proof_path.write_text(json.dumps(proof,ensure_ascii=False,indent=2)+'\n')
formal_changes=[]
for rel,sha in baseline['files'].items():
 p=G/rel
 if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest()!=sha:formal_changes.append(rel)
new_formal=[str(p.relative_to(G)) for p in G.rglob('*') if p.is_file() and str(p.relative_to(G)) not in baseline['files']]
if formal_changes or new_formal:issues.append({'formal_graph_changed':formal_changes,'new_files':new_formal})
report=R/'报告.html'
if report.exists():
 soup=BeautifulSoup(report.read_text(),'html.parser');ids=[x['id'] for x in soup.select('[id]')];known=set(ids)
 if len(known)!=len(ids):issues.append('Duplicate report IDs')
 for e in soup.select('[href],[src]'):
  url=e.get('href',e.get('src'));u=urlsplit(url)
  if u.scheme or u.netloc:continue
  if u.path and not (R/unquote(u.path)).exists():issues.append({'report_missing':url})
  if not u.path and u.fragment and unquote(u.fragment) not in known:issues.append({'report_anchor':url})
result={'target_articles':33,'adopted':sum(a['status']=='adopted' for a in run['articles']),'proposed_nodes':len(nodes)-275,'overlay_documents':len(list(O.rglob('*.md'))),'links_checked':checks,'coverage_references':coverage,'formal_graph_unchanged':not formal_changes and not new_formal,'issues':issues,'passed':not issues}
(R/'validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps(result,ensure_ascii=False,indent=2));raise SystemExit(0 if result['passed'] else 1)
