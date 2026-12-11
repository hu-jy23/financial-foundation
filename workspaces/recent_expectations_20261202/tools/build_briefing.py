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
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
RECENT = ROOT / "graph" / "50_recent"
WSCN_DIR = ROOT / "workspaces" / "recent_expectations_20261202" / "jobs" / "wscn"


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
    print(f"已生成「市场分歧与下周看点」（截至 {a.as_of}）：分歧 {len(divs)} 组，重点日程 {len(watch_cal)} 条 -> views/briefing.md")


if __name__ == "__main__":
    main()
