"""将现有 10 个节点的 events/*.expect.jsonl 迁移到快图 v3 结构：
  - graph/50_recent/shocks.jsonl（去重后的全局唯一冲击表）
  - graph/50_recent/nodes/<中文节点名>.jsonl（慢图同构节点预期变化/保持）
  - graph/50_recent/claims/<中文节点名>.jsonl（各节点截至 2026-12-03 的轻量活跃主线）

用法（在 wt-recent 根目录）：
  python3 workspaces/recent_expectations_20261202/tools/migrate_to_v3.py
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
RECENT = ROOT / "graph" / "50_recent"
EVD = RECENT / "events"
CATALOG = ROOT / "graph" / "00_start" / "catalog_index.json"


def load_catalog_types():
    d = json.loads(CATALOG.read_text(encoding="utf-8"))
    m = {}
    for g in d.get("concepts", []):
        for it in g.get("items", []):
            m[it["name"]] = "对象"
    for g in d.get("mechanisms", []):
        for it in g.get("items", []):
            m[it["name"]] = "关系"
    return m


def classify_shock_id(r):
    d = r.get("date") or ""
    t = (r.get("title") or "") + " " + (r.get("event") or "")
    if d == "2026-11-03" and "JOLTS" in t:
        return "2026-11-03-us-jolts-sep"
    if d == "2026-11-04" and ("万斯" in t or "两院" in t):
        return "2026-11-04-us-midterm-iran-oil"
    if d == "2026-11-05" and ("油轮" in t or "触雷" in t):
        return "2026-11-05-hormuz-tanker-attack"
    if d == "2026-11-05" and ("芯片" in t or "抛售" in t):
        return "2026-11-05-ai-chip-selloff"
    if d == "2026-11-06" and "非农" in t:
        return "2026-11-06-us-nfp-oct"
    if d == "2026-11-06" and ("数据中心" in t or "抛售" in t):
        return "2026-11-06-datacenter-selloff-boj"
    if d == "2026-11-08" and "特朗普" in t:
        return "2026-11-08-trump-iran-talks"
    if d == "2026-11-10" and "核心CPI" in t:
        return "2026-11-10-us-core-cpi-oct"
    if d == "2026-11-10" and "CPI" in t:
        return "2026-11-10-us-headline-cpi-oct"
    if d == "2026-11-10" and "CoreWeave" in t:
        return "2026-11-10-coreweave-q3-rev"
    if d == "2026-11-12" and "辞任" in t:
        return "2026-11-12-jensen-huang-resign"
    if d == "2026-11-12" and "浅田" in t:
        return "2026-11-12-boj-asada-cautious"
    if d == "2026-11-17" and ("三季度营收" in t or "115.84" in str(r)):
        return "2026-11-17-nvda-q3-rev"
    if d == "2026-11-17" and ("FY2028" in t or "增速指引" in t):
        return "2026-11-17-nvda-fy28-guidance"
    if d == "2026-11-18" and "原油库存" in t:
        return "2026-11-18-eia-crude-inventory"
    if d == "2026-11-20" and "1年期LPR" in t:
        return "2026-11-20-cn-lpr-1y"
    if d == "2026-11-20" and "5年期" in t:
        return "2026-11-20-cn-lpr-5y"
    if d == "2026-11-20" and "Oracle" in t:
        return "2026-11-20-oracle-fcf-reiterate"
    if d == "2026-11-23" and "复任" in t:
        return "2026-11-23-jensen-huang-return"
    if d == "2026-11-24" and "Ambarella" in t:
        return "2026-11-24-ambarella-q4-guidance"
    if d == "2026-11-24" and "Dell" in t:
        return "2026-11-24-dell-q3-rev"
    if d == "2026-11-25" and "PCE" in t:
        return "2026-11-25-us-core-pce-oct"
    if d == "2026-11-29" and "OPEC" in t:
        return "2026-11-29-opec-plus-hold"
    if d == "2026-11-30" and "植田" in t:
        return "2026-11-30-boj-ueda-hike-signal"
    if d == "2026-12-01" and "JOLTS" in t:
        return "2026-12-01-us-jolts-oct"
    raise ValueError(f"未识别的旧记录: {r.get('node')} {d} {t}")


# 优先级：多节点合并时优先选口径最规范、来源级别更高的主节点记录作为 shocks.jsonl 基准
PREFERRED_NODE = {
    "2026-11-06-us-nfp-oct": "货币政策冲击的期限结构传导",
    "2026-11-10-us-core-cpi-oct": "货币政策冲击的期限结构传导",
    "2026-11-10-us-headline-cpi-oct": "人民币与离岸人民币",
    "2026-11-10-coreweave-q3-rev": "CoreWeave",
    "2026-11-23-jensen-huang-return": "CoreWeave",
    "2026-11-24-dell-q3-rev": "云服务与超大规模云厂商",
    "2026-12-01-us-jolts-oct": "货币政策冲击的期限结构传导",
}


# 10 个节点截至 2026-12-03 的初始轻量活跃主线（基于 11-03 → 12-03 已核对数据提炼）
INITIAL_CLAIMS = {
    "黄金": [
        {
            "claim_id": "黄金-利率机会成本压制",
            "as_of": "2026-12-03",
            "opened_date": "2026-11-03",
            "thesis": "美国就业与核心通胀接连超预期推升美联储12月加息定价，通过实际利率与美元渠道边际压制无息黄金，但配置买盘形成底部缓冲。",
            "status": "主导",
            "key_anchor": "COMEX黄金期货 3686.7美元/盎司（12-02）；12月加息25bp概率 ~91%",
            "latest_shock_id": "2026-12-01-us-jolts-oct",
            "falsifier": "若后续就业或通胀转弱令加息预期回落，利率压制解除；或实际利率续涨击穿前期震荡低点。"
        }
    ],
    "货币政策冲击的期限结构传导": [
        {
            "claim_id": "期限结构-12月加息定价与短端敏感",
            "as_of": "2026-12-03",
            "opened_date": "2026-11-05",
            "thesis": "非农、核心CPI与JOLTS接连偏强锁定12月加息25bp高确定性，利率重定价主要集中在短端及2027年路径，仅股市剧烈抛售时短暂触发避险回撤。",
            "status": "主导",
            "key_anchor": "美债2Y 4.84%（12-01）；CME FedWatch 12月加息25bp概率 91.5%（12-03）",
            "latest_shock_id": "2026-12-01-us-jolts-oct",
            "falsifier": "12月非农或CPI显著低于预期，导致12月加息概率跌破50%或2027年加息次数预期下修。"
        }
    ],
    "原油供给冲击的宏观传导": [
        {
            "claim_id": "原油-中东地缘溢价回吐与累库压制",
            "as_of": "2026-12-03",
            "opened_date": "2026-11-04",
            "thesis": "美伊局势缓和信号压低地缘风险溢价，叠加EIA商业原油库存大幅超预期累库与OPEC+维持产量目标，油价中枢自百元上方回落至90美元附近震荡。",
            "status": "主导",
            "key_anchor": "Brent期货 ~92美元/桶；EIA商业原油单周+340万桶",
            "latest_shock_id": "2026-11-29-opec-plus-hold",
            "falsifier": "霍尔木兹海峡航运再遇实质性中断，或OPEC+意外宣布额外减产。"
        }
    ],
    "CoreWeave": [
        {
            "claim_id": "CoreWeave-高增长兑现与英伟达生态绑定",
            "as_of": "2026-12-03",
            "opened_date": "2026-11-10",
            "thesis": "三季度营收超一致预期验证AI云交付节奏，黄仁勋复任英伟达CEO缓和了此前因管理层变动引发的生态支持与客户融资担忧。",
            "status": "博弈中",
            "key_anchor": "Q3营收 36.61亿美元（预期35.4亿）；英伟达生态支持预期修复",
            "latest_shock_id": "2026-11-23-jensen-huang-return",
            "falsifier": "大客户资本开支指引下修，或项目融资利差与信用条件再度收紧。"
        }
    ],
    "HBM与存储芯片": [
        {
            "claim_id": "HBM-AI算力链景气延续与边缘端分化",
            "as_of": "2026-12-03",
            "opened_date": "2026-11-10",
            "thesis": "英伟达、Dell与CoreWeave三季报集体超预期支撑数据中心AI服务器与HBM高端存储需求，但Ambarella指引走弱提示非AI/边缘芯片仍在承压。",
            "status": "主导",
            "key_anchor": "英伟达Q3营收 1158.4亿美元；Dell Q3营收 549.4亿美元",
            "latest_shock_id": "2026-11-24-dell-q3-rev",
            "falsifier": "12-17美光财报显示HBM出货增速或毛利率不及预期，或云厂商削减资本开支。"
        }
    ],
    "云服务与超大规模云厂商": [
        {
            "claim_id": "云厂商-AI资本开支扩张与现金流约束并存",
            "as_of": "2026-12-03",
            "opened_date": "2026-11-10",
            "thesis": "上游英伟达高增速指引与Dell AI订单管线验证云算力需求强劲，Oracle重申自由现金流目标显示市场持续紧盯高资本开支下的现金流兑现。",
            "status": "主导",
            "key_anchor": "英伟达FY28增速指引 75%；Oracle自由现金流目标下界 300亿美元",
            "latest_shock_id": "2026-11-24-dell-q3-rev",
            "falsifier": "12-14 Oracle财报云基础设施增速放缓或自由现金流转正路径推迟。"
        }
    ],
    "日本银行与YCC": [
        {
            "claim_id": "日银-12月加息定价逼近高确定性",
            "as_of": "2026-12-03",
            "opened_date": "2026-11-06",
            "thesis": "尽管11月初全球科技股抛售一度打压加息押注、审议委员浅田表态谨慎，但11-30植田释放明确信号将下次会议纳入加息决策，OIS定价跃升至高位。",
            "status": "主导",
            "key_anchor": "日银12月加息OIS概率 86.4%（11-30，注：需复核一手原文）",
            "latest_shock_id": "2026-11-30-boj-ueda-hike-signal",
            "falsifier": "12-18日银会议意外按兵不动，或会前出现偏鸽官员放风。"
        }
    ],
    "人民币与离岸人民币": [
        {
            "claim_id": "人民币-美债强利率外部约束与国内政策定力",
            "as_of": "2026-12-03",
            "opened_date": "2026-11-06",
            "thesis": "美国非农与CPI超预期强化美元与美债收益率外部压力，国内11月1年期LPR维持3.0%不变，汇率预期围绕中美利差与国内稳增长节奏拉锯。",
            "status": "博弈中",
            "key_anchor": "1年期LPR 3.0%（11-20维持）；美联储12月加息概率高位",
            "latest_shock_id": "2026-11-20-cn-lpr-1y",
            "falsifier": "美联储转鸽令美元快速回落，或国内11月经济/金融数据显著超预期。"
        }
    ],
    "比特币": [
        {
            "claim_id": "比特币-高利率路径下的流动性敏感定价",
            "as_of": "2026-12-03",
            "opened_date": "2026-11-06",
            "thesis": "美国10月非农、核心CPI及核心PCE接连超预期推升12月加息定价，宏观流动性收紧预期成为近期加密资产风险偏好的核心外部锚。",
            "status": "主导",
            "key_anchor": "10月核心PCE同比 3.3%（预期3.2%）；12月加息25bp概率 ~98%（公布后快照）",
            "latest_shock_id": "2026-11-25-us-core-pce-oct",
            "falsifier": "利率路径转向宽松，或出现独立于宏观流动性的加密监管/ETF巨额流入冲击。"
        }
    ],
    "房地产融资与住房按揭": [
        {
            "claim_id": "地产按揭-基准利率按兵不动与量价筑底观察",
            "as_of": "2026-12-03",
            "opened_date": "2026-11-20",
            "thesis": "11月5年期以上LPR按预期维持3.5%不变，近期缺乏新增利率端宽松冲击，市场焦点转向月度70城房价与销售数据的边际企稳验证。",
            "status": "博弈中",
            "key_anchor": "5年期以上LPR 3.5%（11-20维持）",
            "latest_shock_id": "2026-11-20-cn-lpr-5y",
            "falsifier": "12月中旬公布的11月70城房价上涨城市数或销售面积出现超预期改善/恶化。"
        }
    ],
}


def main():
    cat_types = load_catalog_types()
    grouped = {}
    all_rows = []
    for p in sorted(EVD.glob("*.expect.jsonl")):
        node = p.name.replace(".expect.jsonl", "")
        for line in p.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s:
                continue
            r = json.loads(s)
            r["node"] = node
            sid = classify_shock_id(r)
            grouped.setdefault(sid, []).append(r)
            all_rows.append((sid, r))

    shocks = []
    for sid, items in sorted(grouped.items()):
        pref = PREFERRED_NODE.get(sid)
        main_r = next((x for x in items if x["node"] == pref), items[0])
        main_b = main_r.get("baseline") or {}
        alts = []
        seen_alt = {(str(main_b.get("value")), str(main_b.get("unit") or ""))}
        for x in items:
            xb = x.get("baseline") or {}
            k = (str(xb.get("value")), str(xb.get("unit") or ""))
            if xb.get("value") is not None and k not in seen_alt:
                seen_alt.add(k)
                pub = ((xb.get("source") or {}).get("publisher") or x["node"])
                alts.append({"value": xb.get("value"), "unit": xb.get("unit"), "note": f"{pub}口径（原见「{x['node']}」）"})
        shock = {
            "shock_id": sid,
            "date": main_r.get("date"),
            "kind": main_r.get("kind"),
            "title": main_r.get("title") or (main_r.get("event") or "")[:24],
            "event": main_r.get("event"),
            "baseline": main_b,
            "alt_baselines": alts,
            "actual": main_r.get("actual") or {},
            "deviation": {
                "direction": (main_r.get("deviation") or {}).get("direction"),
                "size": (main_r.get("deviation") or {}).get("size"),
                "unit": (main_r.get("deviation") or {}).get("unit"),
            },
            "gist": main_r.get("gist"),
            "source_level": main_r.get("baseline_level") or "聚合",
            "source_backed": bool(main_r.get("baseline_backed")),
        }
        shocks.append(shock)

    shocks.sort(key=lambda x: (x.get("date") or "", x["shock_id"]))
    (RECENT / "shocks.jsonl").write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in shocks) + "\n", encoding="utf-8"
    )

    nodes_dir = RECENT / "nodes"
    nodes_dir.mkdir(parents=True, exist_ok=True)
    by_node = {}
    for sid, r in all_rows:
        node = r["node"]
        by_node.setdefault(node, []).append((sid, r))

    for node, items in sorted(by_node.items()):
        items.sort(key=lambda pair: (pair[1].get("date") or "", pair[0]))
        out = []
        for idx, (sid, r) in enumerate(items, 1):
            af = dict(r.get("after") or {})
            af["level"] = r.get("after_level") or "聚合"
            af["backed"] = bool(r.get("after_backed"))
            out.append({
                "entry_id": f"{r.get('date')}-{node}-{idx:02d}",
                "date": r.get("date"),
                "node": node,
                "node_type": cat_types.get(node, "对象"),
                "shock_id": sid,
                "status": r.get("status") or "偏离",
                "holder": r.get("holder"),
                "after_label": r.get("after_label"),
                "after": af,
                "node_note": (r.get("deviation") or {}).get("note") or "",
                "gist": r.get("gist"),
            })
        (nodes_dir / f"{node}.jsonl").write_text(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in out) + "\n", encoding="utf-8"
        )

    claims_dir = RECENT / "claims"
    claims_dir.mkdir(parents=True, exist_ok=True)
    for node, clist in sorted(INITIAL_CLAIMS.items()):
        rows = []
        for c in clist:
            c2 = dict(c)
            c2["node"] = node
            c2["node_type"] = cat_types.get(node, "对象")
            rows.append(c2)
        (claims_dir / f"{node}.jsonl").write_text(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in rows) + "\n", encoding="utf-8"
        )

    print(f"迁移完成：去重 shocks={len(shocks)}（原 {len(all_rows)} 条节点记录），nodes={len(by_node)}，claims={len(INITIAL_CLAIMS)}")


if __name__ == "__main__":
    main()
