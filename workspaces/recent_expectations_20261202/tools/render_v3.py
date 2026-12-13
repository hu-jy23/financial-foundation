"""快图 v3 渲染器：从单源 shocks.jsonl + 同构 nodes/*.jsonl + claims/*.jsonl + series/*.csv
确定性生成 Agent 紧凑视图（views/<节点>.md）、完整视图（.full.md）、走势图（.svg）和总览页（index.html）。

支持严格按 --as-of YYYY-MM-DD 时间切片（防未来信息泄漏）。

用法（在 wt-recent 根目录）：
  python3 workspaces/recent_expectations_20261202/tools/render_v3.py [--as-of 2026-12-03] [--out graph/50_recent/views]
"""
import argparse
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_views as bv  # noqa: E402
import render as rv2  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[3]
RECENT = ROOT / "graph" / "50_recent"
CATALOG = ROOT / "graph" / "00_start" / "catalog_index.json"
E = bv.e


def load_slow_adjacency():
    """读取慢层 catalog_index.json，构建对象节点、关系节点及 parent_ids 父子继承的无向邻接表。"""
    if not CATALOG.exists():
        return {}
    d = json.loads(CATALOG.read_text(encoding="utf-8"))
    c_by_id = {it["id"]: it["name"] for g in d.get("concepts", []) for it in g.get("items", [])}
    m_by_id = {it["id"]: it["name"] for g in d.get("mechanisms", []) for it in g.get("items", [])}
    all_by_id = {**c_by_id, **m_by_id}
    adj = {}
    for g in d.get("concepts", []) + d.get("mechanisms", []):
        for it in g.get("items", []):
            iname = it["name"]
            for pid in it.get("parent_ids", []):
                if pid in all_by_id:
                    pname = all_by_id[pid]
                    adj.setdefault(iname, set()).add(pname)
                    adj.setdefault(pname, set()).add(iname)
    for g in d.get("mechanisms", []):
        for m in g.get("items", []):
            mname = m["name"]
            for nid in m.get("node_ids", []):
                if nid in c_by_id:
                    cname = c_by_id[nid]
                    adj.setdefault(mname, set()).add(cname)
                    adj.setdefault(cname, set()).add(mname)
            for rmid in m.get("related_mechanism_ids", []):
                if rmid in m_by_id:
                    rname = m_by_id[rmid]
                    adj.setdefault(mname, set()).add(rname)
                    adj.setdefault(rname, set()).add(mname)
    return adj


def related_paths(node, adj, active_nodes):
    """返回慢层中与 node 距离 1-hop 或 2-hop 的其他活跃节点及路径说明。"""
    out = {}
    hop1 = sorted(adj.get(node, set()))
    for n1 in hop1:
        if n1 in active_nodes and n1 != node:
            out[n1] = f"直连「{n1}」"
    for mid in hop1:
        for n2 in sorted(adj.get(mid, set())):
            if n2 in active_nodes and n2 != node and n2 not in out:
                out[n2] = f"经「{mid}」连至「{n2}」"
    return out


def read_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def load_shocks(as_of):
    shocks = {}
    for s in read_jsonl(RECENT / "shocks.jsonl"):
        if as_of and (s.get("date") or "") > as_of:
            continue
        shocks[s["shock_id"]] = s
    return shocks


def safe_fname(node):
    return node.replace("/", "／")


def load_claims(node, as_of):
    """按 claim_id 聚合，严格只取 as_of <= 截点 的最新版本。"""
    latest = {}
    for c in read_jsonl(RECENT / "claims" / f"{safe_fname(node)}.jsonl"):
        if as_of and (c.get("as_of") or "") > as_of:
            continue
        cid = c["claim_id"]
        prev = latest.get(cid)
        if prev is None or (c.get("as_of") or "") >= (prev.get("as_of") or ""):
            latest[cid] = c
    order = {"主导": 0, "博弈中": 1, "边缘化": 2, "已证伪": 3}
    return sorted(latest.values(), key=lambda x: (order.get(x.get("status"), 9), x.get("claim_id", "")))


def load_expectations(node, as_of):
    """按 exp_id 聚合非日历市场预期，严格只取 as_of <= 截点 的最新版本。"""
    latest = {}
    for ex in read_jsonl(RECENT / "expectations" / f"{safe_fname(node)}.jsonl"):
        if as_of and (ex.get("as_of") or "") > as_of:
            continue
        eid = ex["exp_id"]
        prev = latest.get(eid)
        if prev is None or (ex.get("as_of") or "") >= (prev.get("as_of") or ""):
            latest[eid] = ex
    t_order = {"共识与目标": 0, "市场隐含": 1, "情景阈值": 2, "催化窗口": 3}
    return sorted(latest.values(), key=lambda x: (t_order.get(x.get("type"), 9), x.get("window_date") or x.get("horizon") or "", x.get("exp_id", "")))


def resolve_entry(entry, shock):
    """将节点记录与单源 shock 合并成渲染用的统一字典（保留原 v2 快讯展示能力）。"""
    af = entry.get("after") or {}
    merged = {
        "entry_id": entry.get("entry_id"),
        "shock_id": entry.get("shock_id"),
        "date": entry.get("date") or shock.get("date"),
        "time_bjt": shock.get("time_bjt") or entry.get("time_bjt") or "",
        "node": entry.get("node"),
        "node_type": entry.get("node_type") or "对象",
        "status": entry.get("status") or "偏离",
        "kind": shock.get("kind"),
        "title": shock.get("title"),
        "event": shock.get("event"),
        "holder": entry.get("holder"),
        "after_label": entry.get("after_label"),
        "baseline": shock.get("baseline") or {},
        "alt_baselines": shock.get("alt_baselines") or [],
        "actual": shock.get("actual") or {},
        "deviation": {
            "direction": (shock.get("deviation") or {}).get("direction"),
            "size": (shock.get("deviation") or {}).get("size"),
            "unit": (shock.get("deviation") or {}).get("unit"),
            "note": entry.get("node_note") or "",
        },
        "after": af,
        "gist": entry.get("gist") or shock.get("gist") or "",
        "baseline_level": shock.get("source_level") or "聚合",
        "baseline_backed": bool(shock.get("source_backed")),
        "after_level": af.get("level") or "聚合",
        "after_backed": bool(af.get("backed")),
    }
    merged["check"] = rv2.check(merged)
    return merged


def disp_time(x):
    """优先显示精确到分钟的北京时间（如 12-04 21:30 BJT），无精确时间时回退到 MM-DD。"""
    tb = (x.get("time_bjt") or "").strip()
    if tb:
        return tb[5:] if len(tb) >= 10 and tb[4] == "-" else tb
    return (x.get("date") or "")[5:]


def flash_md_v3(x):
    s = rv2.flash_md(x)
    dt = disp_time(x)
    d5 = (x.get("date") or "")[5:]
    if dt != d5 and s.startswith(f"- {d5}｜"):
        s = f"- {dt}｜" + s[len(f"- {d5}｜"):]
    return s + f" `[shock:{x['shock_id']}]`"


def flash_html_v3(x):
    h = rv2.flash_html(x)
    dt = disp_time(x)
    d5 = (x.get("date") or "")[5:]
    if dt != d5:
        h = h.replace(f'<span class="fl-d">{E(d5)}</span>', f'<span class="fl-d">{E(dt)}</span>', 1)
    return h


def alt_note_md(x):
    alts = x.get("alt_baselines") or []
    if not alts:
        return ""
    parts = [f"{rv2.fv(a.get('value'), a.get('unit'))}（{a.get('note') or ''}）" for a in alts]
    return "；其他调查口径：" + "、".join(parts)


def claim_html(c):
    st = c.get("status") or "博弈中"
    prev = c.get("prev_status")
    act = c.get("action")
    st_lbl = f"{prev}→{st}" if prev and prev != st else st
    if act:
        st_lbl += f"·{act}"
    cls = "dom" if st == "主导" else ("con" if st == "博弈中" else "dim")
    ws = c.get("watch_signals") or []
    ws_html = (
        '<p class="clm-w"><b>观测哨兵：</b>' + "".join(f'<span class="ws-pill">{E(w)}</span>' for w in ws) + "</p>"
        if ws else ""
    )
    return (
        f'<div class="clm {cls}"><div class="clm-h"><span class="clm-st">{E(st_lbl)}</span>'
        f'<span class="clm-id">{E(c.get("claim_id"))}</span>'
        f'<span class="clm-d">截至 {E((c.get("as_of") or "")[5:])}</span></div>'
        f'<p class="clm-t">{E(c.get("thesis"))}</p>'
        f'<p class="clm-m"><b>当前锚：</b>{E(c.get("key_anchor"))}｜<b>反证：</b>{E(c.get("falsifier"))}</p>{ws_html}</div>'
    )


def exp_md_line(ex):
    tp = ex.get("type") or "共识与目标"
    st = ex.get("status") or "活跃"
    sdate = (ex.get("source_date") or ex.get("as_of") or "")[5:]
    src = ex.get("source") or {}
    aid = f"#{src['article_id']}" if src.get("article_id") else ""
    tag = f"`[原判 {sdate}{(' ' + aid) if aid else ''}]`"
    if tp == "共识与目标":
        sc = f"[{ex['scope']}] " if ex.get("scope") else ""
        ht = f"（{ex.get('holder_type') or '机构/研究观点'}｜{ex.get('holder') or ''}）"
        div = f"｜分歧：{ex['divergence']}" if ex.get("divergence") else ""
        return f"- **[共识与目标·{st}]** {sc}**{ex.get('metric')}**（{ex.get('horizon') or '—'}）：{ex.get('expected')}{ht}{div} {tag}"
    if tp == "市场隐含":
        mv = "｜".join(p for p in [ex.get("market_venue"), ex.get("holder")] if p)
        mv_s = f"（{mv}）" if mv else ""
        return f"- **[市场隐含·{st}]** **{ex.get('metric')}**{mv_s}：{ex.get('priced_in')} {tag}"
    if tp == "情景阈值":
        hz = f"（{ex.get('horizon')}）" if ex.get("horizon") else ""
        hd = f"（{ex['holder']}）" if ex.get("holder") else ""
        return f"- **[情景阈值·{st}]** **{ex.get('metric')}**{hz}：若 {ex.get('condition')} → {ex.get('expected_impact')}{hd} {tag}"
    hd = f"（{ex['holder']}）" if ex.get("holder") else ""
    return f"- **[催化窗口·{st}]** `{ex.get('window_date') or '待定'}` **{ex.get('event_desc')}**｜关注：{ex.get('key_focus') or '—'}{hd} {tag}"


def exp_html(ex):
    tp = ex.get("type") or "共识与目标"
    st = ex.get("status") or "活跃"
    cls = {"共识与目标": "e1", "市场隐含": "e2", "情景阈值": "e3", "催化窗口": "e4"}.get(tp, "e1")
    sdate = (ex.get("source_date") or ex.get("as_of") or "")[5:]
    src = ex.get("source") or {}
    src_lbl = f"原判 {sdate}" + (f" · #{src['article_id']}" if src.get("article_id") else "")
    if tp == "共识与目标":
        sc = f'<span class="exp-sc">{E(ex["scope"])}</span>' if ex.get("scope") else ""
        body = f'{sc}<b>{E(ex.get("metric"))}</b>（{E(ex.get("horizon") or "—")}）：{E(ex.get("expected"))}'
        sub_parts = [p for p in [ex.get("holder_type"), ex.get("holder"), (f"分歧：{ex['divergence']}" if ex.get("divergence") else "")] if p]
        sub = "｜".join(sub_parts)
    elif tp == "市场隐含":
        mv = f"（{ex['market_venue']}）" if ex.get("market_venue") else ""
        body = f'<b>{E(ex.get("metric"))}</b>{E(mv)}：{E(ex.get("priced_in"))}'
        sub = "｜".join(p for p in [ex.get("holder"), ex.get("revision_note")] if p)
    elif tp == "情景阈值":
        hz = f"（{ex['horizon']}）" if ex.get("horizon") else ""
        body = f'<b>{E(ex.get("metric"))}</b>{E(hz)}：若 {E(ex.get("condition"))} → {E(ex.get("expected_impact"))}'
        sub = ex.get("holder") or ""
    else:
        body = f'<code>{E(ex.get("window_date") or "待定")}</code> <b>{E(ex.get("event_desc"))}</b>'
        sub = "｜".join(p for p in [(f"关注：{ex['key_focus']}" if ex.get("key_focus") else ""), ex.get("holder")] if p)
    sub_html = f'<div class="exp-s">{E(sub)}</div>' if sub else ""
    return (
        f'<div class="exp {cls}"><div class="exp-h"><span class="exp-tp">{E(tp)}·{E(st)}</span>'
        f'<span class="exp-d">{E(src_lbl)}</span></div>'
        f'<div class="exp-b">{body}</div>{sub_html}</div>'
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--as-of", default=None, help="截点日期 YYYY-MM-DD（默认取 shocks.jsonl 最新日期或 2026-12-03）")
    ap.add_argument("--out", default=None, help="视图输出目录（默认 graph/50_recent/views）")
    a = ap.parse_args()

    all_shocks = read_jsonl(RECENT / "shocks.jsonl")
    as_of = a.as_of or max((s.get("date") or "" for s in all_shocks), default="2026-12-03")
    if as_of < "2026-12-03" and not a.as_of:
        as_of = "2026-12-03"
    out_dir = pathlib.Path(a.out) if a.out else (RECENT / "views")
    out_dir.mkdir(parents=True, exist_ok=True)

    # 覆盖 build_views.END，使 series() 与 svg_chart() 严格截断在 as_of
    bv.END = as_of
    shocks = load_shocks(as_of)

    # 收集所有待渲染节点（保持 bv.NODES 顺序，再补任何新增 nodes/*.jsonl / claims/*.jsonl / expectations/*.jsonl）
    node_files = {p.stem.replace("／", "/"): p for p in sorted((RECENT / "nodes").glob("*.jsonl"))}
    claim_only_nodes = {
        p.stem.replace("／", "/")
        for p in sorted((RECENT / "claims").glob("*.jsonl"))
        if any((c.get("as_of") or "") <= as_of for c in read_jsonl(p))
    }
    exp_only_nodes = {
        p.stem.replace("／", "/")
        for p in sorted((RECENT / "expectations").glob("*.jsonl"))
        if any((ex.get("as_of") or "") <= as_of for ex in read_jsonl(p))
    } if (RECENT / "expectations").exists() else set()
    all_active = set(node_files) | claim_only_nodes | exp_only_nodes
    ordered_nodes = [n for n in bv.NODES if n in all_active] + sorted(n for n in all_active if n not in bv.NODES)
    slow_adj = load_slow_adjacency()

    # 预先解析全部活跃节点的条目，供顺慢图投影使用
    resolved_by_node = {}
    for node in ordered_nodes:
        raw_entries = [e for e in read_jsonl(node_files[node]) if (e.get("date") or "") <= as_of] if node in node_files else []
        exs = [resolve_entry(e, shocks[e["shock_id"]]) for e in raw_entries if e.get("shock_id") in shocks]
        exs.sort(key=lambda r: (r.get("date") or "", r.get("shock_id") or ""))
        resolved_by_node[node] = exs

    active_set = set(ordered_nodes)
    cards, toc = [], []
    total_entries = total_dev = total_keep = total_bad = 0

    for node in ordered_nodes:
        exs = resolved_by_node[node]
        own_sids = {x["shock_id"] for x in exs}
        # 顺慢层图谱自动投影 1-hop / 2-hop 相邻活跃节点的近期冲击
        proj = []
        seen_proj = set()
        for nb, path_txt in related_paths(node, slow_adj, active_set).items():
            for x in reversed(resolved_by_node.get(nb, [])):
                sid = x["shock_id"]
                if sid in own_sids or (nb, sid) in seen_proj:
                    continue
                seen_proj.add((nb, sid))
                proj.append((x.get("date") or "", nb, path_txt, x))
        proj.sort(key=lambda t: t[0], reverse=True)
        proj = proj[:8]

        claims = load_claims(node, as_of)
        exps = load_expectations(node, as_of)
        node_type = (exs[0]["node_type"] if exs else (claims[0]["node_type"] if claims else (exps[0]["node_type"] if exps else "对象")))

        fn = safe_fname(node)
        csids, mode, _ = bv.NODES.get(node, ([], "level", []))
        svg = bv.svg_chart(node, csids, mode, [], [], legend=f"参考：锚定指标日线（截至 {as_of}，浅色底为近一月）。图上不标事件。") if csids else ""
        if svg:
            (out_dir / f"{fn}.svg").write_text(svg, encoding="utf-8")
        s_all = bv.series(csids[0]) if csids else []
        w = [v for d, v in s_all if d >= bv.WSTART]
        chg = (w[-1] / w[0] - 1) * 100 if len(w) >= 2 else None
        anchors = "、".join(bv.NAME.get(s, s) for s in csids) or "无日频价格锚点"

        # 预测者快照（按 as_of 严格过滤）
        recs = [r for r in bv.load_node_records(fn) if (r.get("date") or "") <= as_of]
        led = [r for r in bv.ledger([], recs) if bv.num(r["now"]) is not None]
        snap = rv2.snapshot(node, led)

        n_dev = sum(1 for x in exs if x.get("status") != "保持")
        n_keep = len(exs) - n_dev
        bad = sum(1 for x in exs if x["check"]["ok"] is False)
        total_entries += len(exs)
        total_dev += n_dev
        total_keep += n_keep
        total_bad += bad

        # ---- Agent 紧凑视图 <节点>.md ----
        head = (
            f"---\nid: RXV-{node}\ntype: recent_expectations_view\nnode: {node}\nnode_type: {node_type}\n"
            f"as_of: {as_of}\ngenerated: true\nschema: v3\n---\n\n# {node}（{node_type}节点）：近期预期\n\n"
            f"生成文件（截点 {as_of}），不要手改。底层数据来自单源 `shocks.jsonl` + 节点同构记录 + 活跃主线。\n\n"
        )
        clm_lines = ["## 当前活跃预期主线", ""]
        if claims:
            for c in claims:
                clm_lines.append(f"- **[{c.get('status')}] {c.get('claim_id')}**（截至 {c.get('as_of')}）：{c.get('thesis')}")
                clm_lines.append(f"  - 当前锚：{c.get('key_anchor')}｜反证：{c.get('falsifier')}")
                if c.get("watch_signals"):
                    clm_lines.append(f"  - 观测哨兵：{'；'.join(c['watch_signals'])}")
        else:
            clm_lines.append("暂无活跃主线。")
        clm_md = "\n".join(clm_lines) + "\n\n"

        exp_md = ""
        if exps:
            exp_md = f"## 市场共识与情景锚（非日历预期，共 {len(exps)} 条）\n\n" + "\n".join(exp_md_line(ex) for ex in exps) + "\n\n"

        rows = ["| 日期 | 收盘 | 日变动 |", "|---|---|---|"]
        s0 = s_all[-11:]
        for (da, va), (db, vb) in zip(s0, s0[1:]):
            c = (vb - va) * 100 if csids and csids[0] in bv.BP else (vb / va - 1) * 100
            rows.append(f"| {db} | {vb:g} | {c:+.1f}{'bp' if csids and csids[0] in bv.BP else '%'} |")
        price_md = (
            f"## 参考走势：{anchors}（最近 10 个交易日）\n\n" + "\n".join(rows) + f"\n\n曲线：[{fn}.svg]({fn}.svg)\n\n"
            if csids else "## 参考走势\n\n没有日频价格锚点。\n\n"
        )

        tl_md = (
            f"## 预期变化与保持时间线（最新在前，共偏离 {n_dev} / 保持 {n_keep}；详情见 [{fn}.full.md]({fn}.full.md)）\n\n"
            + ("\n".join(flash_md_v3(x) for x in reversed(exs)) if exs else "暂无记录。")
            + "\n\n"
        )
        proj_md = ""
        if proj:
            pm = ["## 关联节点传导（顺慢层图谱自动投影，不重复写入本节点）", ""]
            for _, nb, path_txt, x in proj:
                pm.append(f"- {(x.get('date') or '')[5:]}｜来自**{nb}**（{path_txt}）｜{rv2.head_title(x)}（{rv2.dev_text(x)}） `[shock:{x['shock_id']}]`")
            proj_md = "\n".join(pm) + "\n\n"
        snap_md = ""
        if snap:
            sm = ["## 预测者快照（参考，不是预期变化）", "", "| 日期 | 谁 | 指标 | 数值 | 期限 | 级别 |", "|---|---|---|---|---|---|"]
            sm += [f"| {(r['date'] or '')[5:10]} | {r['holder']} | {r['metric']} | {r['now']} {r['unit'] or ''} | {r['horizon'] or ''} | {r['level']} |" for r in snap]
            snap_md = "\n".join(sm) + "\n"

        compact = head + clm_md + exp_md + price_md + tl_md + proj_md + snap_md
        (out_dir / f"{fn}.md").write_text(compact, encoding="utf-8")

        tl_full = "## 预期时间线详情（单源冲击 + 本节点影响）\n\n" + (
            "\n".join(rv2.event_md(x) + (f"- 补充口径{alt_note_md(x)}\n" if alt_note_md(x) else "") for x in exs)
            if exs else "暂无记录。\n"
        )
        (out_dir / f"{fn}.full.md").write_text(compact + "\n" + tl_full, encoding="utf-8")

        # ---- HTML 卡片 ----
        proj_html = ""
        if proj:
            p_items = "".join(
                f'<li><b>{E((x.get("date") or "")[5:])}</b>｜来自 <b>{E(nb)}</b>（{E(path_txt)}）｜{E(rv2.head_title(x))}（{E(rv2.dev_text(x))}）</li>'
                for _, nb, path_txt, x in proj
            )
            proj_html = f'<details open><summary>关联节点传导（顺慢层图谱自动投影，{len(proj)} 条）</summary><ul class="proj">{p_items}</ul></details>'
        snap_rows = "".join(
            f'<tr><td class="nw">{E((r["date"] or "")[5:10])}</td><td>{E(r["holder"])}</td><td>{E(r["metric"])}</td>'
            f'<td>{E(r["now"])} {E(r["unit"])}</td><td>{E(r["horizon"])}</td><td class="nw">{E(r["level"])}</td></tr>'
            for r in snap
        )
        chg_t = f"；窗口内变动 {chg:+.1f}%" if chg is not None else ""
        badge = f'<span class="nt {"rel" if node_type == "关系" else "obj"}">{E(node_type)}节点</span>'
        clm_html = "".join(claim_html(c) for c in claims) if claims else '<p class="meta">暂无活跃主线。</p>'
        exps_html = (
            f'<h3>市场共识与情景锚<small>非日历预期 {len(exps)} 条（共识与目标 / 市场隐含 / 情景阈值 / 催化窗口）</small></h3>'
            + "".join(exp_html(ex) for ex in exps)
            if exps else ""
        )
        cards.append(
            f'<section class="card" id="n{len(cards)}"><h2>{E(node)} {badge}</h2>'
            f'<p class="meta">参考指标：{E(anchors)}{chg_t}</p>{svg}'
            f'<h3>当前活跃预期主线</h3>{clm_html}'
            f'{exps_html}'
            f'<h3>预期变化与保持时间线<small>偏离 {n_dev} 个，保持 {n_keep} 个（引用全局单源 shocks.jsonl）</small></h3>'
            + ("".join(flash_html_v3(x) for x in reversed(exs)) if exs else '<p class="meta">暂无记录。</p>')
            + proj_html
            + (f'<details><summary>预测者快照（参考，{len(snap)} 条，点开）</summary><table><tr><th>日期</th><th>谁</th><th>指标</th><th>数值</th><th>期限</th><th>级别</th></tr>{snap_rows}</table></details>' if snap else "")
            + "</section>"
        )
        toc.append(f'<a href="#n{len(cards) - 1}">{E(node)}（{n_dev}/{n_keep}）</a>')

    css = ("""<style>:root{--bg:#fbfaf7;--fg:#222;--mut:#777;--line:#ddd;--card:#fff;--up:#c0392b;--down:#1b7a3a;--mix:#b8860b;--keep:#888;--acc:#2b5ea7}
@media (prefers-color-scheme:dark){:root{--bg:#17171a;--fg:#e6e3dc;--mut:#9a9a9a;--line:#33343a;--card:#1e1f24;--up:#ff8a80;--down:#7fdc9a;--mix:#ffc766;--keep:#9aa0aa;--acc:#7aa8f8}}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.65 -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}main{max-width:62rem;margin:0 auto;padding:1.5rem 16px 4rem}
h1{font-size:1.4rem}h2{font-size:1.15rem;margin:.2rem 0;display:flex;align-items:center;gap:.5rem}h3{font-size:1rem;margin:1rem 0 .4rem}h3 small{color:var(--mut);font-weight:400;margin-left:.6rem}
.nt{font-size:.75rem;padding:.05rem .45rem;border-radius:4px;font-weight:500;border:1px solid var(--line)}.nt.obj{color:var(--acc);border-color:var(--acc)}.nt.rel{color:var(--mix);border-color:var(--mix)}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:.9rem 1.1rem;margin:1.2rem 0}.meta{color:var(--mut);font-size:.88rem;margin:.2rem 0 .5rem}.box{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:.75rem 1rem;margin:.8rem 0}
.toc a{display:inline-block;margin:.15rem .6rem .15rem 0;color:inherit}svg{width:100%;height:auto}
.clm{border-left:4px solid var(--acc);background:rgba(43,94,167,.06);padding:.5rem .75rem;margin:.5rem 0;border-radius:0 6px 6px 0}.clm.con{border-color:var(--mix);background:rgba(184,134,11,.06)}.clm.dim{border-color:var(--keep)}
.clm-h{display:flex;gap:.5rem;align-items:center;font-size:.82rem;color:var(--mut)}.clm-st{font-weight:700;color:var(--fg);padding:0 .35rem;border:1px solid var(--line);border-radius:3px}.clm-d{margin-left:auto}.clm-t{margin:.25rem 0;font-weight:500}.clm-m{margin:.15rem 0;font-size:.86rem;color:var(--mut)}.clm-w{margin:.25rem 0 0;font-size:.82rem;color:var(--mut)}
.ws-pill{display:inline-block;padding:.05rem .45rem;margin:.1rem .3rem .1rem 0;border-radius:10px;background:rgba(43,94,167,.1);color:var(--acc);font-size:.8rem}
.exp{border:1px solid var(--line);border-left:3px solid var(--acc);border-radius:6px;padding:.45rem .7rem;margin:.35rem 0;font-size:.9rem}
.exp.e2{border-left-color:var(--up)}.exp.e3{border-left-color:var(--mix)}.exp.e4{border-left-color:var(--down)}
.exp-h{display:flex;justify-content:space-between;font-size:.8rem;margin-bottom:.15rem}.exp-tp{font-weight:600;color:var(--acc)}.exp.e2 .exp-tp{color:var(--up)}.exp.e3 .exp-tp{color:var(--mix)}.exp.e4 .exp-tp{color:var(--down)}
.exp-d,.exp-s{color:var(--mut);font-size:.82rem}.exp-s{margin-top:.15rem}.exp-sc{display:inline-block;padding:0 .35rem;margin-right:.35rem;border-radius:4px;background:rgba(128,128,128,.12);font-size:.8rem}
.ex{border-left:4px solid var(--keep);padding:.4rem .7rem;margin:.7rem 0;background:rgba(127,127,127,.06);border-radius:0 6px 6px 0}.ex.up{border-color:var(--up)}.ex.down{border-color:var(--down)}.ex.mix{border-color:var(--mix)}
.ex header{display:flex;flex-wrap:wrap;gap:.5rem;align-items:baseline}.ex .d{font-weight:600}.ex .tag{font-size:.8rem;padding:0 .4rem;border:1px solid var(--line);border-radius:3px}.ex .k{color:var(--mut);font-size:.85rem}
.tri{display:grid;grid-template-columns:1fr auto 1fr auto 1fr;gap:.5rem;margin:.4rem 0}.tri h4{margin:0;font-size:.8rem;color:var(--mut)}.tri h4 small{margin-left:.4rem;font-weight:400}.tri p{margin:.1rem 0}.tri .v{font-weight:600}.tri .s{font-size:.8rem;color:var(--mut)}.ar{align-self:center;color:var(--mut)}
@media (max-width:640px){.tri{grid-template-columns:1fr}.ar{display:none}}
.fl{border-top:1px solid var(--line);padding:.75rem 0}.fl-h{display:flex;gap:.6rem;align-items:center;font-size:.85rem;color:var(--mut)}.fl-d{font-weight:600;color:var(--fg)}
.fl-k{padding:0 .4rem;border:1px solid var(--line);border-radius:3px}.fl-t{margin-left:auto}.fl.up .fl-t,.fl.up .dv b{color:var(--up)}.fl.down .fl-t,.fl.down .dv b{color:var(--down)}.fl.mix .fl-t{color:var(--mix)}
.fl-title{font-size:1.05rem;font-weight:700;margin:.25rem 0 .5rem}.fl-nums{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:.4rem .9rem}@media (max-width:640px){.fl-nums{grid-template-columns:repeat(2,minmax(0,1fr))}}
.fl-nums small{display:block;color:var(--mut);font-size:.75rem}.fl-nums b{font-size:1.05rem}.fl-nums .gist{grid-column:1/-1}.fl-nums .gist b{font-weight:500;font-size:.95rem}
.fl-more summary{display:inline-block;margin-top:.55rem;padding:.25rem .9rem;border-radius:6px;background:rgba(80,140,230,.14);color:#4f8fe8;font-size:.88rem;list-style:none}
.fl-more summary::-webkit-details-marker{display:none}.fl-more summary::after{content:" ›"}.fl-more[open] summary::after{content:" ‹"}.fl-more .ex{margin-top:.6rem}
.n{margin:.2rem 0;font-size:.9rem}.warn{color:var(--up)}table{border-collapse:collapse;width:100%;font-size:.86rem}th,td{border-bottom:1px solid var(--line);padding:.3rem .4rem;text-align:left;vertical-align:top}.nw{white-space:nowrap}summary{cursor:pointer;color:var(--mut);margin:.4rem 0}a{color:inherit}</style>""")

    intro = (
        f'<div class="box"><b>快图 v3（与慢图拓扑同构，截点 {E(as_of)}）：</b>'
        f'全库共有 <b>{len(shocks)}</b> 条去重后的客观冲击（<code>shocks.jsonl</code>），映射到 <b>{len(ordered_nodes)}</b> 个慢层同构节点（对象与关系节点平权），'
        f'共产生 <b>{total_entries}</b> 条节点预期记录（偏离 {total_dev} / 保持 {total_keep}）。'
        f'每个节点三块：<b>参考走势图</b>、<b>当前活跃预期主线</b>、<b>预期变化与保持时间线</b>。支持 <code>--as-of</code> 确定性切片。</div>'
    )
    brief_html = ""
    bp = out_dir / "briefing.json"
    if bp.exists():
        bd = json.loads(bp.read_text(encoding="utf-8"))
        if bd.get("as_of") == as_of:
            d_cards = "".join(
                f'<div class="clm con"><div class="clm-h"><span class="clm-st">多空分歧</span>'
                f'<span>{E("、".join(dv.get("nodes", [])))}</span></div>'
                f'<p class="clm-t">{E(dv.get("title"))}</p>'
                f'<p class="clm-m"><b>看点：</b>{E(dv.get("watch"))}</p></div>'
                for dv in bd.get("divergences", [])
            )
            u_rows = "".join(
                f'<tr><td class="nw">{E((m.get("time_bjt") or "")[5:16])}</td><td class="nw">{E(m.get("country"))}</td>'
                f'<td>{E(m.get("title"))}</td><td class="nw">{E((m.get("forecast") or "—") + (m.get("unit") if m.get("forecast") else ""))}</td></tr>'
                for m in bd.get("upcoming", [])[:10]
            )
            brief_html = (
                f'<section class="card"><h2>市场分歧与下周看点 <a href="briefing.html" style="font-size:.82rem;margin-left:auto;color:var(--acc);font-weight:500">打开独立简报页 →</a></h2>'
                f'{d_cards}'
                f'<details open><summary>未来一周重点日程（前 10 项，完整版见 <a href="briefing.html">briefing.html</a>）</summary>'
                f'<table><tr><th>北京时间</th><th>地区</th><th>事件</th><th>市场预期</th></tr>{u_rows}</table></details></section>'
            )

    tasks_html = ""
    tp = RECENT / "tasks.json"
    if tp.exists():
        td = json.loads(tp.read_text(encoding="utf-8"))
        t_items = []
        for tk in td.get("tasks", []):
            pts = "".join(f"<li>{E(x)}</li>" for x in tk.get("details", []))
            t_items.append(
                f'<div class="clm"><div class="clm-h"><span class="clm-st">{E(tk.get("status"))}</span>'
                f'<span class="clm-id">{E(tk.get("id"))}｜优先级：{E(tk.get("priority"))}</span>'
                f'<span class="clm-d">{E(tk.get("owner"))}</span></div>'
                f'<p class="clm-t">{E(tk.get("title"))}</p>'
                f'<ul class="proj" style="margin:.2rem 0 .1rem;padding-left:1.2rem;font-size:.88rem;color:var(--mut)">{pts}</ul></div>'
            )
        if t_items:
            tasks_html = (
                f'<section class="card"><h2>待办任务板<small style="color:var(--mut);font-weight:400;font-size:.82rem;margin-left:.5rem">更新于 {E(td.get("updated"))}</small></h2>'
                f'{"".join(t_items)}</section>'
            )

    page = (
        f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>快图 v3｜近期预期（截至 {E(as_of)}）</title>{css}</head><body><main>'
        f'<h1>快图 v3：近期预期（截至 {E(as_of)}）</h1>{intro}'
        f'{tasks_html}'
        f'{brief_html}'
        f'<p class="toc">{"".join(toc)}</p>{"".join(cards)}</main></body></html>'
    )
    (out_dir / "index.html").write_text(page, encoding="utf-8")
    print(f"渲染完成（as_of={as_of}）：唯一 shocks={len(shocks)}，节点={len(ordered_nodes)}，节点条目={total_entries}（偏离 {total_dev} / 保持 {total_keep}），数值矛盾={total_bad}")
    print(f"输出目录：{out_dir}")


if __name__ == "__main__":
    main()
