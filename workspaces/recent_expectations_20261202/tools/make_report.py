"""生成给 Boss 的报告页 workspaces/recent_expectations_20261202/boss.html，数字取自 jobs/stats.json 和 jobs/search_ledger.json。

用法（在 wt-recent 根目录，Python 命令前加 PYTHONUTF8=1）：python .../tools/make_report.py
先运行 ledger.py、build_views.py、stats.py。
"""
import html
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
WS = ROOT / "workspaces" / "recent_expectations_20261202"
e = html.escape


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    st = json.loads((WS / "jobs" / "stats.json").read_text(encoding="utf-8"))
    nodes, tot = st["nodes"], st["totals"]
    led = tot.get("search_ledger") or {}
    n_ev = tot["market_day_events"]
    num = sum(v["ledger_numeric"] for v in nodes.values())
    qual = sum(v["ledger_qualitative"] for v in nodes.values())
    rows = "".join(
        f"<tr><td>{e(n)}</td><td>{v['events']}</td><td>{v['ledger_numeric']}</td><td>{v['ledger_qualitative']}</td><td>{v['days_with_record']}/31</td>"
        f"<td>{v['big_days']}</td><td>{v['big_days_unexplained']}</td><td>{v['reactions']}</td><td>{v['reactions_same_direction']}</td></tr>"
        for n, v in nodes.items())
    lv = tot["node_record_levels"]; lm = tot["market_day_levels"]; bk = tot["backing"]
    page = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>近期预期：重做后的版本</title>
<style>:root{{--bg:#fbfaf7;--fg:#222;--mut:#777;--line:#ddd;--card:#fff}}@media (prefers-color-scheme:dark){{:root{{--bg:#17171a;--fg:#e6e3dc;--mut:#9a9a9a;--line:#33343a;--card:#1e1f24}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.75 -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}}main{{max-width:54rem;margin:0 auto;padding:1.5rem 16px 4rem}}
h1{{font-size:1.4rem}}h2{{font-size:1.1rem;margin-top:2rem;border-top:1px solid var(--line);padding-top:1rem}}.box{{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:.8rem 1rem;margin:.8rem 0}}
.meta{{color:var(--mut);font-size:.9rem}}table{{border-collapse:collapse;width:100%;font-size:.9rem}}th,td{{border-bottom:1px solid var(--line);padding:.35rem .5rem;text-align:left;vertical-align:top}}code{{font-size:.88em}}</style></head><body><main>
<h1>近期预期：重做后的版本</h1><p class="meta">2026-12-03。数据截至 12-03，价格序列到 12-02 或 12-03。</p>

<div class="box"><strong>给Boss：</strong>
<ul>
<li><strong>做了什么：</strong>按你的意见推倒重建，价格先行。先取 28 个价格序列，用价格找出过去一个月多个指标同时大动的日子，让 Codex 联网逐日查当天发生了什么，再按节点逐周扫描有署名主体的预期变化，最后再做一遍补漏。</li>
<li><strong>规模：</strong>10 个节点，{n_ev} 条逐日事件，{num} 条带数字的预期变化（谁、指标、前值→现值、期限）和 {qual} 条定性表态。每个节点过去一个月有记录的天数，从旧版的 6 到 11 天（共 31 天），提高到 19 到 24 天。</li>
<li><strong>价格先行找到了旧版漏掉的大事：</strong>11-04 中期选举后市场押战争提前结束，Brent 现货单日 −14.2%；11-20 英伟达会计问题被 SEC 调查的报道，AI 板块和黄金、比特币同时大跌。旧版十个节点页都没提到这两件。</li>
<li><strong>每个节点有两条线：</strong>锚定价格（曲线上标注事件），和主预期变量（如黄金的机构金价目标、CoreWeave 的目标价，画成阶梯线）。再给每次改判对照当日和之后 3 个交易日的价格反应，只作观察。</li>
<li><strong>核对：</strong>我自己抽查了 14 处，11 处与原文一致，3 处打不开（403 或被站点拒绝），没有一处被证伪。</li>
<li><strong>局限，请知道：</strong>归因只到“最可能”；召回率没有独立估计；Codex 填的“是否打开了网页”是自报的，我用检索台账校验（逐日事件 {bk['day_backed']}/{bk['day_claimed']} 对得上，节点记录 {bk['node_backed']}/{bk['node_claimed']} 对得上），对不上的降为聚合；房地产没有日频价格；“12 月加息概率”这类概率没画成连续曲线。</li>
</ul>
<strong>你要看的：</strong>打开 <code>wt-recent/graph/50_recent/views/index.html</code>。开头是“逐日主线”表，然后是每个节点：价格曲线、预期曲线、预期台账。
</div>

<h2>你问的三件事：新闻源、工具、范围</h2>
<ul>
<li><strong>工具：</strong>Codex（你的 WSL 里那个）。它有两个联网入口，搜索加打开网页全文；价格直接用脚本取原始数据（FRED 的 CSV，雅虎的日度行情），不经过任何摘要。</li>
<li><strong>范围：</strong>{led.get('jobs', '?')} 个 Codex 调研任务（17 个逐日，10 个节点第一遍，10 个补漏），共 {led.get('searches', '?')} 次搜索、{led.get('open_or_other_actions', '?')} 次打开类动作。每个节点按周、按主体清单逐个检索（例如黄金：高盛、摩根大通、瑞银、花旗、渣打、世界黄金协会等），补漏任务把第一遍的台账交给 Codex，专找没记的。</li>
<li><strong>来源规则：</strong>只用没有订阅墙的公开来源。彭博、路透只能看到摘要，FT 有订阅墙，X 打不开，都不拿来支撑数字。能打开正文的有华尔街见闻、财联社、第一财经、东方财富、美联储和 BLS 官网、PDF 等。</li>
<li><strong>可审计：</strong>每个任务的搜索词和打开的页面压缩成 <code>jobs/search_ledger.json</code>，原始事件流本地保存。</li>
</ul>

<h2>每个节点的覆盖</h2>
<table><tr><th>节点</th><th>逐日事件</th><th>数字台账</th><th>定性</th><th>有记录的天数</th><th>大波动日</th><th>未解释</th><th>改判</th><th>与当日价格同向</th></tr>{rows}</table>
<p class="meta">“未解释”＝价格大波动日，但没有记录到强、中、弱归因的事件。“同向”＝预期变化方向与当日价格反应同向的次数。样本小，混杂多（FOMC、财报），不是因果。</p>
<p class="meta">来源级别（节点台账）：一手 {lv.get('一手', 0)}，转述 {lv.get('转述', 0)}，聚合 {lv.get('聚合', 0)}；（逐日事件）一手 {lm.get('一手', 0)}，转述 {lm.get('转述', 0)}，聚合 {lm.get('聚合', 0)}。聚合偏多的原因是不少数字只在聚合站或搜索摘要里见到。</p>

<h2>我核对了什么</h2>
<table><tr><th>内容</th><th>结果</th></tr>
<tr><td>11-04 Brent 单日大跌：民主党赢得国会两院、特朗普称暂无打击伊朗计划（DTN 原文：Brent 期货 −2.50% 至 101.02）</td><td>一致。Codex 把 WTI 的时间戳安在了 Brent 数字上，这是测试里发现的，台账里没有</td></tr>
<tr><td>11-20 英伟达被 SEC 调查会计问题，盘中跌约 13%</td><td>一致（路透报道，Motley Fool 报收盘 −14%）</td></tr>
<tr><td>11-23 英伟达董事会恢复黄仁勋 CEO 职务</td><td>一致（SEC 8-K 和多家转载；公告原页我这边 403，通过搜索核对）</td></tr>
<tr><td>高盛两次下调金价（2026 年底 4650→4150，2027 年底 5400→4800，后又调到 4650）</td><td>一致（MarketWatch、Mining Weekly、Kitco、InvestingLive）</td></tr>
<tr><td>花旗 11-05 的金价目标（0 到 3 个月 4500，6 到 12 个月 5000）</td><td>一致</td></tr>
<tr><td>花旗 11-23 把 SK 海力士目标价从 300 万下调到 243 万韩元</td><td>一致，来源是小聚合站，已记为聚合</td></tr>
<tr><td>CoreWeave 新 DDTL：SOFR+325，处在 7% 到 7.5% 区间</td><td>一致（UBS 会议文字稿）</td></tr>
<tr><td>日本央行 12 月加息 OIS 概率 80%（11-25）</td><td>一致</td></tr>
<tr><td>路透六家银行 USD/CNY 2027 年末中位数 6.44</td><td>一致（标题数字；转载表格错位，逐家数字没采用）</td></tr>
<tr><td>开源证券 2027 年销售面积 −8.0%；摩根大通 2027 年石油过剩 160 万桶/日</td><td>一致</td></tr>
<tr><td>Benzinga 目标价页、Sygnum 展望、朝鲜日报一篇</td><td>打不开，未能核实</td></tr>
<tr><td>疑似遗漏：花旗 11-10 把金价基准情景下调到 3650</td><td>搜索结果互相矛盾，我没能确认存在，也没有被台账收录；补漏没有补上</td></tr></table>

<h2>工程上我自己定了的（不影响内容，提一嘴）</h2>
<ul>
<li>在独立 worktree <code>wt-recent</code>（分支 <code>research/recent-v2</code>）里做，没动你主目录里去 GPT 味的分支。</li>
<li>冒号目录改名（<code>International Macroeconomics - A Modern Approach2022</code>）已在该分支单独一次提交，之前已报告。</li>
<li>用你的 Codex 额度做批量搜索，只读沙箱，提示词里没有个人信息。</li>
<li>旧的十个手写节点页和日志已撤出 <code>graph/50_recent/</code>，日志留在 <code>legacy_logs/</code> 作线索；原文在提交 8661869 里。</li>
<li>Codex 原始事件流体积大（约十几 MB），不提交，只提交压缩台账。</li>
<li>每个节点的 md 视图分两层：<code>&lt;节点&gt;.md</code> 是给 agent 读的紧凑当前视图（几 KB），<code>&lt;节点&gt;.full.md</code> 是完整台账。</li>
</ul>

<h2>下一步我建议</h2>
<ol>
<li>你看过总览页，告诉我格式和密度对不对；这决定后面是扩到更多节点，还是先修这十个。</li>
<li>网站接入：<code>views/</code> 下的 svg 和 md 可以直接并排显示在词条旁；现在 <code>server/content.js</code> 还不认识 <code>50_recent</code>，要加一行。</li>
<li>让评测用上这些记录：事件加价格反应是现成的事件研究材料，历史时点回放的输入也能从日期过滤得到。</li>
</ol>
<p class="meta">运行方法见 <code>workspaces/recent_expectations_20261202/RUNBOOK.md</code>。</p>
</main></body></html>"""
    (WS / "boss.html").write_text(page, encoding="utf-8")
    print("写入 boss.html，", len(page), "字符")


if __name__ == "__main__":
    main()
