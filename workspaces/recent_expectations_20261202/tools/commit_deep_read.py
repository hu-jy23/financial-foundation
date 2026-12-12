"""管线 B 提交工具：将 Hydrogen 深度研读产出的非重复深度主线与待审慢图提案落盘，并更新已读文章去重表。

功能：
  1. 解析 jobs/out/deep_read/<date>.md 中的 jsonl:CLAIMS 与 jsonl:PROPOSALS；
  2. 跳过当日已由管线 A 写入的同 claim_id 主线（以及同节点同日语义重复主线可按 --skip-cids 显式排除），将新增深度主线追加到 graph/50_recent/claims/<节点>.jsonl；
  3. 将全部慢图演化提案以 pending_review（human_approve）落盘到 graph/50_recent/proposals/<date>_deep_read.json 与 .md（绝不未经人拍板修改慢层拓扑）；
  4. 将 manifest.json 中指定日期（默认 <= date 且已选中或当日）的文章 ID 记入 jobs/wscn/seen_articles.json，避免次日重复深读。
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
    for m in re.finditer(r"```jsonl:(\w+)\n(.*?)```", txt, re.S):
        out[m.group(1)] = [json.loads(l) for l in m.group(2).splitlines() if l.strip()]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", required=True, help="目标日期 YYYY-MM-DD")
    ap.add_argument("--skip-cids", default="", help="逗号分隔需跳过的 claim_id（如与管线 A 语义重复项）")
    ap.add_argument("--mark-seen-date-only", action="store_true", help="仅把当日发布的文章写入 seen_articles.json")
    a = ap.parse_args()

    out_md = JOBS / "out" / "deep_read" / f"{a.date}.md"
    if not out_md.exists():
        raise SystemExit(f"找不到管线 B 输出：{out_md}")
    blocks = extract_blocks(out_md)
    skip_cids = {x.strip() for x in a.skip_cids.split(",") if x.strip()}

    # 1. 追加非重复深度主线
    added_claims, skipped_claims = [], []
    claims_dir = RECENT / "claims"
    claims_dir.mkdir(parents=True, exist_ok=True)
    for c in blocks.get("CLAIMS", []):
        cid = c.get("claim_id", "")
        node = c.get("node", "")
        if not cid or not node:
            continue
        if cid in skip_cids:
            skipped_claims.append((cid, "显式跳过"))
            continue
        cp = claims_dir / f"{safe_fname(node)}.jsonl"
        existing = [json.loads(l) for l in cp.read_text(encoding="utf-8").splitlines() if l.strip()] if cp.exists() else []
        if any(e.get("claim_id") == cid and e.get("as_of") == c.get("as_of") for e in existing):
            skipped_claims.append((cid, "当日同 claim_id 已存在"))
            continue
        existing.append(c)
        cp.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in existing) + "\n", encoding="utf-8")
        added_claims.append(cid)

    # 2. 落盘待审慢图自演化提案（强制 gate=human_approve, status=pending_review）
    proposals = []
    for p in blocks.get("PROPOSALS", []):
        p["gate"] = "human_approve"
        p["status"] = "pending_review"
        proposals.append(p)

    prop_dir = RECENT / "proposals"
    prop_dir.mkdir(parents=True, exist_ok=True)
    prop_json = prop_dir / f"{a.date}_deep_read.json"
    prop_json.write_text(json.dumps({"as_of": a.date, "source": "pipeline_b_deep_read", "proposals": proposals}, ensure_ascii=False, indent=1), encoding="utf-8")

    md_lines = [f"# 慢图自演化建议｜管线 B 深度研读（{a.date}）", "", "全部提案默认 **待人工拍板（pending_review）**，经确认后再合入慢层图谱。", ""]
    for i, p in enumerate(proposals, 1):
        md_lines.append(f"## {i}. [{p.get('importance','中')}] {p.get('action')}：`{p.get('target_name')}`")
        if p.get("parent_name"):
            md_lines.append(f"- 拟挂接父节点：`{p['parent_name']}`")
        md_lines.append(f"- 理由：{p.get('reason','')}")
        md_lines.append(f"- 依据文章：{'; '.join(p.get('source_articles') or [])}")
        md_lines.append("")
    (prop_dir / f"{a.date}_deep_read.md").write_text("\n".join(md_lines), encoding="utf-8")

    # 3. 更新 seen_articles.json
    manifest_p = JOBS / "deep_read" / a.date / "manifest.json"
    seen_p = JOBS / "wscn" / "seen_articles.json"
    seen_ids = set(json.loads(seen_p.read_text(encoding="utf-8"))) if seen_p.exists() else set()
    newly_marked = 0
    if manifest_p.exists():
        m = json.loads(manifest_p.read_text(encoding="utf-8"))
        for art in m.get("selected", []):
            if a.mark_seen_date_only and not (art.get("time_bjt") or "").startswith(a.date):
                continue
            aid = str(art["id"])
            if aid not in seen_ids:
                seen_ids.add(aid)
                newly_marked += 1
        seen_p.write_text(json.dumps(sorted(seen_ids), ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"管线 B 提交完成（{a.date}）：新增深度主线 {len(added_claims)} 条（跳过重复 {len(skipped_claims)} 条），落盘待审慢图提案 {len(proposals)} 条 -> {prop_json}，已记入 seen_articles {newly_marked} 篇（累计 {len(seen_ids)} 篇）")


if __name__ == "__main__":
    main()
