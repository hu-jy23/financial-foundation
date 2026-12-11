// Run the actual inline script against a minimal DOM stub; no browser/visual claim.
const fs=require('fs'),vm=require('vm'),path=require('path');
const here=__dirname;
const fixture=JSON.parse(fs.readFileSync(path.join(here,'dom_fixtures.json'),'utf8'));
const cards=fixture.cards.map(c=>({...c,hidden:false}));
function element(id){return {id,value:id==='order'?'asc':'',textContent:'',listeners:{},addEventListener(k,f){this.listeners[k]=f},scrollIntoView(){}};}
const elements=Object.fromEntries(['query-input','theme','asset','overlap','start','end','order','reset','filters','visible','events'].map(id=>[id,element(id)]));
elements.events.children=[...cards];
elements.events.append=function(c){this.children=this.children.filter(x=>x!==c);this.children.push(c)};
const assets=fixture.assets.map(a=>({...element('asset-button'),dataset:a.dataset}));
const context={document:{getElementById:id=>elements[id],querySelectorAll:s=>s==='.card'?cards:s==='.asset'?assets:[]}};
vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(here,'inline_script.js'),'utf8'),context);
const checks=[];
function check(name,ok){checks.push({check:name,passed:!!ok});if(!ok)throw Error(name)}
function visible(){return cards.filter(c=>!c.hidden)}
function reset(){elements.reset.listeners.click()}
check('initial shows 43 records',visible().length===43);
elements.theme.value='AI产业与半导体';context.applyFilters();check('AI category has 9 records',visible().length===9);
reset();elements.theme.value='中国政策与房地产';context.applyFilters();check('China category has 7 records',visible().length===7);
reset();elements.overlap.value='same_event';context.applyFilters();check('same-event filter has 7 records',visible().length===7);
reset();elements.start.value='2026-06-01';elements.end.value='2026-06-30';context.applyFilters();check('June date filter has 7 records',visible().length===7);
reset();elements['query-input'].value='coreweave';context.applyFilters();check('case-insensitive query finds financing records',visible().some(c=>c.id==='AI08')&&visible().some(c=>c.id==='AI11')&&!visible().some(c=>c.id==='MA14'));
reset();elements.asset.value='EQUITY|NASDAQ|MU';context.applyFilters();check('verified stock identity groups its 3 records',visible().length===3);
reset();elements.order.value='desc';context.applyFilters();check('descending order places latest publication first',elements.events.children[0].dataset.date==='2026-11-16');
reset();check('reset returns all records and ascending order',visible().length===43&&elements.events.children[0].dataset.date==='2026-06-03');
assets[0].listeners.click();check('asset button selects a timeline',elements.asset.value===assets[0].dataset.key&&visible().length>0&&elements.order.value==='asc');
const result={passed:checks.every(c=>c.passed),scope:'actual inline JavaScript, minimal DOM stub; no real browser, layout, visual or browser-console verification',checks};
fs.writeFileSync(path.join(here,'filter_checks.json'),JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify(result,null,2));
