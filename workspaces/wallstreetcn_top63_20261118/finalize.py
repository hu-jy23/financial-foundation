"""Coordinator-only: finalize reviewed documents and remove temporary merge inputs."""
from pathlib import Path
import hashlib,json,shutil
W=Path(__file__).resolve().parent
run=json.loads((W/'run.json').read_text())
assert len(run['articles'])==33 and all(a['status']=='adopted' for a in run['articles'])
validation=json.loads((W/'validation.json').read_text())
assert validation['passed'] and validation['adopted']==33 and validation['formal_graph_unchanged']
counts=json.loads((W/'report_counts.json').read_text());assert counts['adopted']==33
proof=json.loads((W/'contribution_proof.json').read_text())
for a in run['articles']:
 folder=W/'articles'/str(a['article_id']);p=folder/'delivery.json';delivery=json.loads(p.read_text())
 assert (folder/'audit.json').exists() and (folder/'revision.md').exists()
 for f in delivery['files']:
  assert f['path'] in proof
  target=W/'overlay'/f['path'];assert target.is_file()
  f['draft_path']='../../overlay/'+f['path']
 p.write_text(json.dumps(delivery,ensure_ascii=False,indent=2)+'\n')
 if (folder/'drafts').exists():shutil.rmtree(folder/'drafts')
 for name in ['base.json','merge_overrides.json']:(folder/name).unlink(missing_ok=True)
run['status']='complete';run['formal_graph_modified']=False
(W/'run.json').write_text(json.dumps(run,ensure_ascii=False,indent=2)+'\n')
manifest={str(p.relative_to(W/'overlay')):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((W/'overlay').rglob('*.md'))}
(W/'adopted_manifest.json').write_text(json.dumps({'articles':33,'documents':len(manifest),'sha256':manifest},ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'articles':33,'canonical_documents':len(manifest),'temporary_drafts_removed':True}))
