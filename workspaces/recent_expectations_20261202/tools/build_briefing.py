"""生成「市场分歧与下周看点」（views/briefing.md + briefing.json）。

从当前快图的 48 条活跃主线（claims/*.jsonl）、最新 shocks.jsonl、慢层邻接关系（含 parent_ids）
以及华尔街见闻未来 7 天预告日历（jobs/wscn/*upcoming*.json），自动整理：
  1. 当前市场核心多空分歧（自然新闻语言，基于相邻节点的真实主导/博弈主线）
  2. 未来一周关键日程与看点（哪些日程可能打破哪组分歧）

用法（在 wt-recent 根目录）：
  python3 workspaces/recent_expectations_20261202/tools/build_briefing.py --as-of 2026-12-11
"""
import argparse
import datetime
import html
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
RECENT = ROOT / "graph" / "50_recent"
WSCN_DIR = ROOT / "workspaces" / "recent_expectations_20261202" / "jobs" / "wscn"


def E(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def read_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def load_latest_claims(as_of):
    by_node = {}
    for p in sorted((RECENT / "claims").glob("*.jsonl")):
        node = p.stem.replace("／", "/")
        latest = {}
        for c in read_jsonl(p):
            if as_of and (c.get("as_of") or "") > as_of:
                continue
            cid = c["claim_id"]
            if cid not in latest or (c.get("as_of") or "") >= (latest[cid].get("as_of") or ""):
                latest[cid] = c
        if latest:
            by_node[node] = list(latest.values())
    return by_node


def load_upcoming_calendar(as_of, days=7):
    """读取 jobs/wscn/ 下覆盖 (as_of, as_of+days] 的高重要度预告日程。"""
    d0 = datetime.date.fromisoformat(as_of)
    d1 = (d0 + datetime.timedelta(days=days)).isoformat()
    seen = set()
    items = []
    for p in sorted(WSCN_DIR.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        for m in data.get("macro", []):
            md = m.get("date") or ""
            if not (as_of < md <= d1):
                continue
            if (m.get("importance") or 0) < 3:
                continue
            if m.get("country") not in ("美国", "中国", "日本", "欧元区", "英国"):
                continue
            key = (m.get("time_bjt"), m.get("country"), m.get("title"))
            if key in seen:
                continue
            seen.add(key)
            items.append(m)
    items.sort(key=lambda x: (x.get("time_bjt") or "", x.get("country") or ""))
    return items


def build_divergences(claims_by_node):
    """基于当前各节点真实活跃主线，提炼跨节点与节点内的核心市场分歧（自然新闻语言）。"""
    def get_text(node, status=None):
        cs = claims_by_node.get(node) or []
        if status:
            cs = [c for c in cs if c.get("status") == status]
        return cs[0] if cs else None

    divergences = []

    # 1. 美国利率：美联储坚持加息 vs 就业意外转弱
    fed = get_text("美联储与FOMC", "主导")
    pol = get_text("政策利率与目标区间")
    curv = get_text("货币政策冲击的期限结构传导")
    if fed and (pol or curv):
        divergences.append({
            "title": "美联储坚持抗通胀加息，但就业转弱正在约束明年路径",
            "nodes": ["美联储与FOMC", "政策利率与目标区间", "货币政策冲击的期限结构传导"],
            "side_a": f"鹰派主线（美联储与FOMC）：{fed['thesis']}（{fed['key_anchor']}）",
            "side_b": f"增长约束（政策利率/期限结构）：{(curv or pol)['thesis']}",
            "watch": "下周二美国 11 月 PPI、周三零售销售，检验通胀黏性与需求降温哪边占上风。",
        })

    # 2. 日元与日本央行：12月加息几乎定价 vs 日元依然走弱
    boj = get_text("日本银行与YCC", "主导")
    jpy = get_text("日元", "主导")
    if boj and jpy:
        divergences.append({
            "title": "日银 12 月加息已成共识，但汇率仍被美日利差压制",
            "nodes": ["日本银行与YCC", "日元", "美元"],
            "side_a": f"加息落地（日本银行与YCC）：{boj['thesis']}",
            "side_b": f"汇率钝化（日元）：{jpy['thesis']}",
            "watch": "下周五（12-18）日本央行决议及会后指引：若仅兑现 25bp 且对 1 月连加偏谨慎，日元反弹空间仍受限。",
        })

    # 3. AI 算力链：定制芯片与云资产层融资改善 vs 龙头治理与母公司信用承压
    cw = get_text("CoreWeave", "主导")
    cds = get_text("AI相关企业CDS", "主导")
    gpu = get_text("GPU与AI加速器", "主导")
    sox = get_text("费城半导体指数SOX", "主导")
    if (cw or gpu) and (cds or sox):
        divergences.append({
            "title": "AI 算力需求与项目融资分化：博通/预付款走强，甲骨文 CDS 与龙头治理承压",
            "nodes": ["CoreWeave", "AI相关企业CDS", "GPU与AI加速器", "费城半导体指数SOX"],
            "side_a": f"景气与资产层改善：{(gpu or cw)['thesis']}",
            "side_b": f"信用与估值折价：{(cds or sox)['thesis']}",
            "watch": "下周一（12-14）甲骨文财报、周四（12-17）美光财报，直接验证云厂商现金流与 HBM 需求兑现。",
        })

    # 4. 黄金：ETF 资金转流出 vs 央行购金托底
    gold_dom = get_text("黄金", "主导")
    cb_gold = get_text("央行购金与黄金需求结构", "主导")
    if gold_dom and cb_gold:
        divergences.append({
            "title": "黄金短期承接转弱，但官方购金托底仍在",
            "nodes": ["黄金", "央行购金与黄金需求结构"],
            "side_a": f"短期资金流出（黄金）：{gold_dom['thesis']}",
            "side_b": f"长期买盘托底（央行购金）：{cb_gold['thesis']}",
            "watch": "美债实际利率与美元走势（受 PPI、零售与欧日央行决议牵动）决定金价是否下探支撑。",
        })

    # 5. 原油：过剩与累库压制 vs 地缘航运风险
    oil_dom = get_text("原油与Brent/WTI", "主导")
    oil_con = get_text("原油与Brent/WTI", "博弈中")
    if oil_dom and oil_con:
        divergences.append({
            "title": "原油在累库过剩与地缘扰动之间拉锯",
            "nodes": ["原油与Brent/WTI", "原油供给冲击的宏观传导"],
            "side_a": f"偏宽松主线：{oil_dom['thesis']}",
            "side_b": f"供给扰动支线：{oil_con['thesis']}",
            "watch": "每周 EIA 库存与中东/俄乌航运设施动态。",
        })

    # 6. 中国政策：适度宽松定调明确，但工具落地方式仍在博弈
    pboc_dom = get_text("中国人民银行", "主导")
    pboc_con = get_text("中国人民银行", "博弈中")
    if pboc_dom and pboc_con:
        divergences.append({
            "title": "国内延续适度宽松定调，工具落地节奏与地产企稳待验证",
            "nodes": ["中国人民银行", "A股市场", "房地产融资与住房按揭"],
            "side_a": f"政策定调：{pboc_dom['thesis']}",
            "side_b": f"工具博弈：{pboc_con['thesis']}",
            "watch": "下周中国 11 月工业增加值、社零、70 城房价及社融数据。",
        })

    return divergences


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--as-of", default="2026-12-11")
    ap.add_argument("--days", type=int, default=7)
    a = ap.parse_args()

    claims = load_latest_claims(a.as_of)
    divs = build_divergences(claims)
    upcoming = load_upcoming_calendar(a.as_of, a.days)

    # 过滤掉纯会议/非核心噪音，保留重点宏观数据、央行决议与龙头财报
    key_kws = ("利率", "决议", "央行", "PPI", "CPI", "零售", "社融", "房价", "工业", "GDP", "PMI", "甲骨文", "美光", "Oracle", "Micron", "新闻发布会", "库存")
    watch_cal = [m for m in upcoming if any(k in (m.get("title") or "") for k in key_kws) or m.get("forecast")]
    watch_cal = watch_cal[:18]

    payload = {
        "as_of": a.as_of,
        "divergences": divs,
        "upcoming": watch_cal,
    }
    views_dir = RECENT / "views"
    views_dir.mkdir(parents=True, exist_ok=True)
    (views_dir / "briefing.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = [
        f"---",
        f"type: market_briefing",
        f"as_of: {a.as_of}",
        f"generated: true",
        f"---",
        f"",
        f"# 市场分歧与下周看点（截至 {a.as_of}）",
        f"",
        f"## 一、当前市场核心多空分歧",
        f"",
    ]
    for i, d in enumerate(divs, 1):
        lines.append(f"### {i}. {d['title']}")
        lines.append(f"- 涉及节点：{'、'.join(d['nodes'])}")
        lines.append(f"- **多方/主线**：{d['side_a']}")
        lines.append(f"- **反方/掣肘**：{d['side_b']}")
        lines.append(f"- **破局看点**：{d['watch']}")
        lines.append("")

    lines += [f"## 二、未来 {a.days} 天重点日程（华尔街见闻日历，精确北京时间）", ""]
    if watch_cal:
        lines += ["| 时间（北京时间） | 国家/地区 | 事件 | 市场预期 | 前值 |", "|---|---|---|---|---|"]
        for m in watch_cal:
            f_str = f"{m['forecast']}{m['unit']}" if m.get("forecast") else "—"
            p_str = f"{m['previous']}{m['unit']}" if m.get("previous") else "—"
            lines.append(f"| {(m.get('time_bjt') or '')[5:16]} | {m.get('country')} | {m.get('title')} | {f_str} | {p_str} |")
    else:
        lines.append("暂无未来一周预告数据。")
    lines.append("")

    (views_dir / "briefing.md").write_text("\n".join(lines), encoding="utf-8")

    # ---- 独立 HTML 简报（报纸质感，亮暗模式自适应） ----
    div_blocks = []
    for i, d in enumerate(divs, 1):
        tags = "".join(f'<span class="tag">{E(n)}</span>' for n in d["nodes"])
        div_blocks.append(
            f'<article class="div-card">'
            f'<div class="div-head"><span class="num">0{i}</span><h3>{E(d["title"])}</h3></div>'
            f'<div class="tags">{tags}</div>'
            f'<div class="sides">'
            f'<div class="side a"><div class="lbl">主线 / 多方逻辑</div><p>{E(d["side_a"])}</p></div>'
            f'<div class="side b"><div class="lbl">掣肘 / 反方逻辑</div><p>{E(d["side_b"])}</p></div>'
            f'</div>'
            f'<div class="watch"><b>破局看点：</b>{E(d["watch"])}</div>'
            f'</article>'
        )

    cal_rows_list = []
    for m in watch_cal:
        f_txt = f"{m['forecast']}{m['unit']}" if m.get("forecast") else "—"
        p_txt = f"{m['previous']}{m['unit']}" if m.get("previous") else "—"
        cal_rows_list.append(
            f'<tr><td class="nw">{E((m.get("time_bjt") or "")[5:16])}</td>'
            f'<td class="nw"><span class="cty">{E(m.get("country"))}</span></td>'
            f'<td>{E(m.get("title"))}</td>'
            f'<td class="nw numcol">{E(f_txt)}</td>'
            f'<td class="nw numcol mut">{E(p_txt)}</td></tr>'
        )
    cal_rows = "".join(cal_rows_list)

    css = """<style>
:root{--bg:#f9f7f2;--card:#fff;--fg:#1e1e1e;--mut:#6b6b6b;--line:#e4dfd5;--acc:#1f4e8c;--a-bg:#eef4fb;--b-bg:#fdf3ed;--a-bd:#2b6cb0;--b-bd:#c05621;--w-bg:#f4f1ea}
@media(prefers-color-scheme:dark){:root{--bg:#151619;--card:#1d1f24;--fg:#e8e5de;--mut:#9aa0a8;--line:#2e3138;--acc:#7aa8f8;--a-bg:rgba(66,133,244,.12);--b-bg:rgba(234,134,76,.12);--a-bd:#63a4ff;--b-bd:#f0945d;--w-bg:#24272e}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15.5px/1.72 -apple-system,"PingFang SC","Microsoft YaHei","Noto Sans SC",sans-serif}
main{max-width:56rem;margin:0 auto;padding:2rem 18px 4rem}
header.top{border-bottom:2px solid var(--fg);padding-bottom:1rem;margin-bottom:1.8rem}
.kicker{font-size:.82rem;letter-spacing:.08em;color:var(--mut);text-transform:uppercase;margin:0 0 .3rem}
h1{font-size:1.75rem;margin:.1rem 0 .4rem;line-height:1.25}
.sub{color:var(--mut);font-size:.92rem;margin:0;display:flex;flex-wrap:wrap;gap:.8rem;align-items:center}
.sub a{color:var(--acc);text-decoration:none;font-weight:500}.sub a:hover{text-decoration:underline}
h2{font-size:1.2rem;margin:2rem 0 .9rem;padding-left:.6rem;border-left:4px solid var(--acc)}
.div-card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:1.1rem 1.25rem;margin-bottom:1rem;box-shadow:0 1px 3px rgba(0,0,0,.03)}
.div-head{display:flex;align-items:baseline;gap:.6rem}.div-head .num{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.88rem;color:var(--acc);font-weight:700}
.div-head h3{margin:0;font-size:1.08rem;line-height:1.4}
.tags{margin:.45rem 0 .8rem;display:flex;flex-wrap:wrap;gap:.4rem}
.tag{font-size:.78rem;padding:.1rem .5rem;border-radius:999px;background:var(--w-bg);color:var(--mut);border:1px solid var(--line)}
.sides{display:grid;grid-template-columns:1fr 1fr;gap:.8rem}@media(max-width:680px){.sides{grid-template-columns:1fr}}
.side{padding:.65rem .85rem;border-radius:8px;border-left:3px solid var(--line)}.side.a{background:var(--a-bg);border-left-color:var(--a-bd)}.side.b{background:var(--b-bg);border-left-color:var(--b-bd)}
.side .lbl{font-size:.78rem;font-weight:700;color:var(--mut);margin-bottom:.25rem}.side p{margin:0;font-size:.93rem}
.watch{margin-top:.8rem;padding:.55rem .8rem;border-radius:6px;background:var(--w-bg);font-size:.92rem}
.cal-box{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:.4rem 1rem 1rem;overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:.92rem}th,td{padding:.55rem .5rem;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-size:.82rem;color:var(--mut);font-weight:600}tr:last-child td{border-bottom:none}
.nw{white-space:nowrap}.numcol{font-variant-numeric:tabular-nums;font-weight:600}.mut{color:var(--mut);font-weight:400}
.cty{font-size:.78rem;padding:.1rem .4rem;border-radius:4px;background:var(--w-bg);border:1px solid var(--line)}
footer{margin-top:2.5rem;padding-top:1rem;border-top:1px solid var(--line);color:var(--mut);font-size:.84rem}
</style>"""

    html_doc = (
        f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>市场分歧与下周看点｜截至 {E(a.as_of)}</title>{css}</head><body><main>'
        f'<header class="top"><p class="kicker">金融认知图谱 · 每周市场简报</p>'
        f'<h1>市场分歧与下周看点</h1>'
        f'<p class="sub"><span>数据截至 {E(a.as_of)}</span><span>·</span><span>核心分歧 {len(divs)} 组</span><span>·</span><span>未来 {a.days} 天重点日程 {len(watch_cal)} 项</span><span>·</span><a href="index.html">返回快图总览 →</a></p></header>'
        f'<section><h2>一、当前市场核心多空分歧</h2>{"".join(div_blocks)}</section>'
        f'<section><h2>二、未来 {a.days} 天重点日程（北京时间）</h2><div class="cal-box">'
        f'<table><thead><tr><th>北京时间</th><th>地区</th><th>事件</th><th>市场预期</th><th>前值</th></tr></thead><tbody>{cal_rows}</tbody></table>'
        f'</div></section>'
        f'<footer>本简报由 <code>build_briefing.py</code> 基于截至 {E(a.as_of)} 的活跃主线与华尔街见闻日历自动生成。</footer>'
        f'</main></body></html>'
    )
    (views_dir / "briefing.html").write_text(html_doc, encoding="utf-8")
    print(f"已生成「市场分歧与下周看点」（截至 {a.as_of}）：分歧 {len(divs)} 组，重点日程 {len(watch_cal)} 条 -> views/briefing.html & briefing.md")


if __name__ == "__main__":
    main()
