"""管线 B 提交工具：将 Hydrogen 深度研读产出的非日历预期、深度主线、慢层补丁与待审提案安全合入，并精确更新已读去重表。

多批安全保障（2026-12-13 升级）：
  1. extract_blocks 跨同名代码块累积合并，不再只保留最后一块；
  2. 同日分批提交时，PROPOSALS 与 SLOW_UPDATES 按 proposal_id / update_id 合并追加，绝不覆盖前批成果；
  3. CLAIMS 与 EXPECTATIONS 按 (id, as_of) 幂等更新，支持后续修订覆盖旧稿；
  4. seen_articles.json 仅标记 --batch-file（或 --article-ids）中本批实际读完的文章 ID，绝不误标同日未读批次。
"""
import argparse
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[3]
RECENT = ROOT / "graph" / "50_recent"
JOBS = ROOT / "workspaces" / "recent_expectations_20261202" / "jobs"


def safe_fname(name):
    return name.replace("/", "／").replace("\\", "／").strip()


def extract_blocks(md_path):
    txt = md_path.read_text(encoding="utf-8")
    out = {}
    for m in re.finditer(r"```jsonl:(\w+)\s*\n(.*?)```", txt, re.S):
        tag = m.group(1)
        rows = [json.loads(l) for l in m.group(2).splitlines() if l.strip().startswith("{")]
        out.setdefault(tag, []).extend(rows)
    return out


def upsert_jsonl(path, new_rows, key_fn, sort_fn):
    existing = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()] if path.exists() else []
    by_key = {key_fn(r): r for r in existing}
    added = updated = 0
    for r in new_rows:
        k = key_fn(r)
        if k in by_key:
            updated += 1
        else:
            added += 1
        by_key[k] = r
    merged = sorted(by_key.values(), key=sort_fn)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in merged) + ("\n" if merged else ""), encoding="utf-8")
    return added, updated


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", required=True, help="目标日期 YYYY-MM-DD")
    ap.add_argument("--input", default="", help="管线 B 输出 markdown 路径（默认 jobs/out/deep_read/<date>.md）")
    ap.add_argument("--batch-file", default="", help="本批实际精读的批次清单 JSON（如 jobs/deep_read/<date>/batches/batch_01.json）；仅标记其中文章为已读")
    ap.add_argument("--article-ids", default="", help="逗号分隔本批已读文章 ID（若未传 --batch-file）")
    ap.add_argument("--skip-cids", default="", help="逗号分隔需跳过的 claim_id")
    ap.add_argument("--mark-all-manifest", action="store_true", help="显式确认整日清单全部读完时，才将 manifest.json 全部文章标为已读")
    a = ap.parse_args()

    out_md = pathlib.Path(a.input) if a.input else (JOBS / "out" / "deep_read" / f"{a.date}.md")
    if not out_md.exists():
        raise SystemExit(f"找不到管线 B 输出：{out_md}")
    blocks = extract_blocks(out_md)
    skip_cids = {x.strip() for x in a.skip_cids.split(",") if x.strip()}

    # 1. 幂等合并 CLAIMS
    c_add = c_upd = c_skip = 0
    claims_by_node = {}
    for c in blocks.get("CLAIMS", []):
        cid, node = c.get("claim_id", ""), c.get("node", "")
        if not cid or not node:
            continue
        if cid in skip_cids:
            c_skip += 1
            continue
        claims_by_node.setdefault(node, []).append(c)
    for node, rows in claims_by_node.items():
        add, upd = upsert_jsonl(
            RECENT / "claims" / f"{safe_fname(node)}.jsonl",
            rows,
            key_fn=lambda r: (r.get("claim_id"), r.get("as_of")),
            sort_fn=lambda r: (r.get("as_of") or "", r.get("claim_id") or ""),
        )
        c_add += add
        c_upd += upd

    # 2. 幂等合并 EXPECTATIONS
    e_add = e_upd = 0
    exps_by_node = {}
    for ex in blocks.get("EXPECTATIONS", []):
        eid, node = ex.get("exp_id", ""), ex.get("node", "")
        if not eid or not node:
            continue
        exps_by_node.setdefault(node, []).append(ex)
    for node, rows in exps_by_node.items():
        add, upd = upsert_jsonl(
            RECENT / "expectations" / f"{safe_fname(node)}.jsonl",
            rows,
            key_fn=lambda r: (r.get("exp_id"), r.get("as_of")),
            sort_fn=lambda r: (r.get("as_of") or "", r.get("exp_id") or ""),
        )
        e_add += add
        e_upd += upd

    # 3. 合并追加同日 SLOW_UPDATES（按 update_id 去重，不覆盖同日前批）
    prop_dir = RECENT / "proposals"
    prop_dir.mkdir(parents=True, exist_ok=True)
    new_su = blocks.get("SLOW_UPDATES", [])
    su_json = prop_dir / f"{a.date}_slow_updates.json"
    su_map = {}
    if su_json.exists():
        for u in json.loads(su_json.read_text(encoding="utf-8")).get("updates") or []:
            su_map[u.get("update_id") or f"{u.get('target_node')}-{len(su_map)}"] = u
    for u in new_su:
        uid = u.get("update_id") or f"{a.date}-{u.get('target_node')}-{len(su_map)+1}"
        u["update_id"] = uid
        su_map[uid] = u
    if su_map:
        su_list = list(su_map.values())
        su_json.write_text(json.dumps({"as_of": a.date, "count": len(su_list), "updates": su_list}, ensure_ascii=False, indent=1), encoding="utf-8")

    # 4. 合并追加同日 PROPOSALS（按 proposal_id 去重，不覆盖同日前批，强制 human_approve）
    new_props = blocks.get("PROPOSALS", [])
    prop_json = prop_dir / f"{a.date}_deep_read.json"
    p_map = {}
    if prop_json.exists():
        for p in json.loads(prop_json.read_text(encoding="utf-8")).get("proposals") or []:
            p_map[p.get("proposal_id") or f"p-{len(p_map)}"] = p
    for p in new_props:
        p["gate"] = "human_approve"
        p["status"] = "pending_review"
        pid = p.get("proposal_id") or f"{a.date}-{p.get('target_name')}-{len(p_map)+1}"
        p["proposal_id"] = pid
        p_map[pid] = p
    if p_map:
        p_list = list(p_map.values())
        prop_json.write_text(json.dumps({"as_of": a.date, "source": "pipeline_b_deep_read", "proposals": p_list}, ensure_ascii=False, indent=1), encoding="utf-8")
        md_lines = [f"# 慢图自演化建议｜管线 B 深度研读（{a.date}）", "", "全部提案默认 **待人工拍板（pending_review）**，经确认后再合入慢层图谱。", ""]
        for i, p in enumerate(p_list, 1):
            md_lines.append(f"## {i}. [{p.get('importance','中')}] {p.get('action')}：`{p.get('target_name')}`")
            if p.get("parent_name"):
                md_lines.append(f"- 拟挂接父节点：`{p['parent_name']}`")
            md_lines.append(f"- 理由：{p.get('reason','')}")
            md_lines.append(f"- 依据文章：{'; '.join(p.get('source_articles') or [])}")
            md_lines.append("")
        (prop_dir / f"{a.date}_deep_read.md").write_text("\n".join(md_lines), encoding="utf-8")

    # 5. 精确标记本批已读文章 ID（防止误标同日未读批次）
    seen_p = JOBS / "wscn" / "seen_articles.json"
    seen_ids = set(json.loads(seen_p.read_text(encoding="utf-8"))) if seen_p.exists() else set()
    to_mark = set()
    if a.batch_file:
        bf = json.loads(pathlib.Path(a.batch_file).read_text(encoding="utf-8"))
        rows = bf if isinstance(bf, list) else (bf.get("articles") or bf.get("selected") or [])
        for r in rows:
            if isinstance(r, dict) and r.get("id"):
                to_mark.add(str(r["id"]))
            elif isinstance(r, (str, int)):
                to_mark.add(str(r))
    if a.article_ids:
        for x in a.article_ids.split(","):
            if x.strip():
                to_mark.add(x.strip())
    if a.mark_all_manifest:
        mp = JOBS / "deep_read" / a.date / "manifest.json"
        if mp.exists():
            for r in json.loads(mp.read_text(encoding="utf-8")).get("selected") or []:
                if r.get("id"):
                    to_mark.add(str(r["id"]))

    newly_marked = 0
    for aid in to_mark:
        if aid not in seen_ids:
            seen_ids.add(aid)
            newly_marked += 1
    if to_mark:
        seen_p.parent.mkdir(parents=True, exist_ok=True)
        seen_p.write_text(json.dumps(sorted(seen_ids), ensure_ascii=False, indent=1), encoding="utf-8")

    print(
        f"管线 B 安全提交完成（{a.date}）："
        f"expectations 新增 {e_add}/更新 {e_upd}；claims 新增 {c_add}/更新 {c_upd}/跳过 {c_skip}；"
        f"当日累计 slow_updates={len(su_map)}、proposals={len(p_map)}；"
        f"本批记入 seen_articles={newly_marked}（累计 {len(seen_ids)}）"
    )


if __name__ == "__main__":
    main()
