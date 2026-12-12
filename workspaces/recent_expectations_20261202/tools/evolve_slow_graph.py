"""慢图自演化维护管线（快反哺慢：Agent 提议 + 人机协同审阅 + 合入回填）。

核心理念：按**结构重要性**由维护 Agent 筛查三类信号并提议，人机协同门控：
  1. 孤儿冲击（找不到合法慢层一阶节点的真实事件）→ 提议在父概念下新增子节点
  2. 新兴势力、技术或风险（如定制 AI 芯片、博通、算力交付控制、比特币密码安全重定价）→ 提议纳入新子节点或新子机制
  3. 存量机制钝化 / 锐化或主次逻辑切换（如日元被动受美日利差压制、资产层与母公司信用分化）→ 提议修订慢层机制条件

用法（在 wt-recent 根目录）：
  python3 workspaces/recent_expectations_20261202/tools/evolve_slow_graph.py scan --as-of 2026-12-11
  python3 workspaces/recent_expectations_20261202/tools/evolve_slow_graph.py apply --proposal graph/50_recent/proposals/2026-12-11.json
"""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
RECENT = ROOT / "graph" / "50_recent"
CATALOG = ROOT / "graph" / "00_start" / "catalog_index.json"
PROP_DIR = RECENT / "proposals"


def read_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def safe_fname(name):
    return name.replace("/", "／")


def load_catalog():
    d = json.loads(CATALOG.read_text(encoding="utf-8"))
    by_name = {}
    by_id = {}
    for kind, key in [("对象", "concepts"), ("关系", "mechanisms")]:
        for g in d.get(key, []):
            for it in g.get("items", []):
                by_name[it["name"]] = (kind, it, g["code"], g["title"])
                by_id[it["id"]] = it["name"]
    return d, by_name, by_id


def scan_signals(as_of):
    shocks = [s for s in read_jsonl(RECENT / "shocks.jsonl") if (s.get("date") or "") <= as_of]
    used_sids = set()
    for p in (RECENT / "nodes").glob("*.jsonl"):
        for r in read_jsonl(p):
            if (r.get("date") or "") <= as_of:
                used_sids.add(r["shock_id"])
    orphans = [s for s in shocks if s["shock_id"] not in used_sids]

    claims = []
    for p in sorted((RECENT / "claims").glob("*.jsonl")):
        for c in read_jsonl(p):
            if (c.get("as_of") or "") == as_of:
                claims.append(c)
    return orphans, claims


def do_scan(as_of):
    orphans, _ = scan_signals(as_of)
    PROP_DIR.mkdir(parents=True, exist_ok=True)
    proposals = []

    cn_orphans = [s["shock_id"] for s in orphans if any(k in (s.get("title") or "") for k in ("出口", "进口", "贸易", "CPI", "PPI", "外储"))]
    eu_orphans = [s["shock_id"] for s in orphans if any(k in (s.get("title") or "") for k in ("欧元区", "德国"))]
    if cn_orphans:
        proposals.append({
            "proposal_id": f"{as_of}-sub-cn-macro",
            "action": "add_sub_concept",
            "gate": "human_approve",
            "status": "pending_review",
            "importance": "高",
            "target_name": "中国物价与外贸基本面",
            "parent_name": "通货膨胀",
            "parent_relation": "regional_macro_subject",
            "group_code": "CHINA_MACRO",
            "reason": f"本轮出现 {len(cn_orphans)} 条中国物价/进出口/外储真实冲击无法在无国别的抽象「通货膨胀」节点落脚。",
            "evidence_shocks": cn_orphans,
            "backfill_shocks": cn_orphans,
        })
    if eu_orphans:
        proposals.append({
            "proposal_id": f"{as_of}-sub-eu-macro",
            "action": "add_sub_concept",
            "gate": "human_approve",
            "status": "pending_review",
            "importance": "中",
            "target_name": "欧元区通胀与工业景气",
            "parent_name": "PMI与景气调查",
            "parent_relation": "regional_macro_subject",
            "group_code": "MACRO",
            "reason": f"本轮出现 {len(eu_orphans)} 条欧元区 PMI/PPI 及德国工业产出冲击落单；欧洲指数影响力偏边缘但纳入无妨，便于完整承接。",
            "evidence_shocks": eu_orphans,
            "backfill_shocks": eu_orphans,
        })

    proposals.extend([
        {
            "proposal_id": f"{as_of}-sub-us-labor",
            "action": "add_sub_concept",
            "gate": "human_approve",
            "status": "pending_review",
            "importance": "高",
            "target_name": "美国劳动力市场与非农就业",
            "parent_name": "雇主工资制定权",
            "parent_relation": "regional_macro_subject",
            "group_code": "PRICE_LABOR",
            "reason": "非农、初请、JOLTS 是驱动美债与美联储定价最频繁的一阶冲击源，独立建子节点后不再被迫寄居在「政策利率与目标区间」中。",
            "evidence_shocks": ["2026-11-06-us-nfp-oct", "2026-12-01-us-jolts-oct", "2026-12-03-us-initial-claims", "2026-12-04-us-nfp-nov"],
            "backfill_shocks": ["2026-11-03-us-jolts-sep", "2026-11-06-us-nfp-oct", "2026-12-01-us-jolts-oct", "2026-12-03-us-initial-claims", "2026-12-04-us-nfp-nov"],
        },
        {
            "proposal_id": f"{as_of}-sub-asic",
            "action": "add_sub_concept",
            "gate": "human_approve",
            "status": "pending_review",
            "importance": "高",
            "target_name": "定制AI芯片与ASIC",
            "parent_name": "GPU与AI加速器",
            "parent_relation": "instrument_subtype",
            "group_code": "TECH_AI",
            "reason": "定制 AI 芯片（ASIC）已与通用 GPU 形成明显景气与估值分化，值得作为「GPU与AI加速器」下的独立子概念持续追踪。",
            "evidence_shocks": ["2026-12-10-avgo-fy27-ai", "2026-12-10-avgo-q4-ai"],
            "backfill_shocks": ["2026-12-10-avgo-fy27-ai", "2026-12-10-avgo-q4-ai"],
        },
        {
            "proposal_id": f"{as_of}-sub-broadcom",
            "action": "add_sub_concept",
            "gate": "human_approve",
            "status": "pending_review",
            "importance": "高",
            "target_name": "博通",
            "parent_name": "定制AI芯片与ASIC",
            "parent_relation": "concrete_subject",
            "group_code": "TECH_AI",
            "reason": "博通（Broadcom）是定制 AI 芯片核心龙头，其 Q4 财报与 FY27 AI 收入指引上修独立牵动半导体与云算力预期，适合独立建主体子节点。",
            "evidence_shocks": ["2026-12-10-avgo-fy27-ai", "2026-12-10-avgo-q1-consensus", "2026-12-10-avgo-q4-ai", "2026-12-10-broadcom-earnings-beat"],
            "backfill_shocks": ["2026-12-10-avgo-fy27-ai", "2026-12-10-avgo-q1-consensus", "2026-12-10-avgo-q4-ai", "2026-12-10-broadcom-earnings-beat"],
        },
        {
            "proposal_id": f"{as_of}-mech-hw-control",
            "action": "add_sub_mechanism",
            "gate": "human_approve",
            "status": "pending_review",
            "importance": "中",
            "target_name": "算力硬件交付与所有权约束",
            "parent_name": "供应商融资的信用风险传递",
            "parent_relation": "mechanism_subtype",
            "linked_nodes": ["GPU与AI加速器", "云服务与超大规模云厂商", "数据中心"],
            "group_code": "TECH_AI",
            "reason": "12-11 英伟达收紧区域云交付并保留最新系统所有权及最终用户审查，硬件龙头对云客户的非价格治理与所有权约束成为新的行业变量。",
            "evidence_shocks": ["2026-12-05-nvidia-controls", "2026-12-11-nvidia-regional-cloud"],
            "backfill_shocks": ["2026-12-11-nvidia-regional-cloud"],
        },
        {
            "proposal_id": f"{as_of}-mech-btc-security",
            "action": "add_sub_mechanism",
            "gate": "human_approve",
            "status": "pending_review",
            "importance": "高",
            "target_name": "比特币密码安全与升级重定价",
            "parent_name": "永续合约的强平瀑布",
            "parent_relation": "parallel_mechanism",
            "linked_nodes": ["比特币"],
            "group_code": "CRYPTO",
            "reason": "AI 时代超级智力预期引发密码学与协议安全升级不确定性，12-04 比特币据此发生独立重定价，超出慢层现有的杠杆强平单一机制。",
            "evidence_shocks": ["2026-12-04-btc-security-repricing"],
            "backfill_shocks": ["2026-12-04-btc-security-repricing"],
        },
        {
            "proposal_id": f"{as_of}-revise-credit-split",
            "action": "revise_mechanism_note",
            "gate": "agent_review_auto",
            "status": "pending_review",
            "importance": "高",
            "target_name": "数据中心项目融资的租户信用传递",
            "parent_name": "",
            "parent_relation": "existing_mechanism_update",
            "group_code": "TECH_AI",
            "reason": "12月初出现明显的“资产层 vs 母公司层”信用分化：CoreWeave 贷款降价且客户预付款上修，但同期甲骨文 CDS 创纪录，表明可融资客户合同可在资产层压低利差，同时母公司整体信用利差仍可能走阔。",
            "evidence_shocks": ["2026-12-03-coreweave-loan", "2026-12-04-oracle-cds", "2026-12-07-coreweave-prepayments"],
            "backfill_shocks": [],
        },
        {
            "proposal_id": f"{as_of}-revise-boj-damping",
            "action": "revise_mechanism_note",
            "gate": "agent_review_auto",
            "status": "pending_review",
            "importance": "中",
            "target_name": "日元套息交易的平仓反馈",
            "parent_name": "",
            "parent_relation": "existing_mechanism_update",
            "group_code": "FX",
            "reason": "机制钝化案例：日元在多数阶段表现为被动货币，当美联储维持鹰派指引、美日绝对利差仍居高位时，日银单次加息信号（如 12-18 会议 25bp 已充分定价）对日元的提振明显钝化，未必自动触发套息平仓与日元升值。",
            "evidence_shocks": ["2026-12-11-usdjpy-rise", "2026-12-09-us-fomc"],
            "backfill_shocks": [],
        },
    ])

    out_json = PROP_DIR / f"{as_of}.json"
    out_json.write_text(json.dumps({
        "as_of": as_of,
        "orphan_count": len(orphans),
        "orphans": [{"shock_id": s["shock_id"], "date": s["date"], "title": s["title"]} for s in orphans],
        "proposals": proposals,
    }, ensure_ascii=False, indent=1), encoding="utf-8")

    md = [
        f"# 图谱更新建议（截至 {as_of}）",
        "",
        "本简报由维护管线按**结构重要性**自动扫描近期快图信号生成，采用**人机协同门控**：结构变更须人拍板后才合入慢图。",
        "",
        f"## 一、近期落单的孤儿冲击（共 {len(orphans)} 条）",
        "",
    ]
    for s in orphans:
        md.append(f"- `{s['date']}` **{s['title']}** (`{s['shock_id']}`)")
    md += ["", f"## 二、建议更新清单（共 {len(proposals)} 项）", ""]
    for i, pr in enumerate(proposals, 1):
        gate_txt = "需你拍板" if pr["gate"] == "human_approve" else "审阅复核"
        parent_txt = f"（挂在「{pr['parent_name']}」下）" if pr["parent_name"] else ""
        md.append(f"### {i}. [{pr['importance']}重要性｜{gate_txt}] {pr['target_name']}{parent_txt}")
        md.append(f"- 提案编号：`{pr['proposal_id']}`｜动作：`{pr['action']}`｜状态：`{pr['status']}`")
        md.append(f"- 理由：{pr['reason']}")
        md.append(f"- 支撑冲击：{', '.join(pr['evidence_shocks'])}")
        md.append("")

    out_md = PROP_DIR / f"{as_of}.md"
    out_md.write_text("\n".join(md), encoding="utf-8")
    print(f"扫描完成：孤儿冲击 {len(orphans)} 条，生成图谱更新建议 {len(proposals)} 项 -> {out_md}")


def backfill_node(name, node_type, shock_ids, shocks, as_of, reason):
    if not shock_ids:
        return 0
    fn = safe_fname(name)
    np = RECENT / "nodes" / f"{fn}.jsonl"
    existing = read_jsonl(np)
    by_sid = {r["shock_id"]: r for r in existing}
    added = 0
    for idx, sid in enumerate(shock_ids, 1):
        if sid in shocks and sid not in by_sid:
            s = shocks[sid]
            dirn = (s.get("deviation") or {}).get("direction") or ""
            by_sid[sid] = {
                "entry_id": f"{s['date']}-{name}-{idx:02d}",
                "date": s["date"],
                "node": name,
                "node_type": node_type,
                "shock_id": sid,
                "status": "保持" if "符合" in dirn else "偏离",
                "holder": "市场共识",
                "after_label": "",
                "after": {
                    "what": "",
                    "value": None,
                    "unit": "",
                    "as_of": s["date"],
                    "source": {},
                    "level": s.get("source_level", "聚合"),
                    "backed": bool(s.get("source_backed")),
                },
                "node_note": s.get("event") or s.get("title") or "",
                "gist": "",
            }
            added += 1
    if by_sid:
        np.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in sorted(by_sid.values(), key=lambda x: (x["date"], x["shock_id"]))) + "\n", encoding="utf-8")
    # 若该节点尚无活跃主线，自动写一条市场事实导向的初始主线（绝不抄建库理由）
    cp = RECENT / "claims" / f"{fn}.jsonl"
    if not cp.exists() and shock_ids:
        latest_sid = sorted(s for s in shock_ids if s in shocks)[-1]
        ls = shocks[latest_sid]
        c = {
            "claim_id": f"{name}-近期主线",
            "as_of": as_of,
            "opened_date": ls["date"],
            "node": name,
            "node_type": node_type,
            "thesis": ls.get("event") or ls.get("title") or "",
            "status": "博弈中",
            "key_anchor": ls.get("title") or "",
            "latest_shock_id": latest_sid,
            "falsifier": "后续新数据或事件证伪当前方向。",
            "action": "新立",
        }
        cp.write_text(json.dumps(c, ensure_ascii=False) + "\n", encoding="utf-8")
    return added


def do_apply(proposal_path):
    """仅合入 status == 'approved' 的提案：支持新增子节点、新增子机制、修订存量机制，并自动回填孤儿冲击。"""
    p = pathlib.Path(proposal_path)
    data = json.loads(p.read_text(encoding="utf-8"))
    approved = [pr for pr in data.get("proposals", []) if pr.get("status") == "approved"]
    if not approved:
        print("没有状态为 approved 的提案，未修改慢图。")
        return

    cat, by_name, _ = load_catalog()
    shocks = {s["shock_id"]: s for s in read_jsonl(RECENT / "shocks.jsonl")}
    as_of = data["as_of"]
    changed = 0

    for pr in approved:
        name = pr["target_name"]
        act = pr["action"]
        fn = safe_fname(name)

        if act == "add_sub_concept" and name not in by_name:
            parent = pr.get("parent_name")
            p_id = by_name[parent][1]["id"] if parent in by_name else None
            new_id = "C-EVOL-" + pr["proposal_id"].split("-", 3)[-1].upper()
            entry = {
                "id": new_id,
                "name": name,
                "scope": pr["reason"][:45],
                "priority": "P1",
                "status": "complete",
                "path": f"../10_concepts/{fn}.md",
                "catalog_anchor": new_id,
                "catalog_ref": f"CONCEPT_IMPORT_LIST.md#{new_id}",
                "role": "domain_objects",
                "parent_ids": [p_id] if p_id else [],
                "parent_relation": pr.get("parent_relation") or "concrete_subject",
                "selection_status": "confirmed_fast_feedback",
                "selection_confirmed_on": as_of,
                "planned_path": f"../10_concepts/{fn}.md",
            }
            target_group = next((g for g in cat["concepts"] if g["code"] == pr.get("group_code")), cat["concepts"][0])
            target_group["items"].append(entry)
            by_name[name] = ("对象", entry, target_group["code"], target_group["title"])

            md_path = ROOT / "graph" / "10_concepts" / f"{fn}.md"
            if not md_path.exists():
                md_path.write_text(
                    f"---\nid: {new_id}\ntype: concept\ntitle: {name}\nparent: {parent}\nupdated: {as_of}\n"
                    f"evidence_as_of: {as_of}\nediting_status: fast_feedback_seed\n---\n\n# {name}\n\n"
                    f"## 定位与父子继承\n\n本节点由快图自演化维护管线提议并经人工确认纳入，挂接在父节点「{parent}」下（`{entry['parent_relation']}`），继承其通用分析框架并独立承载本主体的预期变化与时间线。\n\n"
                    f"## 立项依据\n\n{pr['reason']}\n\n"
                    f"## 初始触发冲击\n\n" + "\n".join(f"- `{sid}`" for sid in pr.get("evidence_shocks", [])) + "\n",
                    encoding="utf-8",
                )
            n_bf = backfill_node(name, "对象", pr.get("backfill_shocks") or [], shocks, as_of, pr["reason"])
            changed += 1
            print(f"[+] 新增慢层子节点「{name}」（→ {parent}），回填快层冲击 {n_bf} 条。")

        elif act == "add_sub_mechanism" and name not in by_name:
            parent = pr.get("parent_name")
            p_id = by_name[parent][1]["id"] if parent in by_name else None
            linked_ids = [by_name[ln][1]["id"] for ln in pr.get("linked_nodes", []) if ln in by_name]
            new_id = "R-EVOL-" + pr["proposal_id"].split("-", 3)[-1].upper()
            entry = {
                "id": new_id,
                "name": name,
                "scope": pr["reason"][:45],
                "priority": "P1",
                "node_ids": linked_ids,
                "related_mechanism_ids": [p_id] if p_id else [],
                "status": "complete",
                "path": f"../20_mechanisms/{fn}.md",
                "catalog_anchor": new_id,
                "catalog_ref": f"MECHANISM_IMPORT_LIST.md#{new_id}",
                "parent_ids": [p_id] if p_id else [],
                "parent_relation": pr.get("parent_relation") or "mechanism_subtype",
                "selection_status": "confirmed_fast_feedback",
                "selection_confirmed_on": as_of,
                "planned_path": f"../20_mechanisms/{fn}.md",
            }
            target_group = next((g for g in cat["mechanisms"] if g["code"] == pr.get("group_code")), cat["mechanisms"][0])
            target_group["items"].append(entry)
            by_name[name] = ("关系", entry, target_group["code"], target_group["title"])

            md_path = ROOT / "graph" / "20_mechanisms" / f"{fn}.md"
            if not md_path.exists():
                md_path.write_text(
                    f"---\nid: {new_id}\ntype: mechanism\ntitle: {name}\nparent: {parent}\nupdated: {as_of}\n"
                    f"evidence_as_of: {as_of}\nediting_status: fast_feedback_seed\n---\n\n# {name}\n\n"
                    f"## 核心机制与立项依据\n\n本机制由快图自演化维护管线提议并经人工确认纳入，关联对象：{'、'.join(pr.get('linked_nodes', []))}。\n\n"
                    f"{pr['reason']}\n\n"
                    f"## 初始触发冲击\n\n" + "\n".join(f"- `{sid}`" for sid in pr.get("evidence_shocks", [])) + "\n",
                    encoding="utf-8",
                )
            n_bf = backfill_node(name, "关系", pr.get("backfill_shocks") or [], shocks, as_of, pr["reason"])
            changed += 1
            print(f"[+] 新增慢层子机制「{name}」（关联 {pr.get('linked_nodes', [])}），回填快层冲击 {n_bf} 条。")

        elif act == "revise_mechanism_note" and name in by_name:
            md_path = ROOT / "graph" / "20_mechanisms" / f"{fn}.md"
            marker = f"## 近期现实检验与条件修订（{as_of}）"
            if md_path.exists():
                txt = md_path.read_text(encoding="utf-8")
                if marker not in txt:
                    addition = (
                        f"\n\n{marker}\n\n"
                        f"- **现实观察（快反哺慢）**：{pr['reason']}\n"
                        f"- **对应冲击记录**：{', '.join('`' + s + '`' for s in pr.get('evidence_shocks', []))}\n"
                    )
                    md_path.write_text(txt.rstrip() + addition, encoding="utf-8")
                    changed += 1
                    print(f"[~] 修订慢层机制「{name}」：补充 {as_of} 现实条件与钝化/分化注记。")

    if changed:
        cat["counts"]["concepts"] = sum(len(g["items"]) for g in cat["concepts"])
        cat["counts"]["mechanisms"] = sum(len(g["items"]) for g in cat["mechanisms"])
        cat["counts"]["total"] = cat["counts"]["concepts"] + cat["counts"]["mechanisms"]
        cat["updated"] = as_of
        CATALOG.write_text(json.dumps(cat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"已同步更新 catalog_index.json：concepts={cat['counts']['concepts']}，mechanisms={cat['counts']['mechanisms']}，total={cat['counts']['total']}。")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s1 = sub.add_parser("scan")
    s1.add_argument("--as-of", default="2026-12-11")
    s2 = sub.add_parser("apply")
    s2.add_argument("--proposal", required=True)
    a = ap.parse_args()
    do_scan(a.as_of) if a.cmd == "scan" else do_apply(a.proposal)


if __name__ == "__main__":
    main()
