"""Optional JS template regression test with the installed Node runtime, no packages."""
import sys
sys.dont_write_bytecode=True
import json
import subprocess
from server import ROOT, STATIC
from data_loader import Store, clean


def check():
    store=Store(ROOT/'store')
    ov=store.overview()
    key=next(x['id'] for x in ov['recent'] if x['n']==9)
    race=store.race(key)
    samples=[store.race(key,next(r['run_id'] for r in race['runs']
                                if r['mode']==m and r.get('status')=='ok'))
             for m in ('G1','G2','G3')]
    payload=clean([ov,store.feed(),race,store.ops(),samples])
    js=(STATIC/'app.js').read_text().split("$('#controls').oninput")[0]
    script="""
const assert=require('node:assert/strict');
const nodes={};
const document={querySelector(k){return nodes[k]??={value:'',innerHTML:'',showModal(){}}}};
const [ov,items,eventData,opsData,details]=JSON.parse(require('fs').readFileSync(0,'utf8'));
"""+js+"""
(async()=>{
overview=ov;header();
for(tab of ['event','market']){
 const html=board();
 assert.equal(html.split('data-event=').length-1,ov.total);
 assert(html.includes('未参赛')&&html.includes('不交易'));
 assert(html.includes('#'+tab+'/'+ov.recent[0].id));
}
assert(home().includes('G3'));
assert.equal(wins.length,11);
assert(home().includes('+1w'));
assert(!table([]).includes('一阶'));
assert(asset({entry_status:'no_intraday_coverage'}).includes('无分钟行情'));
data=items;assert(feed().includes('<details><summary><small>'));assert(!feed().includes('消息正文'));
data=opsData;assert(ops().includes('守护进程日志'));
data=eventData;id=eventData.event.event_id;
assert(submissions().includes('统一结构化交卷'));
assert(market().includes('标的回测'));
assert(intake instanceof Function);
assert.equal((eventPage().match(/class="card"/g)||[]).length,data.runs.length);
for (const r of details){
 api=async()=>r;
 await drawer(r.run_id);
 const html=$('#detail').innerHTML;
 assert(html.includes('原始回复'));
 if(r.mode==='G2')assert(html.includes('天前')||html.includes('small'));
 if(r.mode==='G3')assert(html.includes('.md'));
 if(r.mode==='G4')assert(html.includes('href='));
}
assert(!esc('<b>').includes('<'));
console.log('5 views / 3 drawers OK')
})()
"""
    subprocess.run(['node','-e',script],input=json.dumps(payload).encode(),check=True,
                   stdout=sys.stdout,stderr=None)


if __name__=='__main__':
    check()
