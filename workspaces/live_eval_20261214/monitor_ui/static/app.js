'use strict';
const $=s=>document.querySelector(s), esc=x=>String(x??'—').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';'), enc=encodeURIComponent;
const label={continuous_intraday:'盘中连续',overnight_next_open:'隔夜开盘',pending:'待入场',no_intraday_coverage:'无分钟行情',unresolved:'未匹配'};
const modes=['G1','G2','G3','G4','G5'],names=['裸 LLM','同源 RAG','双层图谱','Deep Research','图谱 + Deep Research'],colors=['#61788d','#2870c7','#008474','#8059ac','#087e83'],wins=['30m','1h','2h','4h','6h','12h','1d','2d','3d','4d','1w'];
let overview={},data,tab,id,seq=0,ageAt,opened='',last,session='all',windowKey='30m';
const num=(v,n=1)=>Number.isFinite(v)?v.toFixed(n):'—',pct=x=>Number.isFinite(x)?num(x*100,2)+'%':'—';
const tag=(s,c='')=>`<span class="tag ${c}">${esc(s)}</span>`, ret=x=>`<b class="${x>0?'pos':x<0?'neg':''}">${pct(x)}</b>`;
const date=x=>x?esc(x.replace('T',' ').replace(/(\.\d+)?(Z|[+-]\d\d:\d\d)$/,'')):'—';
const pretty=x=>esc(typeof x==='string'?x:JSON.stringify(x,null,2)), empty='<div class="empty">暂无可用记录</div>';
const link=u=>/^https?:\/\//i.test(u)?`<a target="_blank" rel="noreferrer" href="${esc(u)}">${esc(u)} ↗</a>`:'';
const eventLink=e=>'#event/'+enc(e), field=(k,v)=>`<small>${k}</small><div>${esc(v||'—')}</div>`;
const select=(k,options)=>`<select id="${k}">${options.map(([v,l])=>`<option value="${esc(v)}">${esc(l)}</option>`).join('')}</select>`;
async function api(route){let r=await fetch('/api/'+route,{cache:'no-store'});if(!r.ok)throw Error('连接失败');let j=await r.json();if(j.error)throw Error('部分文件正在更新');return j}
function tick(){
 let h=overview.heartbeat;if(!h)return;
 let age=overview.age==null?null:overview.age+Math.floor((Date.now()-ageAt)/1000);
 let ok=overview.alive&&age!=null&&age<=Math.max(90,3*h.poll_interval||180);
 $('#pulse').innerHTML=tag(ok?'● 在线':overview.alive?'● 心跳超时':'● 未确认存活',ok?'good':'bad')+` PID ${esc(overview.pid||'—')}　心跳 ${age??'—'}s　Tick ${esc(h.ticks)}　${h.in_flight_events?.length||0} 场在途`
}
function header(){
 let h=overview.heartbeat; tick();
 $('#clock').textContent='更新 '+last;
 $('#kpi').innerHTML=[['语料流',overview.corpus,'Watcher 累计消息'],['触发事件',overview.recent.length,'在途 '+(h.in_flight_events?.length||0)],['已交卷 / 终态',overview.total,'其中 '+overview.recent.reduce((s,x)=>s+(x.ok||0),0)+' 次成功返回'],['行情窗口',overview.recent.reduce((s,x)=>s+(x.quote.completed_windows||0),0),'已回填 / 共 '+overview.recent.reduce((s,x)=>s+(x.quote.total_windows||0),0)]].map(([k,v,s])=>`<div class="metric">${k}<b>${v}</b><small>${s}</small></div>`).join('')
}
function table(groups){
 const tiers=groups.some(([,g])=>g.has_tier);
 return `<div class="scroll"><table><thead><tr><th>选手 / 模式</th><th>Runs</th><th>耗时 s</th><th>工具</th><th>Token</th><th>JSON</th>${wins.map(w=>`<th>+${w} 收益 · 胜率 · n</th>`).join('')}${tiers?'<th>一阶 数 / 收益</th><th>二阶 数 / 收益</th>':''}<th>R1 回退</th></tr></thead><tbody>`+
 groups.map(([k,g])=>`<tr><td><b>${esc(k)}</b></td><td>${g.n}</td><td>${num(g.lat)}</td><td>${num(g.tools)}</td><td>${num(g.tokens,0)}</td><td>${pct(g.valid)}</td>${wins.map(w=>{let [r,h,n]=g.perf[w];return `<td>${ret(r)} · ${pct(h)} <small>${n}</small></td>`}).join('')}${(tiers?['first_order','second_order']:[]).map(t=>`<td>${num(g[t].count)} / ${ret(g[t].perf[windowKey][0])}</td>`).join('')}<td>${g.fallback||'—'}</td></tr>`).join('')+'</tbody></table></div>'
}
function home(){
 let all=Object.entries(overview.groups[session]),groups=all.filter(([k])=>modes.includes(k)),models=all.filter(([k])=>!modes.includes(k));
 let max=Math.max(1,...groups.map(([,g])=>g.lat)),scale=Math.max(.00001,...groups.map(([,g])=>Math.abs(g.perf[windowKey][0])));
 return `<div class="pair"><div class="panel"><h3>平均交卷耗时 · 秒</h3>${groups.map(([k,g],i)=>`<div class="race"><span>${k}　${names[modes.indexOf(k)]}</span><div class="rail"><b style="width:${100*g.lat/max}%;background:${colors[modes.indexOf(k)]}"></b></div><b>${num(g.lat,2)} s</b></div>`).join('')}</div><div class="panel"><h3>平均策略收益 · +${windowKey}</h3>${groups.map(([k,g],i)=>{let r=g.perf[windowKey][0],p=r*50/scale;return `<div class="race"><span>${k}　${names[modes.indexOf(k)]}</span><div class="rail"><b style="left:${50+Math.min(0,p)}%;width:${Math.abs(p)}%;background:${p<0?'#c85252':'#008474'}"></b></div>${ret(r)}</div>`}).join('')}</div></div>
 <div class="panel"><h2>模式表现</h2>${table(groups)}<footer>耗时、工具与 Token 按交卷取均值。JSON 为成功且包含五项预测字段的比例。收益为已回填标的等权 signed_ret，n 为样本数。分时段筛选仅影响标的与收益。</footer></div>
 <div class="panel"><h2>模型 × 模式</h2>${table(models)}</div><div class="panel list"><h2>最近触发</h2>${overview.recent.map(r=>`<a href="${eventLink(r.id)}"><small>${date(r.time)}</small>　${tag(r.n?r.ok+'/'+r.n+' 成功':'等待交卷')} ${esc(r.title)}</a>`).join('')||empty}</div>`
}
function feed(){
 let q=$('#q').value.toLowerCase(),kind=$('#kind').value,route=$('#route').value;
 let rows=data.filter(d=>(!kind||d.source_kind===kind)&&(!route||route===(d.event_id?'race':d.vip?'vip':'only'))&&JSON.stringify(d).toLowerCase().includes(q));
 return intake()+`<p class="muted">${rows.length} 条匹配消息 · 发布时间倒序</p>`+rows.slice(0,limit).map(d=>`<article data-doc="${esc(d.doc_id||d.event_id)}" class="flash ${d.event_id?'focus':''}"><details><summary><small>${date(d.published_at)}　${esc(d.source_kind)}　${esc(d.author||d.channel)}</small> ${d.event_id?`<a href="${eventLink(d.event_id)}">${tag((d.event_id.startsWith('replay-')?'V2 回放':'查看赛跑')+' · '+d.done+' 份交卷 →','good')}</a>`:d.vip?tag('VIP → B','warn'):tag('仅语料')}<b>${esc(d.title)}</b></summary>${d.event_id?esc(d.trigger_reason)+' '+(d.candidate_nodes||[]).map(x=>tag(x)).join(''):''}<div class="body">${esc(d.body_text||d.body)}</div>${link(d.url)}</details></article>`).join('')+(rows.length>limit?'<button id="more">再看 60 条</button>':'')
}
function asset(a,full){
 return `<div class="asset">${a.tier?tag(({first_order:'一阶',second_order:'二阶'})[a.tier]||a.tier):''}${tag(({bullish:'看多',bearish:'看空',neutral:'中性'})[a.direction]||a.direction,a.direction==='bullish'?'good':'')} <b>${esc(a.asset)} ${esc(a.ticker||'')}</b>
 <div>入场 ${esc(a.entry_price??label[a.entry_status]??a.entry_status??'待回填')} · 延迟 ${num(a.entry_delay_sec,0)}s</div>
 ${wins.map(w=>{let v=a.windows?.[w];return `<small>+${w}</small> ${ret(v?.signed_ret)} `}).join('')}
 ${full?`<p>${esc(a.session_type)}　${date(a.entry_ts_iso)}　置信度 ${esc(a.confidence)} · ${esc(a.horizon)}</p>${esc(a.rationale)}<div>${esc(a.error||'')}</div><details><summary>各窗口原始行情</summary><pre>${pretty(a.windows)}</pre></details>`:''}</div>`
}
const runBtn=r=>`<button data-run="${esc(r.run_id)}">${esc(r.model_family)} · ${esc(r.mode)} ↗</button>`;
function activeModes(){
 return modes.filter(m=>data.context_meta?.[m]||data.runs?.some(r=>r.mode===m))
}
function eventPage(){
 let e=data.event||{},rs=data.runs||[],t0=Date.parse(e.detected_at||data.cutoff_ts),times=rs.map(r=>{
 let start=Math.max(0,(Date.parse(r.started_at)-t0)/1000)||0,end=(Date.parse(r.finished_at)-t0)/1000;
 return [start,Math.max(start,Number.isFinite(end)?end:start+(r.latency_sec||0))]});
 let max=Math.max(1,...times.map(x=>x[1])),disagree=new Set(rs.map(r=>r.prediction.surprise_verdict).filter(Boolean)).size>1;
 return submissions()+`<section class="panel"><small>${esc(e.source_kind)} · 发布 ${date(e.published_at)}　捕获 ${date(e.detected_at)}　截点 ${date(data.cutoff_ts)} </small><h2>${esc(e.title)}</h2><p class="body">${esc(e.body)}</p>${tag(e.trigger_reason,'good')} ${(e.candidate_nodes||[]).map(x=>tag(x)).join('')} <p>快照　${esc(e.snapshot_dir?.split(/[\\/]/).pop()||'未记录')}　${link(e.url)}</p>${Object.keys(e.calendar_meta||{}).length?`<pre>${pretty(e.calendar_meta)}</pre>`:''}
 <details><summary>处理过程 · 各模式上下文</summary><pre>${pretty(data.context_meta)}</pre></details></section>
 <section class="panel"><h2>从捕获到交卷　${rs.length} 份</h2><small>起点为事件捕获时刻 · 横条从选手开始处理到交卷 · 最右端 +${num(max)}s</small>
 ${rs.map((r,i)=>`<div class="race">${runBtn(r)}<div class="rail"><b style="left:${100*times[i][0]/max}%;width:${100*(times[i][1]-times[i][0])/max}%;background:${colors[modes.indexOf(r.mode)]}"></b></div><span>+${num(times[i][1])}s ${r.status==='ok'?'':esc(r.status)}</span></div>`).join('')||'等待赛跑结果文件'}<footer>行情回填 ${data.quote?.completed_windows??0} / ${data.quote?.total_windows??'—'}　更新 ${date(data.quote?.updated_at)} · 入场按交卷后下一分钟开盘价，实际以回填记录为准。</footer></section>
 <div class="compare"><div class="grid" style="grid-template-columns:repeat(${activeModes().length},minmax(0,1fr))">${activeModes().map((m,i)=>`<div class="mode" style="background:${colors[modes.indexOf(m)]}">${m}　${names[modes.indexOf(m)]}</div>`).join('')}
 ${[...new Set(rs.map(r=>r.model_family))].map(model=>activeModes().map(m=>{
 let r=rs.find(x=>x.model_family===model&&x.mode===m);if(!r)return '<div>未参赛</div>';let p=r.prediction;
 return `<article class="card">${runBtn(r)}<p>${tag(p.surprise_verdict||r.status,r.status!=='ok'?'bad':disagree?'warn':'good')} ${num(r.latency_sec)}s ${r.fallback?tag('R1 回退','bad'):''}</p>${field('事前预期',p.prior_expectation_anchor)}<hr>${field('传导逻辑',p.core_transmission)}<p>${r.assets.map(a=>asset(a,false)).join('')}</p>${field('下一步',p.watch_next)}</article>`}).join('')).join('')}</div></div>`
}
async function drawer(run,eventId=id){
 opened=run;let el=$('#drawer');if(!el.open)el.showModal();
 $('#detail').textContent='读取过程与引用…';
 let r=await api('run?id='+enc(eventId)+'&run='+enc(run));if(opened!==run)return;
 $('#detail').innerHTML=`<h2>${esc(r.model_family)} · ${esc(r.mode)}</h2>
 ${tag(r.status)} ${tag(r.effort)} ${r.fallback?tag('chat_fc_fallback_r1','warn'):''}
 <p>耗时 ${num(r.latency_sec,2)}s · 工具调用 ${esc(r.tool_calls)} · 上下文 ${esc(r.context_chars)} 字符<br>输入 / 输出 Token　${esc(r.prompt_tokens)} / ${esc(r.completion_tokens)}</p>
 <small>${date(r.started_at)} → ${date(r.finished_at)}</small>
 <h3>引用记录 · ${r.sources?.length||0}</h3>
 ${(r.sources||[]).map(x=>{
 if(r.mode==='G4'||/^https?:/.test(x.ref))return `<p>${link(x.ref)||esc(x.ref)}</p>`;
 if(x.doc){let a=x.doc,age=(Date.parse(r.cutoff_ts||data.cutoff_ts)-Date.parse(a.published_at))/86400000;
 return `<details><summary>${age<=0?tag('截点异常','bad'):age>30?tag(Math.floor(age)+' 天前','warn'):''}${esc(a.title)}<br><small>${date(a.published_at)} · ${esc(a.author)}</small></summary>${esc(a.preview)}<p>${link(a.url)}</p></details>`}
 return `<b>${esc(x.ref)}</b>${x.pages.map(p=>`<details><summary>${esc(p.path)}</summary><pre>${esc(p.preview)}</pre></details>`).join('')||'<p>未找到本地预览</p>'}`
 }).join('')||'没有已记录的外部引用'}
 <small>橙色标识早于截点 30 天以上的文章。图谱展示同名节点当前本地预览，历史输入以锁定快照为准。</small>
 <h3>标的与行情</h3>${(r.assets||[]).map(a=>asset(a,true)).join('')}
 ${[['处理配置',r.context],['完整研判',r.prediction],['结构化落盘字段',{run_id:r.run_id,cutoff_ts:r.cutoff_ts,started_at:r.started_at,finished_at:r.finished_at,status:r.status,prediction:r.prediction,retrieved_refs:r.retrieved_refs}],['原始回复',r.raw_output],['错误信息',r.error_msg]].map(([k,v])=>`<details><summary>${k}</summary><pre>${pretty(v)}</pre></details>`).join('')}`
}
function ops(){
 let h=overview.heartbeat,level=$('#level').value,q=$('#q').value.toLowerCase();
 return `<section class="panel">PID ${esc(overview.pid)}　轮询 ${esc(h.poll_interval)}s　回填 ${esc(h.backfill_interval)}s　上轮耗时 ${esc(h.last_poll_elapsed_sec)}s　新增 ${esc(h.last_corpus_added)}　触发 ${esc(h.last_triggered_count)}
 <details><summary>心跳与在途事件</summary><pre>${pretty(h)}</pre></details></section>
 <div class="pair">${['A','B'].map(k=>{
 let rows=data.queue.filter(x=>x.route==='pipeline_'+k.toLowerCase()||x.pipeline===k),pending=rows.filter(x=>x.status==='pending');
 return `<div class="panel"><h3>管线 ${k}　${tag('待处理 '+pending.length,'warn')} ${tag('已消费 '+rows.filter(x=>x.status==='consumed').length,'good')}</h3><div class="scroll" style="max-height:290px">${pending.reverse().map(x=>`<details><summary>${esc(x.title||x.queue_id)}</summary><pre>${pretty(x)}</pre></details>`).join('')||empty}</div></div>`}).join('')}</div>
 <h3>守护进程日志 · 最近 200 行</h3><pre class="logs">${esc(data.log.filter(l=>l.toUpperCase().includes(level)&&l.toLowerCase().includes(q)).reverse().join('\n')||'无匹配行')}</pre>`
}
function intake(){
 const h=overview.heartbeat,counts=[data.filter(d=>d.event_id).length,data.filter(d=>!d.event_id&&d.vip).length,data.filter(d=>!d.event_id&&!d.vip).length];
 return `<section class="panel"><div class="stage"><div><b>01 / 接收与分流</b><small>最近一轮 · ${date(h.updated_at)}　耗时 ${num(h.last_poll_elapsed_sec)}s　新增 ${esc(h.last_corpus_added)} 条　触发 ${esc(h.last_triggered_count)} 场</small></div><a href="#event">查看选手交卷 →</a></div>
 <div class="flow">${counts.map((n,i)=>n?`<span style="flex:${n};background:${colors[i+1]}"></span>`:'').join('')}</div>
 <div class="stage">${['触发赛跑','VIP 送入管线 B','仅进入语料库'].map((name,i)=>`<button data-filter="${['race','vip','only'][i]}"><span style="color:${colors[i+1]}">●</span> ${name}　<b>${counts[i]}</b></button>`).join('')}<button data-filter="">全部 ${data.length}</button></div>
 <footer>全量消息保留，触发标记按 V2 重筛和后续实时结果显示。点击分流查看明细，点消息展开，点“查看赛跑”进入第 2 站。</footer></section>`
}
function submissions(){
 const rs=data.runs||[],ok=rs.filter(r=>r.status==='ok').length;
 return `<section class="panel"><div class="stage"><div><b>02 / 统一结构化交卷 ${id?.startsWith("replay-")?tag("V2 回放 · 按原发布时间计时","good"):""}</b><small>成功 ${ok}　超时 ${rs.filter(r=>r.status==='timeout').length}　错误 ${rs.filter(r=>r.status==='error').length}　结构合规 ${rs.filter(r=>r.valid).length} / ${rs.length}</small></div><a href="#market/${enc(id)}">追踪本场行情 →</a></div>
 <p class="muted">${rs.length?'races/'+esc(id)+'.json · '+date(data.race_finished_at):'尚未收到赛跑结果文件'}</p>
 <div class="scroll"><table class="sheet"><thead><tr><th>模型 / 点击展开</th>${activeModes().map((m,i)=>`<th>${m} · ${names[modes.indexOf(m)]}</th>`).join('')}</tr></thead><tbody>
 ${[...new Set(rs.map(r=>r.model_family))].map(model=>`<tr><td>${esc(model)}</td>${activeModes().map(m=>{
 let r=rs.find(x=>x.mode===m&&x.model_family===model);return `<td>${r?`<button data-run="${esc(r.run_id)}">${esc(r.status)} · ${num(r.latency_sec)}s ↗</button><small>${r.valid?'JSON 合规':'待检查'} · ${r.prediction.affected_assets?.length||0} 个标的</small>`:'未参赛'}</td>`}).join('')}</tr>`).join('')}</tbody></table></div></section>`
}
function market(){
 let q=data.quote||{},all=(data.runs||[]).flatMap(r=>r.assets.map(a=>({a,r})));
 let list=all.filter(({a,r})=>(!$('#mode').value||$('#mode').value===r.mode)&&(!$('#trade').value||a.session_type===$('#trade').value)&&(!$('#symbol').value||[a.asset,a.ticker,r.model_family].join(' ').toLowerCase().includes($('#symbol').value.toLowerCase())));
 const summary=w=>{
 let ws=list.map(x=>x.a.windows?.[w]).filter(v=>v?.status==='filled'&&Number.isFinite(v.signed_ret)),hits=ws.filter(v=>v.hit!=null);
 return `<div><small>+${w} · 已回填 ${ws.length} / ${list.length}</small><b>${ret(ws.length?ws.reduce((t,v)=>t+v.signed_ret,0)/ws.length:null)}</b>　胜率 ${pct(hits.length?hits.filter(v=>v.hit).length/hits.length:null)}</div>`};
 return `<section class="panel"><div class="stage"><b>03 / 自动行情追踪</b><a href="${eventLink(id)}">← 返回本场交卷</a><a href="#home">跨场评测总览 →</a></div>
 <h2>${esc(data.event?.title)}</h2><p>全场窗口　${q.completed_windows??0} / ${q.total_windows??'—'} 已完成 · ${esc(q.pending_count)} 待回填　${tag(q.status||'等待报价')}　更新 ${date(q.updated_at)}</p>
 <div class="rail"><b style="background:#008474;width:${q.total_windows?100*q.completed_windows/q.total_windows:0}%"></b></div><p class="muted">初始成本采用交卷后下一分钟开盘价。休市时顺延到可交易时点。下方按筛选后的已回填标的等权计算方向调整收益。</p>
 <div class="stage">${wins.map(summary).join('')}</div></section>
 <section class="panel"><h3>标的回测 · ${list.length} 条</h3><div class="scroll"><table class="sheet"><thead><tr><th>选手 · 交卷时间</th><th>标的 / 方向</th><th>入场价 / 时间</th><th>延迟 / 时段</th>${wins.map(w=>`<th>+${w} 策略 / 标的</th>`).join('')}</tr></thead><tbody>
 ${list.map(({r,a})=>`<tr><td>${runBtn(r)}<small>${date(r.finished_at)}</small></td><td>${esc(a.asset)} · ${esc(a.ticker)}<small>${a.tier?esc(a.tier)+' / ':''}${esc(a.direction)}</small></td><td>${esc(a.entry_price??label[a.entry_status]??a.entry_status)}<small>${date(a.entry_ts_iso)}</small></td><td>${num(a.entry_delay_sec)}s<small>${esc(label[a.session_type]||a.session_type)}</small></td>${wins.map(w=>{let v=a.windows?.[w];return `<td>${v?.status==='filled'?ret(v.signed_ret)+' / '+pct(v.raw_ret):tag(v?.status||'等待回填')}<small>${date(v?.exit_ts_iso||v?.target_ts_iso)}</small></td>`}).join('')}</tr>`).join('')}</tbody></table></div>${list.length?'':empty}</section>`
}

let limit=60;
function decisionCell(e,model,m){
 const r=e.decisions.find(x=>x.model_family===model&&x.mode===m);
 if(!r)return (model==='codex_63astra'&&['G4','G5'].includes(m))||(!e.decisions.some(x=>x.mode===m)&&e.n>0)?'未参赛':'待交卷';
 const signals=r.signals||[], labels={bullish:'↑',bearish:'↓',neutral:'中性'};
 const count=d=>signals.filter(x=>x[1]===d).length;
 const n=count('bullish')+count('bearish');
 let text='不交易';
 if(!r.valid)text=esc(r.status==='ok'?'格式异常':r.status||'未知状态');
 else if(signals.length){
   text=Object.keys(labels).filter(count).map(d=>`<b class="${d}">${labels[d]}${count(d)}</b>`).join(' ');
   if(n+count('neutral')!==signals.length)text+=' 待核对';
   if(tab==='market'&&n){
     const [value,k]=r.perf[windowKey]||[];
     text+=k?` · ${ret(value)} ${k===n?'':k+'/'+n}`:' · 待回填';
   }
 }
 const tip=signals.map(([a,d])=>a+' '+(labels[d]||'?')).join('，')||'查看交卷';
 return `<button data-event="${esc(e.id)}" data-run="${esc(r.run_id)}" title="${esc(tip)}">${text}</button>`;
}
function board(){
 const back=tab==='market';
 return `<section class="panel"><h2>${back?'收益回测 · +'+windowKey:'选手研判'}　${overview.recent.length} 个事件</h2>
 <p><b class="bullish">↑ 看多</b>　<b class="bearish">↓ 看空</b>　数字为标的数，空清单记为不交易。${back?'收益为已回填方向性标的的等权方向调整收益，分数表示回填进度。':''}</p>
 <small>点击事件看整场详情，点击单元格看交卷</small>
 ${overview.recent.map(e=>{
 const models=[...new Set(e.decisions.map(r=>r.model_family))].sort();
 return `<article class="raceboard"><a href="#${tab}/${enc(e.id)}"><small>${date(e.time)}</small>　${esc(e.title)} ↗</a>
 ${models.length?`<div class="scroll"><table><thead><tr><th>模型</th>${modes.map((m,i)=>`<th>${m} · ${names[i]}</th>`).join('')}</tr></thead>
 <tbody>${models.map(model=>`<tr><th>${esc(model)}</th>${modes.map(m=>`<td>${decisionCell(e,model,m)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`:' 等待交卷'}</article>`
 }).join('')||empty}</section>`
}
function render(){
 let keep=[...document.querySelectorAll('#view details[open]')].map(x=>x.closest('article')?.dataset.doc||x.querySelector('summary').textContent);
 let sc=[...document.querySelectorAll('#view .scroll,#view .compare')].map(x=>[x.scrollLeft,x.scrollTop]);
 $('#view').innerHTML=!id&&['event','market'].includes(tab)?board():({home,feed,event:eventPage,market,ops}[tab])();
 document.querySelectorAll('#view details').forEach(x=>x.open=keep.includes(x.closest('article')?.dataset.doc||x.querySelector('summary').textContent));
 document.querySelectorAll('#view .scroll,#view .compare').forEach((x,i)=>{if(sc[i])x.scrollTo(...sc[i])})
}
async function refresh(reset=false){
 const current=++seq;
 try{
 let ov=await api('overview');if(current!==seq)return;
 let requested=decodeURIComponent(location.hash.split('/')[1]||'');let key=ov.recent.find(x=>x.id===requested)?.id||'';
 let payload=tab==='home'||(!key&&['event','market'].includes(tab))?{}:await api(['event','market'].includes(tab)?'event?id='+enc(key):tab);
 if(current!==seq)return;
 data=payload;id=key;overview=ov;ageAt=Date.now();last=new Date().toLocaleTimeString();header();
 $('#notice').textContent='';
 if(reset||tab==='event'||(!key&&tab==='market'&&!$('#win'))){
 let search='<input id="q" placeholder="搜索关键词" type="search">';
 $('#controls').innerHTML={
 home:select('session',[['all','全部交易时段'],['continuous_intraday','盘中连续'],['overnight_next_open','隔夜开盘']])+select('win',wins.map(w=>[w,'收益 +'+w])),
 event:select('choose',ov.recent.map(x=>[x.id,x.title])),
 market:select('choose',ov.recent.map(x=>[x.id,x.title]))+select('mode',[['','全部模式'],...activeModes().map(m=>[m,m])])+select('trade',[['','全部时段'],['continuous_intraday','盘中连续'],['overnight_next_open','隔夜开盘'],['pending','待入场'],['unresolved','未匹配']])+'<input id="symbol" type="search" placeholder="标的、代码或模型">',
 feed:search+select('route',[['','全部去向'],['race','已触发'],['only','仅语料'],['vip','VIP → B']])+select('kind',[['','全部类型'],...new Set((tab==='feed'?data:[]).map(x=>x.source_kind))].map(x=>Array.isArray(x)?x:[x,x])),
 ops:search+select('level',[['','全部日志'],...['ERROR','WARNING','RACE','BACKFILL'].map(x=>[x,x])])}[tab];
 if(['event','market'].includes(tab)){
   if(id){
     $('#choose').value=id;
     $('#controls').insertAdjacentHTML('afterbegin','<a href="#'+tab+'">← 全部事件</a>');
   }else{
     $('#controls').innerHTML=tab==='market'?select('win',wins.map(w=>[w,'收益窗口 +'+w]))+'<a href="#event">研判总览</a>':'<a href="#market">回测总览 →</a>';
     if(tab==='market')$('#win').value=windowKey;
   }
 }
 if(tab==='home'){$('#session').value=session;$('#win').value=windowKey}
 }
 render()
 }catch(e){$('#notice').textContent='刷新失败，保留上次结果 · '+e.message}
}
function navigate(){
 tab=location.hash.slice(1).split('/')[0];if(!['event','ops','feed','market','home'].includes(tab))tab='feed';
 document.querySelectorAll('nav a').forEach(a=>a.classList.toggle('on',a.hash.split('/')[0]==='#'+tab));
 limit=60;$('#drawer').close();$('#view').innerHTML='读取中…';$('#controls').innerHTML='';scrollTo(0,0);refresh(true)
}
$('#controls').oninput=e=>{
 let k=e.target.id,v=e.target.value;
 if(k==='choose'){location.hash='#'+tab+'/'+enc(v);return}
 if(k==='session')session=v;if(k==='win')windowKey=v;
 limit=60;render()
};
$('#view').onclick=e=>{const flash=e.target.closest('.flash details');
 if(flash&&!e.target.closest('a,summary')&&!window.getSelection().toString()){flash.open=false;return}
 const branch=e.target.closest('[data-filter]');
 if(branch){$('#route').value=branch.dataset.filter;$('#kind').value='';$('#q').value='';limit=60;render();return}
 const cell=e.target.closest('[data-run]');if(cell)drawer(cell.dataset.run,cell.dataset.event).catch(()=>$('#detail').textContent='引用暂不可用');if(e.target.id==='more'){limit+=60;render()}};
$('#refresh').onclick=()=>refresh(!$('#controls').children.length);
$('#close').onclick=()=>$('#drawer').close();$('#drawer').onclose=()=>opened='';
window.onhashchange=navigate;setInterval(tick,1000);
setInterval(()=>{if($('#auto').checked&&!document.hidden)refresh(!$('#controls').children.length)},15000);navigate();
