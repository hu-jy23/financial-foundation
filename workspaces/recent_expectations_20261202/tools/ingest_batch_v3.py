"""将 Hydrogen / Codex 调研产出（含 jsonl:SHOCKS / jsonl:NODE_ENTRIES / jsonl:CLAIMS / jsonl:EXPECTATIONS 块）
按检索台账核验来源级别并去重合并进快图 v3（shocks.jsonl + nodes/*.jsonl + claims/*.jsonl + expectations/*.jsonl）。

用法（在 wt-recent 根目录）：
  python3 workspaces/recent_expectations_20261202/tools/ingest_batch_v3.py <codex输出.md> [--dry-run]
"""
import argparse
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_views as bv  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[3]
RECENT = ROOT / "graph" / "50_recent"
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


def opened_urls_from_events(md_path):
    ev_path = md_path.with_suffix(md_path.suffix + ".events.jsonl")
    urls = []
    if not ev_path.exists():
        return ""
    for line in ev_path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except Exception:
            continue
        it = ev.get("item") or {}
        if ev.get("type") != "item.completed":
            continue
        if it.get("type") == "web_search":
            act = it.get("action") or {}
            if act.get("type") == "open_page" and act.get("url"):
                urls.append(act["url"])
            for r in it.get("results") or []:
                if "view" in str(r.get("ref_id", "")) and r.get("url"):
                    urls.append(r["url"])
    return "\n".join(urls)


def parse_block(text, tag):
    pat = rf"```jsonl:{tag}\s*\n(.*?)```"
    rows = []
    for blk in re.findall(pat, text, re.S):
        for line in blk.splitlines():
            s = line.strip()
            if not s.startswith("{"):
                continue
            try:
                rows.append(json.loads(s))
            except Exception as exc:
                print(f"[WARN] 跳过无法解析的 {tag} 行: {exc} -> {s[:100]}", file=sys.stderr)
    return rows


def read_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + ("\n" if rows else ""), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("md_file", help="Codex 或 Hydrogen 输出的 markdown 文件路径")
    ap.add_argument("--dry-run", action="store_true", help="只解析与检查，不写入正式文件")
    ap.add_argument("--trust-opened", action="store_true", help="信任 Hydrogen subagent 标注的 opened=true（无 Codex events.jsonl 时）")
    a = ap.parse_args()

    md_path = pathlib.Path(a.md_file)
    text = md_path.read_text(encoding="utf-8")
    acts = opened_urls_from_events(md_path)
    cat_types = load_catalog_types()

    new_shocks = parse_block(text, "SHOCKS")
    new_entries = parse_block(text, "NODE_ENTRIES")
    new_claims = parse_block(text, "CLAIMS")
    new_exps = parse_block(text, "EXPECTATIONS")

    print(f"解析完成：SHOCKS={len(new_shocks)}，NODE_ENTRIES={len(new_entries)}，CLAIMS={len(new_claims)}，EXPECTATIONS={len(new_exps)}")

    # 1. 合并 shocks.jsonl（按 shock_id 去重，更新或新增）
    shock_path = RECENT / "shocks.jsonl"
    shocks_map = {s["shock_id"]: s for s in read_jsonl(shock_path)}
    added_s = updated_s = 0
    for s in new_shocks:
        sid = s.get("shock_id")
        if not sid:
            continue
        src = ((s.get("baseline") or {}).get("source") or {})
        backed = bool(src.get("opened")) and bool(src.get("url")) and (a.trust_opened or src["url"] in acts)
        s["source_backed"] = backed
        s["source_level"] = bv.level_of(src.get("url"), backed)
        if s.get("time_bjt") and "BJT" not in str(s["time_bjt"]):
            s["time_bjt"] = str(s["time_bjt"]).strip() + " BJT"
        s.setdefault("alt_baselines", [])
        if sid in shocks_map:
            updated_s += 1
        else:
            added_s += 1
        shocks_map[sid] = s

    # 2. 合并 nodes/<节点>.jsonl（校验节点名在慢层，按 (node, shock_id) 去重）
    by_node = {}
    skipped_nodes = []
    for e in new_entries:
        node = e.get("node")
        if node not in cat_types:
            skipped_nodes.append(node)
            continue
        e["node_type"] = cat_types[node]
        af = dict(e.get("after") or {})
        asrc = af.get("source") or {}
        abacked = bool(asrc.get("opened")) and bool(asrc.get("url")) and (a.trust_opened or asrc["url"] in acts)
        af["backed"] = abacked
        af["level"] = bv.level_of(asrc.get("url"), abacked)
        e["after"] = af
        by_node.setdefault(node, []).append(e)

    # 3. 合并 claims/<节点>.jsonl（按 (claim_id, as_of) 去重）
    claims_by_node = {}
    for c in new_claims:
        node = c.get("node")
        if node not in cat_types:
            skipped_nodes.append(node)
            continue
        c["node_type"] = cat_types[node]
        claims_by_node.setdefault(node, []).append(c)

    # 4. 合并 expectations/<节点>.jsonl（按 (exp_id, as_of) 去重）
    exps_by_node = {}
    for ex in new_exps:
        node = ex.get("node")
        if node not in cat_types:
            skipped_nodes.append(node)
            continue
        ex["node_type"] = cat_types[node]
        exps_by_node.setdefault(node, []).append(ex)

    if skipped_nodes:
        print(f"[WARN] 以下节点名不在慢层 catalog_index.json 中，已跳过: {sorted(set(skipped_nodes))}", file=sys.stderr)

    print(f"计划写入：shocks 新增 {added_s} / 覆盖 {updated_s}；涉及节点 {len(by_node)} 个；claims 涉及节点 {len(claims_by_node)} 个；expectations 涉及节点 {len(exps_by_node)} 个")
    if a.dry_run:
        return

    shocks_sorted = sorted(shocks_map.values(), key=lambda x: (x.get("date") or "", x["shock_id"]))
    write_jsonl(shock_path, shocks_sorted)

    for node, items in sorted(by_node.items()):
        safe = node.replace("/", "／")
        p = RECENT / "nodes" / f"{safe}.jsonl"
        existing = read_jsonl(p)
        by_sid = {r.get("shock_id"): r for r in existing}
        for it in items:
            by_sid[it["shock_id"]] = it
        merged = sorted(by_sid.values(), key=lambda x: (x.get("date") or "", x.get("shock_id") or ""))
        write_jsonl(p, merged)

    for node, items in sorted(claims_by_node.items()):
        safe = node.replace("/", "／")
        p = RECENT / "claims" / f"{safe}.jsonl"
        existing = read_jsonl(p)
        cmap = {(r.get("claim_id"), r.get("as_of")): r for r in existing}
        for it in items:
            cmap[(it.get("claim_id"), it.get("as_of"))] = it
        merged = sorted(cmap.values(), key=lambda x: (x.get("as_of") or "", x.get("claim_id") or ""))
        write_jsonl(p, merged)

    for node, items in sorted(exps_by_node.items()):
        safe = node.replace("/", "／")
        p = RECENT / "expectations" / f"{safe}.jsonl"
        existing = read_jsonl(p)
        emap = {(r.get("exp_id"), r.get("as_of")): r for r in existing}
        for it in items:
            emap[(it.get("exp_id"), it.get("as_of"))] = it
        merged = sorted(emap.values(), key=lambda x: (x.get("as_of") or "", x.get("exp_id") or ""))
        write_jsonl(p, merged)

    print("合并写入完成。")


if __name__ == "__main__":
    main()
