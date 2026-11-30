"""Coordinator-only staging: merge reviewed drafts into the batch overlay."""
from pathlib import Path
from collections import Counter
import json,sys,subprocess,tempfile,yaml,hashlib
R=Path(__file__).resolve().parent;ROOT=R.parents[1];G=ROOT/'graph';O=R/'overlay'
def read_json(p):return json.loads(p.read_text())
def save(p,d):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')
def metadata(text):return yaml.safe_load(text.split('---',2)[1])
def current(rel):
 p=O/rel
 return p if p.exists() else G/rel

def refresh_index():
 idx=read_json(G/'00_start/catalog_index.json');flat={x['id']:x for k in ['concepts','mechanisms'] for group in idx[k] for x in group['items']}
 for p in sorted(O.rglob('*.md')):
  m=metadata(p.read_text())
  if m['type'] not in ['concept','mechanism']:continue
  kind='concepts' if m['type']=='concept' else 'mechanisms';ident=m['id'];rel=str(p.relative_to(O));item=flat.get(ident)
  if item is None:
   group=next((g for g in idx[kind] if g['code']=='TOP63_PENDING'),None)
   if group is None:group={'code':'TOP63_PENDING','title':'本批待整合条目','items':[]};idx[kind].append(group)
   item={'id':ident,'scope':m['title'],'priority':'P1','selection_status':'proposed_step2'};group['items'].append(item);flat[ident]=item
  item.update(name=m['title'],path='../'+rel,planned_path='../'+rel,status='pending')
  for key in ['parent_ids','parent_relation','node_ids','related_mechanism_ids','logic_groups']:
   if key in m:item[key]=m[key]
 for kind in ['concepts','mechanisms']:
  items=[x for g in idx[kind] for x in g['items']];idx['counts'][kind].update(groups=len(idx[kind]),items=len(items),complete=sum(x.get('status')=='complete' for x in items),pending=sum(x.get('status')=='pending' for x in items))
 idx['workspace_only']=True;save(R/'current_index.json',idx)

def update_log():
 run=read_json(R/'run.json');counts=Counter(x['status'] for x in run['articles']);n=sum(1 for p in O.rglob('*.md') if metadata(p.read_text())['type'] in ['concept','mechanism'] and not (G/p.relative_to(O)).exists())
 active=sum(counts[k] for k in ['proposing','writing','reviewing','revising']);docs=len(list(O.rglob('*.md')))
 (R/'LOG.md').write_text(f"# 前63篇补齐\n\n范围33篇、214处图片。完成{counts['adopted']}/33篇，制作与审阅{active}篇，待开始{counts['pending']}篇；新增{n}节点，共{docs}份制作稿。\n\n正式graph保持275节点，尚未整合。\n")

def integrate(aid):
 a=R/'articles'/str(aid);delivery=read_json(a/'delivery.json')
 if delivery.get('review_status')=='adopted':
  print(json.dumps({'article':aid,'status':'already_adopted'}));return
 base=read_json(a/'base.json');prepared=[]
 for f in delivery['files']:
  if f['operation'] not in ['new','update']:continue
  rel=f['path'];s=(a/f['draft_path']).read_text();m=metadata(s)
  for k in ['id','type','title']:assert m[k]==f[k],(rel,k)
  for k in ['parent_ids','parent_relation','node_ids','related_mechanism_ids','logic_groups']:
   if k in f:assert (f[k] or [])==(m.get(k) or []),(rel,k)
  target=current(rel)
  if f['operation']=='new':assert not target.exists(),('new collision',rel)
  else:
   assert target.exists() and metadata(target.read_text())['id']==m['id'];original=base[rel]
   if target.read_text()!=original:
    with tempfile.TemporaryDirectory(prefix='top63-merge-') as td:
     paths=[Path(td)/n for n in ['ours','base','theirs']]
     for p,text in zip(paths,[target.read_text(),original,s]):p.write_text(text)
     result=subprocess.run(['git','merge-file','-p',*map(str,paths)],capture_output=True,text=True)
     if result.returncode:
      override_path=a/'merge_overrides.json';override=read_json(override_path).get(rel) if override_path.exists() else None
      if not override:raise ValueError('Three-way conflict '+rel+'\n'+result.stdout[:2500])
      assert override['current_sha256']==hashlib.sha256(target.read_bytes()).hexdigest(),('stale merge resolution',rel)
      assert override['draft_sha256']==hashlib.sha256((a/f['draft_path']).read_bytes()).hexdigest(),('draft changed after merge resolution',rel)
      s=override['content'];assert not any(marker in s for marker in ['<<<<<<<','>>>>>>>']),('unresolved merge',rel)
     else:s=result.stdout
  prepared.append((rel,s))
 for rel,s in prepared:p=O/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(s.rstrip()+'\n')
 delivery['review_status']='adopted';delivery['reviewed_by']='/root';save(a/'delivery.json',delivery)
 run=read_json(R/'run.json')
 for t in run['articles']:
  if t['article_id']==int(aid):t['status']='adopted';t['files']=len(prepared)
 save(R/'run.json',run);refresh_index();update_log();print(json.dumps({'article':aid,'adopted_files':len(prepared)}))
if __name__=='__main__':
 if sys.argv[1]=='index':refresh_index()
 elif sys.argv[1]=='status':update_log()
 elif sys.argv[1]=='integrate':integrate(int(sys.argv[2]))
