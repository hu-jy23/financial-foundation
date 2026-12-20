from pathlib import Path
from html import escape as esc
from urllib.parse import quote
from collections import Counter
import json,re,os
here=Path(__file__).resolve().parent
base=here.parents[2]/'wt-recent'
f=base/'graph/50_recent'
w=base/'workspaces/recent_expectations_20261202'
t=w/'tools'
v=base/'materials/wallstreetcn_vip'
articles={x['id'][3:]:x for x in json.loads((v/'维护/manifest.json').read_text())['articles'] if x['id'].startswith('378')}
def link(p,title,tooltip=''):
    assert p.exists(),p
    return f'<a target="_blank" rel="noopener" href="{quote(os.path.relpath(p,here))}" title="{esc(tooltip)}">{esc(title)} ↗</a>'
def file(k):
    return v/'SourcePost'/articles[k]['folder']/'article.md'
def refs(keys):
    out=[]
    for x in keys.split():
        k,n=x.split(':')
        p=f/'views/CoreWeave.full.md' if k=='CW' else file(k)
        assert max(map(int,re.findall('[0-9]+',n)))<=len(p.read_text().splitlines())
        title='CoreWeave 时间线' if k=='CW' else articles[k]['title']
        tag='图内' if k=='CW' else articles[k]['display_date'][5:]+' · '+articles[k]['author']+' · 378'+k
        out.append(link(p,tag+' L'+n,title))
    return '<footer>'+''.join(out)+'</footer>'
nodes={'C':'CoreWeave','G':'GPU与AI加速器'}
records={k+f'{i:02}':json.loads(l) for k,name in nodes.items() for i,l in enumerate((f/'expectations'/(name+'.jsonl')).read_text().splitlines(),1)}
rows=[r.split('\t') for r in (here/'audit.tsv').read_text().splitlines()]
assert [r[0] for r in rows]==list(records)
counts=Counter(r[1] for r in rows)
assert all(e['as_of']=='2026-12-12' and not e.get('source') for e in records.values())
assert sum('378' in e.get('holder','') for e in records.values())==11
parts=['''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>管线 B · 预期审查</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f5f5ef;color:#1e3436;font:16px/1.75 system-ui,"Microsoft YaHei",sans-serif;overflow-wrap:anywhere}main{margin:auto;width:min(1040px,92%);padding-bottom:8vh}header{background:#113638;color:#fff;padding:38px max(4%,(100% - 1040px)/2)}h1,h2,h3,p{margin:.4em 0}h1{font:700 clamp(26px,4vw,42px)/1.3 serif}header p{color:#daefea;max-width:850px}small,footer,.meta{font-size:13px;color:#556969}header small{color:#a5dfca;letter-spacing:2px}a{color:#15695c;text-underline-offset:4px}nav,footer,.filters{display:flex;gap:8px 18px;flex-wrap:wrap}nav{padding-bottom:18px}nav a{font-weight:600}h2{margin-top:38px;line-height:1.4}h3{font-size:18px}article,section{background:white;border:1px solid #dbe2dc;border-radius:12px;margin:13px 0;padding:20px}article{border-left:4px solid #7caba2}article[data-a="纠错"]{border-left-color:#bb564b}article[data-a="待核"]{border-left-color:#cb9239}.badge,button{display:inline-block;font-size:14px;border:1px solid #cad9d4;border-radius:20px;padding:5px 14px;background:#fff;color:#205d5b}button{cursor:pointer}button.active{background:#15554f;color:white}.filters{gap:7px;margin:12px 0}.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}.grid>div{padding:14px;border-radius:7px}summary{cursor:pointer;font-weight:600}details{margin-top:10px}pre{white-space:pre-wrap;word-break:break-word;font:13px/1.55 monospace}.old{background:#fff0ee;color:#873833}.new{background:#e6f6ef;color:#135b48}.why{background:#fff3dd;color:#774810;padding:10px 14px;border-radius:7px}footer{margin-top:12px}.note{background:#e7eeec;padding:14px;border-radius:7px}.top{position:fixed;right:12px;bottom:14px;background:#113638;color:white;border-radius:40px;padding:5px 12px;text-decoration:none}li{margin:7px 0}code{font-size:14px}hr{border:0;border-top:1px solid #dde5e2;margin:14px 0}#filters{position:sticky;top:0;z-index:1;background:#f5f5ef;padding:1px 0;border-bottom:1px solid #cad9d4}article{scroll-margin-top:140px}@media(max-width:680px){.grid{grid-template-columns:1fr}article,section{padding:14px}button{font-size:13px;padding:4px 10px}body{font-size:15px}#filters{position:static}}@media print{button,.top,nav{display:none}article{break-inside:avoid}#filters{position:static}}
</style><header id="top"><small>FINANCIAL FOUNDATION　 /　 2026.12.13</small><h1>研报里的预期，经得起下一条新闻吗？</h1><p>管线 B 审查　·　CoreWeave 10 条　 /　GPU 与 AI 加速器 11 条</p></header><main>
<h2>先解决旧预期回流和同日覆盖，再扩量</h2>
<nav><a href="#list">逐条审阅 ↓</a><a href="#reverse">原文反查 ↓</a><a href="#tools">管线实测 ↓</a><a href="#scope">核查范围 ↓</a></nav>
<div class="grid"><div class="old"><b>12 月 12 日 · 活跃预期</b><p>CoreWeave 预计未来三个月收约 90 亿美元预付款及保证金。另一条卡又把这笔钱放到明年一季度。</p></div><div class="new"><b>12 月 7 日 · 同一节点已有的修订</b><p>管理层将三季度业绩会后三个月的预期上调至超过 105 亿美元。实际到账仍需跟踪。<a href="#C02">查看 C02</a></p></div></div>
<section><b>一个能检验快图的问题</b><p>假设同口径最终到账 100 亿美元，消息相对预期如何？只读活跃卡会答“超过预期”，沿时间线读则是“低于最新预期”。这个数字仅用于演示，库中没有据此确认到账。</p>
<p>21 条均标 12 月 12 日，均缺独立的 <code>source</code> 字段。11 条在提出方文字中夹带文章编号，另外 10 条连编号也没有。统一截止日可以保留。每条还需记录原判断何时公开、对应哪段期间、何时入库，以及后来由哪条记录修订。</p></section>
<h2 id="list">逐条审阅</h2>
<p>每条按首要处理方式计一次。红色摘录原卡，橙色解释判断，绿色给出建议稿。原始字段可展开查看。文末链接指向本地原文，L 为行号。</p>
<div id="filters">''']
for key,items in [('n',[('','两个节点'),*nodes.items()]),('a',[('','全部 21'),*((k,k+' '+str(counts[k])) for k in ['纠错','拆分','移位','待核','保留'])])]:
    parts.append('<div class="filters">'+''.join(f'<button data-{key}="{k}" class="{"" if k else "active"}">{s}</button>' for k,s in items)+'</div>')
parts.append('<small id="hits">显示 21 条</small></div>')
for i,act,title,keys,why,new,more in rows:
    e=records[i]
    old=' · '.join(e[x] for x in ['metric','window_date','expected','divergence','priced_in','revision_note','condition','expected_impact','event_desc','key_focus'] if e.get(x))
    parts.append(f'''<article id="{i}" data-a="{act}" data-n="{i[0]}"><span class="badge">{act}</span>　<small>{i}　{nodes[i[0]]}　/　{e['type']}</small>
<h3>{title}</h3><div class="grid"><div class="old"><b>原卡</b><p>{esc(old)}</p></div><div class="new"><b>建议</b><p>{new}</p>{more}</div></div>
<p class="why">{why}</p><details><summary>原始字段</summary><pre>{esc(json.dumps(e,ensure_ascii=False,indent=2))}</pre></details>{refs(keys)}</article>''')
parts.append('<h2 id="reverse">从原文反查，哪些增量值得补？</h2><p>对照两张节点卡和相应慢图正文。这里列出能改变后续判断的候选，未做全库缺失断言。</p>')
for title,s,refs_ in [
('CoreWeave · 同一家公司，融资条件可以分化','原文提到管理层在当时收益率下不愿再发无担保债。图内另有项目贷款定价较推介收窄 25bp 的记录。把两项接起来，读者就能追问：融资改善发生在有合约支撑的项目，还是已经扩展到母公司信用？建议将它作为融资主线的一句判断，链接已有贷款事件。','6006:49 7892:11 CW:122–129'),
('CoreWeave · 抵押品先贬值，债务还没还完','慢图已讲建设到收款的资金缺口。还可补另一段时间差：设备租金与残值下降时，未偿本金可能仍高，下一次可借额度因而缩小。续租价格、贷款摊还速度与合同保障决定压力。文中设备寿命及债期只作样例参数。','6967:75,115 6796:39 6006:35,59'),
('GPU 与 AI 加速器 · 先看订单为何能恢复','联发科出货分歧缺少可跟踪的原因。11 月 19 日作者提出，封装良率爬坡或客户融资得到支持，都可能改变砍单幅度。将这两条分别接到供应与融资，后续看到一条新消息就能定位它影响哪项判断。','6079:85,97 6967:95,101'),
('GPU 与 AI 加速器 · 租金如何传到应用利润','慢图已有每小时成本与利用率。研报提供了另一个问题：若模型服务降价快于租赁成本下降，谁先承压？在合同期内租金相对固定、单位产出效率未同步改善时，应用端毛利先收缩。应同时看每单位服务收入、每卡有效产出和续租日。','6967:83,85 7158:53'),
('出口管制 · 把意见征集和执法分开','原文分别讨论意见征集与过渡期。前者要看哪些企业要求扩大豁免，后者看实际许可。两者能修正不同判断。先核公告日期与适用范围，再决定是否保留为未来窗口。','6156:97,99')]:
    parts.append('<section><b>'+title+'</b><p>'+s+'</p>'+refs(refs_)+'</section>')
parts.append('''<h2 id="tools">管线 B 到底完成了哪些部分？</h2><p>现有工具能支持人工组织的单次研读。多批运行前，先解决写入冲突与修订追踪。</p>''')
for label,name,lno,status,s in [
('备料与研读','deep_read_prepare','31–70、112–178','规则写入提示词','已能按文章 ID 去重、筛选、整理正文和清单。要求读分析师记忆，并写明四类预期、主线、慢图补丁及结构提案。实际按日期生成一份提示词和清单，未自动切成每批 3–5 篇。公开资讯和已购 VIP 归档的选篇范围需分清。'),
('同日分批提交','commit_deep_read','18–26、41–126','先修','隔离实验建立 6 篇清单，先提交 A 再提交 B。A 结束时 6 篇全标为已读。第二次提交后，提案和补丁文件只剩 B。同一预期 ID 与日期的不同版本却只留了 A。若把同名代码块直接拼起来，解析器还会只保留最后一块。'),
('快图与事件','ingest_batch_v3','93–100、150–198','两条写入路径','通用导入器支持冲击、节点、主线和预期。与深读提交器不同，同日同 ID 后写覆盖前写。深读提示词没有独立事件输出；研报独有的已发生消息需要交给事件流程，比对已有冲击后再写。'),
('可追溯性与校验','validate_fast_graph','146–177','先修','现库以 12 月 12 日为截点通过校验。隔离实验中，一条没有来源、提出者、口径、期限和预测值的“共识与目标”也通过。把日期改到 12 月 14 日则被拦截。现有检查能发现越界日期，无法发现 C02 这类冲突。'),
('慢图审阅','commit_deep_read','83–109','已有待审入口','结构提案强制待人审，正文增量按日期写入 JSON，模板只要求一句摘要和拟放位置。正文对照、逐条批准、落入原段及保留来源，仍需单独处理。'),
('Agent 读取','render_v3','106–117、214–254','可读，需精简','按 ID 取截止日内最新版本。当前两张精简卡分别为 10,301 和 10,089 字节，均展示全部预期。Markdown 情景行不显示提出方。建议短卡先给当前争议、最近一次修订及下一验证条件，展开再看全量。旧判断在历史中保留。'),
('截点快照','daily_update','207–228','需单独核对','日更脚本有校验、渲染、快照步骤。深读提交脚本本身未调用这些步骤。两个节点的当前视图含预期区，同为 12 月 12 日的旧快照均缺此区。保留旧版，评测另存带生成时间和输入版本的快照，避免后补材料改写历史。')]:
    parts.append(f'<section><span class="badge">{status}</span><h3>{label}</h3><p>{s}</p><footer>{link(t/(name+".py"),name+".py L"+lno)}</footer></section>')
parts.append('''<section><h3>我建议先验收的三个动作</h3><ol>
<li>同日交两批，分别登记真正读完的文章。合并后两批补丁与提案都在，重跑同一批不重复写。</li>
<li>拿到一篇旧研报，先按主体、指标、口径和目标期查现有时间线。把旧值补进历史，最新值继续展示。不同提出者可以并存，同日修订保留时刻。</li>
<li>让 Agent 只读短卡，回答预付款假设题和 TPU 区间题。它应能说出最新基准、各方观点和来源，再按需展开原文。</li></ol>
<p class="note">临时方案：人工按 3–5 篇分读，逐批审核。核清当日清单内所有文章后，将每类记录合并成一个代码块、检查同日冲突，再一次提交。已有同日成果必须并入，避免覆盖。</p>''')
parts.append('<footer>'+link(here/'probe.py','隔离复现实验')+link(here/'probe.txt','实测记录')+link(w/'jobs/deep_read/analyst_memory.md','研读记忆')+'</footer></section>')
parts.append('''<h2 id="scope">核查范围</h2><section>比对 wt-recent 中 12 月 12 日的两份预期数据、节点卡、快照、慢图正文和下列本地 VIP 文章相关段落。缺编号的条目按文字和数字反查，链接为本次找到的依据。逐项判断针对材料转述与图内一致性，未独立核实底层市场数据、机构模型、监管文件或全文插图。原始图谱与快照均未修改。<hr>''')
allkeys=sorted(set(re.findall(r'378(\d{4}) L',''.join(parts))),key=lambda k:articles[k]['display_date'])
for k in allkeys:
    a=articles[k]
    parts.append('<p class="meta">'+a['display_date']+'　'+link(file(k),'378'+k+' · '+a['title'])+'</p>')
for name in nodes.values():
    parts.append('<footer>'+''.join(link(p,title) for p,title in [(f/'expectations'/(name+'.jsonl'),name+' 原卡'),(f/'views'/(name+'.full.md'),'完整视图'),(f/'snapshots/2026-12-12'/(name+'.md'),'快照'),(base/'graph/10_concepts'/(name+'.md'),'慢图正文')])+'</footer>')
parts.append('''</section><a href="#top" class="top">↑</a></main>
<script>
const state={a:'',n:''};
function draw(){
let count=0;
document.querySelectorAll('article').forEach(el=>{el.hidden=Object.keys(state).some(k=>state[k]&&el.dataset[k]!==state[k]);if(!el.hidden)count++});
document.querySelectorAll('button').forEach(b=>{let k=Object.keys(b.dataset)[0];b.classList.toggle('active',b.dataset[k]===state[k]);b.setAttribute('aria-pressed',b.classList.contains('active'))});
document.querySelector('#hits').textContent=count?'显示 '+count+' 条':'该组合没有记录';
}
document.querySelectorAll('button').forEach(b=>b.onclick=()=>{Object.assign(state,b.dataset);draw();document.querySelector('#list').scrollIntoView()});
function jump(){if(/^#[CG][0-9]{2}$/.test(location.hash)){state.a=state.n='';draw();document.querySelector(location.hash)?.scrollIntoView()}}
window.addEventListener('hashchange',jump);draw();jump();
</script></html>''')
(here/'报告.html').write_text(''.join(parts))
print(len(allkeys),counts)
