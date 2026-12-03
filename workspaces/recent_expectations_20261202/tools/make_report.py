"""生成给 Boss 的报告页 workspaces/recent_expectations_20261202/boss.html（v2，按“偏离预期”的口径）。

用法（在 wt-recent 根目录，Python 命令前加 PYTHONUTF8=1）：python .../tools/make_report.py
先运行 render.py。人工抽查结果写在 jobs/spotchecks.json（列表，每项 {"item": ..., "result": ...}），没有就不显示。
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
    st = json.loads((WS / "jobs" / "stats_v2.json").read_text(encoding="utf-8"))
    sp_path = WS / "jobs" / "spotchecks.json"
    spots = json.loads(sp_path.read_text(encoding="utf-8")) if sp_path.exists() else []
    dev = sum(v["deviations"] for v in st.values())
    keep = sum(v["maintained"] for v in st.values())
    chk = sum(v["numeric_checked"] for v in st.values())
    bad = sum(v["direction_mismatch"] for v in st.values())
    back = sum(v["baseline_backed"] for v in st.values())
    lv = {k: sum(v["baseline_levels"][k] for v in st.values()) for k in ("一手", "转述", "聚合")}
    rows = "".join(f"<tr><td>{e(n)}</td><td>{v['deviations']}</td><td>{v['maintained']}</td><td>{v['numeric_checked']}</td><td>{v['direction_mismatch']}</td>"
                   f"<td>{v['baseline_levels']['一手']}／{v['baseline_levels']['转述']}／{v['baseline_levels']['聚合']}</td></tr>" for n, v in st.items())
    spot_rows = "".join(f"<tr><td>{e(s['item'])}</td><td>{e(s['result'])}</td></tr>" for s in spots)
    spot_html = f"<h2>我核对了什么</h2><table><tr><th>内容</th><th>结果</th></tr>{spot_rows}</table>" if spots else ""
    page = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>近期预期：按偏离预期重做</title>
<style>:root{{--bg:#fbfaf7;--fg:#222;--mut:#777;--line:#ddd;--card:#fff}}@media (prefers-color-scheme:dark){{:root{{--bg:#17171a;--fg:#e6e3dc;--mut:#9a9a9a;--line:#33343a;--card:#1e1f24}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.75 -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}}main{{max-width:54rem;margin:0 auto;padding:1.5rem 16px 4rem}}
h1{{font-size:1.4rem}}h2{{font-size:1.1rem;margin-top:2rem;border-top:1px solid var(--line);padding-top:1rem}}.box{{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:.8rem 1rem;margin:.8rem 0}}
.meta{{color:var(--mut);font-size:.9rem}}table{{border-collapse:collapse;width:100%;font-size:.9rem}}th,td{{border-bottom:1px solid var(--line);padding:.35rem .5rem;text-align:left;vertical-align:top}}code{{font-size:.88em}}</style></head><body><main>
<h1>近期预期：按“偏离预期”重做</h1><p class="meta">数据截至 2026-12-03。</p>
<div class="box"><strong>给Boss：</strong>
<ul>
<li><strong>我之前错在哪：</strong>把“前值→现值”（某机构改了自己的预测）当成了预期变化，台账有 65 条。你的非农例子说得对：10→12 是已定价的预测，14 高于预测 12 才是偏离。机构改目标价多是价格走了之后的跟随，和标的只有相关、因果很弱；一个月里预期不可能变 65 次。</li>
<li><strong>现在的口径：</strong>预期变化＝新信息相对于<strong>事前预期基准</strong>（共识预测、市场隐含、官方或公司此前指引）的偏离。时间线上每个事件写三件事：事前预期、实际、之后预期；基准查不到的不写。</li>
<li><strong>页面结构按你说的两块：</strong>上面是参考走势（0 到 3 个标的，只作参考，不再标事件，也不放价格反应表）；下面是预期时间线。旧的机构表态记录降为折叠的“预测者快照”，只作参考。共同大波动日只用来收集新闻，不再进页面。</li>
<li><strong>时间线改成快讯形式（按你给的 7×24 截图）：</strong>每条一行标题，加今值、预测、偏离，以及“之后预期”（例如 12 月加息概率）；详情折叠，点“展开详情”才看事前预期、实际、之后预期和来源。最新在前。给 agent 读的 <code>&lt;节点&gt;.md</code> 也是一事一行（约 3KB），详情在 <code>.full.md</code>。</li>
<li><strong>规模：</strong>10 个节点共 {dev} 个偏离事件、{keep} 个“保持”（事前有明确预期、事后没变）。数值型的 {chk} 个由脚本核对偏离方向与数值是否一致，{bad} 个不一致（已在页面标出）。事前基准的来源级别：一手 {lv['一手']}、转述 {lv['转述']}、聚合 {lv['聚合']}；检索台账能对上的 {back} 个。</li>
<li><strong>局限，请知道：</strong>事件由 Codex 联网提炼，我只能抽查，召回率没有估计；“事前预期”有的是共识预测（可核对），有的是市场隐含或叙事（地缘事件，基准更软）；偏离方向由 Codex 给出、脚本只核对有数值的部分。</li>
</ul>
<strong>你要看的：</strong><code>wt-recent/graph/50_recent/views/index.html</code>。每个节点：参考走势，然后是预期时间线。
</div>

<h2>各节点概况</h2>
<table><tr><th>节点</th><th>偏离事件</th><th>保持</th><th>数值核对</th><th>方向与数值不一致</th><th>基准来源 一手／转述／聚合</th></tr>{rows}</table>
{spot_html}
<h2>工程上我自己定了的（不影响内容，提一嘴）</h2>
<ul>
<li>旧的 65 条表态记录和价格反应表没有删，降级为“预测者快照”和 <code>.full.md</code> 的附录，标明“不等于预期变化”。</li>
<li>走势图去掉事件标注，也去掉阶梯预测曲线。要不要把事件放回曲线，等时间线提炼够了再看。</li>
<li>给 agent 读的 <code>&lt;节点&gt;.md</code> 是紧凑视图：参考走势近 10 日、偏离之后的预期、时间线、预测者快照；<code>.full.md</code> 多两个附录。</li>
<li>走势图和提炼任务的脚本：<code>render.py</code>（渲染）、<code>expect_jobs.py</code>（提炼）；运行方法见 <code>RUNBOOK.md</code>。</li>
</ul>
</main></body></html>"""
    (WS / "boss.html").write_text(page, encoding="utf-8")
    print("写入 boss.html，", len(page), "字符")


if __name__ == "__main__":
    main()
