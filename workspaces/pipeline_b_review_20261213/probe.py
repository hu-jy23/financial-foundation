"""Run the existing Pipeline B scripts against disposable inputs only."""
import importlib.util, json, sys, io, contextlib, tempfile
from pathlib import Path
base = Path(__file__).resolve().parents[3]/'wt-recent'
tools = base/'workspaces/recent_expectations_20261202/tools'
def load(name):
    spec=importlib.util.spec_from_file_location(name,tools/(name+'.py'))
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
day='2026-12-12'
def run(mod, *args):
    old=sys.argv
    stream=io.StringIO()
    try:
        sys.argv=[mod.__name__,*args]
        with contextlib.redirect_stdout(stream),contextlib.redirect_stderr(stream):
            try: mod.main()
            except SystemExit as e:
                if e.code: stream.write(str(e.code))
    finally: sys.argv=old
    return stream.getvalue().strip()
def read(p): return json.loads(p.read_text())
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp)
    c=load('commit_deep_read')
    v=load('validate_fast_graph')
    c.JOBS=root/'jobs'
    c.RECENT=v.RECENT=root/'recent'
    out=c.JOBS/'out/deep_read'
    manifest=c.JOBS/'deep_read'/day
    for d in [out,manifest,c.JOBS/'wscn',c.RECENT/'nodes']:
        d.mkdir(parents=True)
    (c.RECENT/'shocks.jsonl').write_text('')
    (manifest/'manifest.json').write_text(json.dumps({'selected':[{'id':str(i)} for i in range(1,7)]}))
    props=c.RECENT/'proposals'
    for label in ('A','B'):
        ex=dict(exp_id='test',node='CoreWeave',node_type='对象',type='共识与目标',as_of=day,metric=label)
        blocks={'EXPECTATIONS':ex,'SLOW_UPDATES':{'update_id':label},'PROPOSALS':{'proposal_id':label,'target_name':'test'}}
        (out/(day+'.md')).write_text(''.join('```jsonl:'+k+'\n'+json.dumps(obj)+'\n```\n' for k,obj in blocks.items()))
        print(label,run(c,'--date',day))
        print('seen',read(c.JOBS/'wscn/seen_articles.json'))
    print('remaining expectation', read(c.RECENT/'expectations/CoreWeave.jsonl'))
    print('remaining patches',read(props/(day+'_slow_updates.json')))
    print('remaining proposals',read(props/(day+'_deep_read.json')))
    print('incomplete forecast',run(v,'--as-of',day))
    ex['as_of']='2026-12-14'
    (c.RECENT/'expectations/CoreWeave.jsonl').write_text(json.dumps(ex))
    print('future date control',run(v,'--as-of',day))
