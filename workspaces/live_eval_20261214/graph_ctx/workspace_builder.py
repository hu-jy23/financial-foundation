"""G3 双层状态化金融图谱只读无泄漏沙盒构建器（Part 2C · Hydrogen-C）。

供 Hydrogen (`agy -p`) 与 Codex (`codex exec`) 在路线 2（Agent 自主翻冻结图谱）中作为
严格冻结、零未来泄漏的只读工作目录使用：
- 00_start/catalog_index.json   按 cutoff_date 过滤后的慢层总目录（截点后新建节点不出现）
- 10_concepts/*.md              按 cutoff_date 脱敏后的慢层概念（剥离截点后范式修订段落）
- 20_mechanisms/*.md            按 cutoff_date 脱敏后的慢层机制（剥离截点后范式修订段落）
- 50_recent/views/*.md          严格 < cutoff_ts 的快层节点状态卡（优先复用安全冻结快照 + 实时过滤兜底）
- 50_recent/views/INDEX.md      快层活跃节点速查索引
- 50_recent/{expectations,claims,nodes}/*.jsonl & shocks.jsonl  严格 < cutoff_ts 过滤后的结构化快层切片
- README_AGENT.md               面向 Agent 的极简 20 行图谱游走指南

绝对不包含：materials/ 原文、store/ 实时流与评测数据、30_events/、40_sources/、snapshots/ 等。
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import pathlib
import re
import shutil
import stat
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple, Union

from .compiler import (
    BJT,
    DEFAULT_GRAPH_ROOT,
    FastLayerStore,
    GraphContextCompiler,
    SlowNode,
    _normalize_date_str,
    _parse_record_event_dt,
    _parse_time_str,
    get_default_compiler,
    parse_cutoff_ts,
)

_MANAGED_ENTRIES = (
    "00_start",
    "10_concepts",
    "20_mechanisms",
    "50_recent",
    "README_AGENT.md",
)

_SNAP_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")


def _chmod_tree_writable(root: Path) -> None:
    """递归恢复目录与文件写权限，便于重建或清理只读沙盒。"""
    if not root.exists():
        return
    try:
        os.chmod(root, 0o755)
    except OSError:
        pass
    for dirpath, dirnames, filenames in os.walk(root):
        dp = Path(dirpath)
        try:
            os.chmod(dp, 0o755)
        except OSError:
            pass
        for dn in dirnames:
            try:
                os.chmod(dp / dn, 0o755)
            except OSError:
                pass
        for fn in filenames:
            fp = dp / fn
            if not fp.is_symlink():
                try:
                    os.chmod(fp, 0o644)
                except OSError:
                    pass


def _chmod_tree_readonly(root: Path) -> None:
    """自底向上为沙盒内全部文件设 0o444、目录设 0o555（在不支持 POSIX 权限的文件系统上安全降级）。"""
    for dirpath, _, filenames in os.walk(root, topdown=False):
        dp = Path(dirpath)
        for fn in filenames:
            fp = dp / fn
            if not fp.is_symlink():
                try:
                    os.chmod(fp, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)  # 0o444
                except OSError:
                    pass
        try:
            os.chmod(
                dp,
                stat.S_IRUSR | stat.S_IXUSR | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH,
            )  # 0o555
        except OSError:
            pass


def cleanup_graph_workspace(workspace_path: Union[Path, str]) -> None:
    """安全删除由 build_readonly_graph_workspace 创建的只读沙盒目录。"""
    p = Path(workspace_path)
    if not p.exists():
        return
    _chmod_tree_writable(p)
    shutil.rmtree(p, ignore_errors=False)


def _extract_snapshot_date(snap_path: Path) -> str:
    """从快照目录名（如 2026-12-12_v2337）或内部视图 frontmatter 提取截点日期 YYYY-MM-DD。"""
    m = _SNAP_DATE_RE.match(snap_path.name)
    if m:
        return m.group(1)
    # 兜底：抽查首个 .md 文件的 frontmatter `as_of:`
    for md in sorted(snap_path.glob("*.md")):
        if md.name.endswith(".full.md"):
            continue
        try:
            head = md.read_text(encoding="utf-8", errors="ignore")[:512]
        except OSError:
            continue
        ma = re.search(r"^as_of:\s*['\"]?(\d{4}-\d{2}-\d{2})['\"]?", head, re.M)
        if ma:
            return ma.group(1)
    return ""


def _snapshot_is_safe_for_cutoff(
    snap_date: str,
    cutoff_dt: datetime.datetime,
    cutoff_date: str,
    fast_store: FastLayerStore,
) -> bool:
    """严格判定某个日期快照是否可无泄漏地用于 cutoff_ts。

    规则：
    - 若 snap_date < cutoff_date：快照冻结于更早自然日，天然安全；
    - 若 snap_date == cutoff_date：仅当截点已达该日收盘/日终（cutoff_dt > snap_date 23:59:58）
      且 shocks.jsonl 中不存在当日 >= cutoff_dt 的后续冲击时才允许直接复用；
      任何盘中截点（如 2026-12-12T06:00:00）一律不复用当日日终快照，强制实时逐条过滤！
    - 若 snap_date > cutoff_date 或无法识别日期：严格拒绝。
    """
    if not snap_date or snap_date > cutoff_date:
        return False
    if snap_date < cutoff_date:
        return True
    # snap_date == cutoff_date：必须晚于当日 EOD 保守界 23:59:58 且无当日 >= cutoff_dt 冲击
    eod_boundary = datetime.datetime.fromisoformat(f"{snap_date}T23:59:58+08:00")
    if not (cutoff_dt > eod_boundary):
        return False
    for shock in fast_store.get_shocks_map().values():
        if _normalize_date_str(shock.get("date")) == snap_date:
            sh_dt = _parse_record_event_dt(shock)
            if sh_dt is not None and not (sh_dt < cutoff_dt):
                return False
    return True


def select_frozen_snapshot(
    cutoff_ts: str,
    snapshot_dir: Optional[str] = None,
    recent_root: Optional[Path] = None,
    fast_store: Optional[FastLayerStore] = None,
) -> Tuple[Optional[Path], str]:
    """选择严格早于/安全匹配 cutoff_ts 的最佳冻结快照目录，返回 (path_or_None, snap_date)。"""
    cutoff_dt, cutoff_date = parse_cutoff_ts(cutoff_ts)
    rr = Path(recent_root).resolve() if recent_root is not None else (DEFAULT_GRAPH_ROOT / "50_recent")
    fstore = fast_store or FastLayerStore(rr)

    # 1) 若调用方显式指定 snapshot_dir，先做严格零泄漏校验
    if snapshot_dir:
        cand = Path(snapshot_dir).resolve()
        if cand.is_dir():
            sdate = _extract_snapshot_date(cand)
            has_views = any(
                p.name.endswith(".md") and not p.name.endswith(".full.md")
                for p in cand.iterdir()
                if p.is_file()
            )
            if has_views and _snapshot_is_safe_for_cutoff(sdate, cutoff_dt, cutoff_date, fstore):
                return cand, sdate

    # 2) 自动扫描 graph/50_recent/snapshots/，挑选 <= cutoff_date 且安全的最新快照（如 2026-12-12_v2337）
    snaps_root = rr / "snapshots"
    if not snaps_root.is_dir():
        return None, ""

    candidates: List[Tuple[str, str, Path]] = []
    for entry in snaps_root.iterdir():
        if not entry.is_dir():
            continue
        sdate = _extract_snapshot_date(entry)
        if not _snapshot_is_safe_for_cutoff(sdate, cutoff_dt, cutoff_date, fstore):
            continue
        has_views = any(
            p.name.endswith(".md") and not p.name.endswith(".full.md")
            for p in entry.iterdir()
            if p.is_file()
        )
        if has_views:
            candidates.append((sdate, entry.name, entry))

    if not candidates:
        return None, ""
    candidates.sort(key=lambda x: (x[0], x[1]))
    best_date, _, best_path = candidates[-1]
    return best_path, best_date


def _format_slow_links_footer(
    compiler: GraphContextCompiler,
    node: Optional[SlowNode],
    cutoff_date: str,
) -> str:
    """为快层视图底部生成指向慢层概念/机制的相对链接导航，方便 Agent 顺图 1–2 跳游走。"""
    if node is None:
        return ""
    self_dir = "10_concepts" if node.kind == "concept" else "20_mechanisms"
    lines: List[str] = [
        "\n## 慢层图谱直连入口（1跳结构锚与机制）",
        f"- 本节点慢层页：[{node.name}](../../{self_dir}/{node.file_stem}.md)（`{node.id}`）",
    ]

    def _collect_targets(edges: List[Tuple[str, str, str]], limit: int = 8) -> List[SlowNode]:
        seen: Set[str] = set()
        out: List[SlowNode] = []
        # 优先 explicit_node / parent / child / related_mech，再 body_link
        prio = {"explicit_node": 0, "parent": 1, "child": 1, "parent_mech": 1, "related_mech": 1, "child_mech": 2, "body_link": 3}
        ordered = sorted(edges, key=lambda e: (prio.get(e[1], 9), e[0]))
        for tid, _, sdate in ordered:
            if tid in seen or tid == node.id:
                continue
            if sdate and cutoff_date and sdate > cutoff_date:
                continue
            tnode = compiler.nodes.get(tid)
            if tnode is None or not tnode.is_available_at(cutoff_date):
                continue
            seen.add(tid)
            out.append(tnode)
            if len(out) >= limit:
                break
        return out

    if node.kind == "concept":
        mechs = _collect_targets(compiler.concept_to_mechs.get(node.id, []), limit=8)
        concepts = _collect_targets(compiler.concept_to_concepts.get(node.id, []), limit=8)
    else:
        mechs = _collect_targets(compiler.mech_to_mechs.get(node.id, []), limit=8)
        concepts = _collect_targets(compiler.mech_to_concepts.get(node.id, []), limit=10)

    if mechs:
        m_links = "、".join(f"[{m.name}](../../20_mechanisms/{m.file_stem}.md)" for m in mechs)
        lines.append(f"- 直连慢层机制：{m_links}")
    if concepts:
        c_links = "、".join(f"[{c.name}](../../10_concepts/{c.file_stem}.md)" for c in concepts)
        lines.append(f"- 直连慢层概念：{c_links}")

    return "\n".join(lines) + "\n"


def _sanitize_snapshot_view_md(
    raw_md: str,
    compiler: GraphContextCompiler,
    node: Optional[SlowNode],
    cutoff_date: str,
) -> str:
    """清理快照视图中不存在于沙盒的 .svg / .full.md 链接，并补齐慢层直连入口。"""
    # 移除指向 .svg 和 .full.md 的断链（沙盒不复制 .svg 与 .full.md 冗余文件）
    cleaned = re.sub(r"(?m)^曲线：\[[^\]]+\]\([^)]+\.svg\)\s*\n?", "", raw_md)
    cleaned = re.sub(r"；详情见\s*\[[^\]]+\]\([^)]+\.full\.md\)", "", cleaned)
    cleaned = re.sub(r"\[([^\]]+\.full\.md)\]\([^)]+\.full\.md\)", r"\1", cleaned)
    if "## 慢层图谱直连入口" not in cleaned and node is not None:
        cleaned = cleaned.rstrip() + "\n" + _format_slow_links_footer(compiler, node, cutoff_date)
    return cleaned


def _render_dynamic_fast_view(
    compiler: GraphContextCompiler,
    file_stem: str,
    node: Optional[SlowNode],
    cutoff_ts: str,
    cutoff_dt: datetime.datetime,
    cutoff_date: str,
    fast_store: FastLayerStore,
) -> Optional[Tuple[str, int, int, int]]:
    """基于严格 `< cutoff_ts` 过滤后的 FastLayerStore 动态渲染单节点快层状态卡。

    返回 `(markdown_text, active_exp_count, claim_count, event_count)`；若全空则返回 None。
    """
    active_exps, expired_exps = fast_store.get_expectations(file_stem, cutoff_date, cutoff_dt=cutoff_dt)
    claims = fast_store.get_claims(file_stem, cutoff_dt, cutoff_date)
    events = fast_store.get_node_events(file_stem, cutoff_dt, cutoff_date)

    if not active_exps and not expired_exps and not claims and not events:
        return None

    display_name = node.name if node is not None else file_stem
    node_type_cn = ("关系" if node.kind == "mechanism" else "对象") if node is not None else "对象"

    lines: List[str] = [
        "---",
        f"id: RXV-{file_stem}",
        "type: recent_expectations_view",
        f"node: {display_name}",
        f"node_type: {node_type_cn}",
        f"as_of: {cutoff_date}",
        f"cutoff_ts: '{cutoff_ts}'",
        "generated: true",
        "strict_zero_leak: true",
        "---",
        "",
        f"# {display_name}（{node_type_cn}节点）：近期预期（截点 {cutoff_ts}）",
        "",
        f"严格防泄漏冻结视图：仅保留早于 `{cutoff_ts}` 的预期、主线与冲击事件。",
        "",
    ]

    # 1) 活跃非日历预期
    lines.append(f"## 市场共识与情景锚（非日历预期，活跃 {len(active_exps)} 条）")
    lines.append("")
    if active_exps:
        for exp in active_exps:
            lines.append(compiler._format_expectation_line(exp, compact=False))
    else:
        lines.append("（截至截点暂无活跃非日历预期条目）")
    if expired_exps:
        lines.append("")
        lines.append("### 已失效/已替代旧预期警示（严禁作为当前预期引用）")
        for exp in expired_exps:
            lines.append(compiler._format_expired_expectation_line(exp))
    lines.append("")

    # 2) 当前活跃叙事主线
    lines.append(f"## 当前活跃预期主线（共 {len(claims)} 条）")
    lines.append("")
    if claims:
        for cl in claims:
            st = cl.get("status") or ""
            cid = cl.get("claim_id") or ""
            as_of = _normalize_date_str(cl.get("as_of"))
            thesis = (cl.get("thesis") or "").strip()
            anchor = (cl.get("key_anchor") or "").strip()
            falsifier = (cl.get("falsifier") or "").strip()
            ws = cl.get("watch_signals")
            lines.append(f"- **[{st}] {cid}**（截至 {as_of}）：{thesis}")
            sub: List[str] = []
            if anchor:
                sub.append(f"当前锚：{anchor}")
            if falsifier:
                sub.append(f"反证：{falsifier}")
            if sub:
                lines.append(f"  - {'｜'.join(sub)}")
            if ws:
                ws_str = "；".join(ws) if isinstance(ws, list) else str(ws)
                lines.append(f"  - 观测哨兵：{ws_str}")
    else:
        lines.append("（截至截点暂无活跃叙事主线）")
    lines.append("")

    # 3) 预期变化时间线
    lines.append(f"## 预期变化与保持时间线（严格早于截点，最新在前，共 {len(events)} 条）")
    lines.append("")
    if events:
        for ev_dt, rec, shock in events[:12]:
            lines.append(compiler._format_node_event_line(ev_dt, rec, shock, cutoff_date))
    else:
        lines.append("（截至截点暂无冲击记录）")

    # 4) 慢层图谱直连入口
    if node is not None:
        lines.append(_format_slow_links_footer(compiler, node, cutoff_date).rstrip())

    return "\n".join(lines).rstrip() + "\n", len(active_exps), len(claims), len(events)


def _node_has_updates_after_date(
    fast_store: FastLayerStore,
    file_stem: str,
    after_date: str,
    cutoff_dt: datetime.datetime,
    cutoff_date: str,
) -> bool:
    """检查某节点在 (after_date, cutoff_ts) 区间内是否有更新的合法快层记录（用于增量覆盖旧快照）。"""
    for _, rec, _ in fast_store.get_node_events(file_stem, cutoff_dt, cutoff_date):
        d = _normalize_date_str(rec.get("date"))
        if d and d > after_date:
            return True
    for cl in fast_store.get_claims(file_stem, cutoff_dt, cutoff_date):
        d = _normalize_date_str(cl.get("as_of"))
        if d and d > after_date:
            return True
    act_e, exp_e = fast_store.get_expectations(file_stem, cutoff_date, cutoff_dt=cutoff_dt)
    for exp in act_e + exp_e:
        d = _normalize_date_str(exp.get("as_of"))
        sd = _normalize_date_str(exp.get("source_date"))
        if (d and d > after_date) or (sd and sd > after_date):
            return True
    return False


def _build_readme_agent(
    cutoff_ts: str,
    concept_count: int,
    mech_count: int,
    view_count: int,
    snapshot_label: str,
) -> str:
    """生成给 Agent 阅读的极简 20 行图谱导航说明。"""
    return (
        f"# 冻结双层金融图谱只读工作区（截点：{cutoff_ts}）\n"
        "\n"
        f"- 慢层规模：{concept_count} 概念（`10_concepts/`）+ {mech_count} 机制（`20_mechanisms/`）；快层状态卡：{view_count} 个（`50_recent/views/`，源：`{snapshot_label}`）。\n"
        "- 本目录全部数据均严格冻结于截点之前且只读，严禁越界访问目录外文件或猜想截点后的行情与新闻。\n"
        "\n"
        "## 目录结构\n"
        "1. `00_start/node_directory.md` 与 `00_start/catalog_index.json`：全量慢层节点目录（前者为按板块分组的中文速查清单，后者含完整元数据）。\n"
        "2. `00_start/README.md`、`50_recent/README.md`、`50_recent/SCHEMA.md`：双层图谱设计说明与快层字段/修订规则。\n"
        "3. `50_recent/views/INDEX.md` 与 `50_recent/views/<节点>.md`：各节点截点前最新活跃预期、活跃主线（含反证与观测哨兵）及近期预期变化时间线。\n"
        "4. `50_recent/{expectations,claims,nodes}/` 与 `shocks.jsonl`：同口径严格截断的结构化快层明细。\n"
        "5. `10_concepts/<概念>.md` 与 `20_mechanisms/<机制>.md`：慢层结构定义、因果传导链、生效边界及 Markdown 相对链接。\n"
        "\n"
        "## 研究纪律\n"
        "- 仅以本工作区内证据与事件原文为依据，明确标注所引用的事前预期基准及日期。\n"
        "- 严格区分最新有效预期与已失效/已上修旧值；信息不足时直接标明，禁止编造。\n"
    )


def build_readonly_graph_workspace(
    cutoff_ts: str,
    base_dir: Optional[Union[Path, str]] = None,
    snapshot_dir: Optional[str] = None,
    *,
    graph_root: Path = DEFAULT_GRAPH_ROOT,
) -> Path:
    """在临时目录或指定目录构建严格只读、零未来泄漏的冻结双层图谱沙盒。

    参数：
    - cutoff_ts: ISO-8601 BJT 截点时间戳（如 "2026-12-12T23:59:59+08:00" 或 "2026-12-06T23:59:59+08:00"）。
    - base_dir: 可选目标目录；为 None 时自动在系统临时目录创建隔离目录。
    - snapshot_dir: 可选冻结快照目录路径；仅在通过严格截点无泄漏校验后才会优先复用。

    返回：
    - 构建完成的只读沙盒根目录 Path。
    """
    cutoff_dt, cutoff_date = parse_cutoff_ts(cutoff_ts)
    gr = Path(graph_root).resolve()
    compiler = get_default_compiler(graph_root=gr)
    fast_store = compiler._get_fast_store(snapshot_dir or "")
    fast_store.maybe_refresh()

    # 1) 准备干净的沙盒根目录
    if base_dir is None:
        ws = Path(tempfile.mkdtemp(prefix=f"graph_sandbox_{cutoff_date}_")).resolve()
    else:
        ws = Path(base_dir).resolve()
        if ws.exists():
            _chmod_tree_writable(ws)
            for name in _MANAGED_ENTRIES:
                target = ws / name
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                elif target.exists() or target.is_symlink():
                    target.unlink()
        else:
            ws.mkdir(parents=True, exist_ok=True)

    dir_start = ws / "00_start"
    dir_concepts = ws / "10_concepts"
    dir_mechs = ws / "20_mechanisms"
    dir_recent = ws / "50_recent"
    dir_views = dir_recent / "views"
    dir_exps = dir_recent / "expectations"
    dir_claims = dir_recent / "claims"
    dir_nodes = dir_recent / "nodes"

    for d in (dir_start, dir_concepts, dir_mechs, dir_recent, dir_views, dir_exps, dir_claims, dir_nodes):
        d.mkdir(parents=True, exist_ok=True)

    # 2) 构建严格按 cutoff_date 过滤的 00_start/catalog_index.json
    avail_ids: Set[str] = {
        nid for nid, node in compiler.nodes.items() if node.is_available_at(cutoff_date)
    }
    raw_catalog = json.loads((gr / "00_start" / "catalog_index.json").read_text(encoding="utf-8"))
    filtered_catalog: Dict[str, Any] = {
        "frozen_cutoff_ts": cutoff_ts,
        "frozen_cutoff_date": cutoff_date,
        "counts": dict(raw_catalog.get("counts", {})),
        "concepts": [],
        "mechanisms": [],
    }
    kept_concepts = 0
    kept_mechs = 0
    for grp_key in ("concepts", "mechanisms"):
        out_groups = []
        for grp in raw_catalog.get(grp_key, []):
            kept_items = [it for it in grp.get("items", []) if it.get("id") in avail_ids]
            if not kept_items:
                continue
            new_grp = dict(grp)
            new_grp["items"] = kept_items
            out_groups.append(new_grp)
            if grp_key == "concepts":
                kept_concepts += len(kept_items)
            else:
                kept_mechs += len(kept_items)
        filtered_catalog[grp_key] = out_groups
    filtered_catalog["counts"]["concepts"] = kept_concepts
    filtered_catalog["counts"]["mechanisms"] = kept_mechs
    filtered_catalog["counts"]["total"] = kept_concepts + kept_mechs
    (dir_start / "catalog_index.json").write_text(
        json.dumps(filtered_catalog, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    # 写入现成设计文档与精简板块节点目录（只读副本，便于 Agent 随时回查）
    from .expert_primer import build_compact_node_directory

    for rel in ("00_start/README.md", "50_recent/README.md", "50_recent/SCHEMA.md"):
        src_doc = gr / rel
        if src_doc.is_file():
            dst_doc = ws / rel
            dst_doc.parent.mkdir(parents=True, exist_ok=True)
            dst_doc.write_text(src_doc.read_text(encoding="utf-8"), encoding="utf-8")
    compact_dir_text = build_compact_node_directory(cutoff_date=cutoff_date, graph_root=gr)
    if compact_dir_text:
        (dir_start / "node_directory.md").write_text(compact_dir_text + "\n", encoding="utf-8")

    # 3) 并发写入经截点脱敏的 10_concepts/ 与 20_mechanisms/ 独立副本（不指向沙盒外软链）
    avail_nodes = [compiler.nodes[nid] for nid in avail_ids]

    def _write_slow_node(node: SlowNode) -> None:
        dst_dir = dir_concepts if node.kind == "concept" else dir_mechs
        dst_path = dst_dir / f"{node.file_stem}.md"
        sanitized_text, _ = node.render_sanitized_markdown(cutoff_date)
        if sanitized_text:
            dst_path.write_text(sanitized_text, encoding="utf-8")

    with ThreadPoolExecutor(max_workers=16) as ex:
        list(ex.map(_write_slow_node, avail_nodes))

    # 4) 严格 < cutoff_ts 导出 50_recent/{shocks.jsonl, expectations/, claims/, nodes/}
    shocks_before = fast_store.get_shocks_before(cutoff_dt)
    with (dir_recent / "shocks.jsonl").open("w", encoding="utf-8") as f:
        for rec in shocks_before:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    all_fast_stems = fast_store.iter_stems_with_fast_data()
    # 仅保留在截点日期已存在（或非慢层新建未来节点）的 file_stem
    allowed_fast_stems: Set[str] = set()
    for stem in all_fast_stems:
        nid = compiler.stem_to_id.get(stem) or compiler.name_to_id.get(stem)
        if nid is not None and nid not in avail_ids:
            continue
        allowed_fast_stems.add(stem)

    view_index_rows: Dict[str, Tuple[str, str, int, int, int]] = {}  # stem -> (name, kind_cn, exp_n, claim_n, ev_n)

    for stem in sorted(allowed_fast_stems):
        raw_exps = fast_store.get_filtered_raw_expectations(stem, cutoff_date, cutoff_dt=cutoff_dt)
        if raw_exps:
            with (dir_exps / f"{stem}.jsonl").open("w", encoding="utf-8") as f:
                for rec in raw_exps:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")

        raw_claims = fast_store.get_filtered_raw_claims(stem, cutoff_dt, cutoff_date)
        if raw_claims:
            with (dir_claims / f"{stem}.jsonl").open("w", encoding="utf-8") as f:
                for rec in raw_claims:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")

        raw_nodes = fast_store.get_filtered_raw_node_events(stem, cutoff_dt, cutoff_date)
        if raw_nodes:
            with (dir_nodes / f"{stem}.jsonl").open("w", encoding="utf-8") as f:
                for rec in raw_nodes:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    # 5) 填充 50_recent/views/（优先复用安全冻结快照 + 对截点间增量或无安全快照时实时渲染）
    snap_path, snap_date = select_frozen_snapshot(
        cutoff_ts=cutoff_ts,
        snapshot_dir=snapshot_dir,
        recent_root=gr / "50_recent",
        fast_store=fast_store,
    )
    snapshot_label = f"snapshot:{snap_path.name}" if snap_path is not None else "dynamic_strict_filter"
    rendered_stems: Set[str] = set()

    if snap_path is not None:
        # 仅复制截点内有效节点的 <stem>.md（排除 .full.md / .svg / .html），并发读取降低 WSL/NTFS IO 延迟
        snap_jobs: List[Tuple[Path, str, Optional[SlowNode]]] = []
        for md_file in sorted(snap_path.glob("*.md")):
            if md_file.name.endswith(".full.md"):
                continue
            stem = md_file.stem
            nid = compiler.stem_to_id.get(stem) or compiler.name_to_id.get(stem)
            if nid is not None and nid not in avail_ids:
                continue
            node = compiler.nodes.get(nid) if nid else None
            # 若截点晚于快照日期且该节点在 (snap_date, cutoff_ts) 有合法新增记录，改用实时渲染覆盖
            if cutoff_date > snap_date and _node_has_updates_after_date(
                fast_store, stem, snap_date, cutoff_dt, cutoff_date
            ):
                continue
            snap_jobs.append((md_file, stem, node))

        def _copy_snap_view(job: Tuple[Path, str, Optional[SlowNode]]) -> Tuple[str, Optional[SlowNode]]:
            md_file, stem, node = job
            raw_md = md_file.read_text(encoding="utf-8", errors="ignore")
            sanitized = _sanitize_snapshot_view_md(raw_md, compiler, node, cutoff_date)
            (dir_views / f"{stem}.md").write_text(sanitized, encoding="utf-8")
            return stem, node

        if snap_jobs:
            with ThreadPoolExecutor(max_workers=16) as ex:
                copied_list = list(ex.map(_copy_snap_view, snap_jobs))
            for stem, node in copied_list:
                rendered_stems.add(stem)
                act_e, _ = fast_store.get_expectations(stem, cutoff_date, cutoff_dt=cutoff_dt)
                claims = fast_store.get_claims(stem, cutoff_dt, cutoff_date)
                events = fast_store.get_node_events(stem, cutoff_dt, cutoff_date)
                dname = node.name if node else stem
                k_cn = ("机制" if node.kind == "mechanism" else "概念") if node else "节点"
                view_index_rows[stem] = (dname, k_cn, len(act_e), len(claims), len(events))

    # 对未由安全快照覆盖的全部截点内活跃节点动态渲染 <stem>.md
    for stem in sorted(allowed_fast_stems - rendered_stems):
        nid = compiler.stem_to_id.get(stem) or compiler.name_to_id.get(stem)
        node = compiler.nodes.get(nid) if nid else None
        rendered = _render_dynamic_fast_view(
            compiler=compiler,
            file_stem=stem,
            node=node,
            cutoff_ts=cutoff_ts,
            cutoff_dt=cutoff_dt,
            cutoff_date=cutoff_date,
            fast_store=fast_store,
        )
        if rendered is None:
            continue
        md_text, exp_n, claim_n, ev_n = rendered
        (dir_views / f"{stem}.md").write_text(md_text, encoding="utf-8")
        dname = node.name if node else stem
        k_cn = ("机制" if node.kind == "mechanism" else "概念") if node else "节点"
        view_index_rows[stem] = (dname, k_cn, exp_n, claim_n, ev_n)

    # 写入 50_recent/views/INDEX.md 便于 Agent 一眼定位快层活跃预期节点
    index_lines = [
        f"# 快层活跃节点索引（截点：{cutoff_ts}）",
        "",
        f"共 {len(view_index_rows)} 个节点含截点前快层状态卡（按活跃预期数与主线数降序排列）：",
        "",
        "| 节点 | 类型 | 活跃预期 | 活跃主线 | 近期冲击 | 状态卡 |",
        "|---|---|---:|---:|---:|---|",
    ]
    sorted_idx = sorted(
        view_index_rows.items(),
        key=lambda kv: (-kv[1][2], -kv[1][3], -kv[1][4], kv[1][0]),
    )
    for stem, (dname, k_cn, exp_n, claim_n, ev_n) in sorted_idx:
        index_lines.append(
            f"| {dname} | {k_cn} | {exp_n} | {claim_n} | {ev_n} | [{stem}.md]({stem}.md) |"
        )
    (dir_views / "INDEX.md").write_text("\n".join(index_lines) + "\n", encoding="utf-8")

    # 6) 写入极简 20 行 README_AGENT.md
    readme = _build_readme_agent(
        cutoff_ts=cutoff_ts,
        concept_count=kept_concepts,
        mech_count=kept_mechs,
        view_count=len(view_index_rows),
        snapshot_label=snapshot_label,
    )
    (ws / "README_AGENT.md").write_text(readme, encoding="utf-8")

    # 7) 锁定为只读沙盒
    _chmod_tree_readonly(ws)
    return ws


def _build_cli_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="构建 G3 只读无泄漏冻结图谱沙盒工作区")
    p.add_argument("--cutoff", required=True, help="零泄漏截点时间（ISO-8601 BJT）")
    p.add_argument("--base-dir", default=None, help="可选沙盒输出目录（留空则自动创建临时目录）")
    p.add_argument("--snapshot-dir", default=None, help="可选冻结快照目录")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = _build_cli_parser().parse_args(argv)
    t0 = time.perf_counter()
    ws = build_readonly_graph_workspace(
        cutoff_ts=args.cutoff,
        base_dir=args.base_dir,
        snapshot_dir=args.snapshot_dir,
    )
    elapsed = time.perf_counter() - t0
    print(f"Built readonly graph workspace at: {ws} ({elapsed:.3f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
