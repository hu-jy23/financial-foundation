"""Unified read-only data engine for the Dual-Layer Financial World Model Showcase.

Strictly read-only against wt-recent/graph/, workspaces/live_eval_20261214/store/,
store_replay_v2/, and rag/index/rag.sqlite (using URI mode=ro + query_only=ON).
Never writes to graph/ or live_eval store/, never interferes with WSL runtime.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import pathlib
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from statistics import fmean
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

SHOWCASE_DIR = pathlib.Path(__file__).resolve().parent
WT_RECENT_ROOT = SHOWCASE_DIR.parents[1]
GRAPH_ROOT = WT_RECENT_ROOT / "graph"
LIVE_EVAL_ROOT = WT_RECENT_ROOT / "workspaces" / "live_eval_20261214"
STORE_LIVE = LIVE_EVAL_ROOT / "store"
STORE_REPLAY = LIVE_EVAL_ROOT / "store_replay_v2"
RAG_DB = LIVE_EVAL_ROOT / "rag" / "index" / "rag.sqlite"
LAYOUT_CACHE_PATH = SHOWCASE_DIR / ".layout_cache.json"

WINDOWS = ("30m", "1h", "2h", "4h", "6h", "12h", "1d", "2d", "3d", "4d", "1w")
LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+\.md)\)")
SECRET_RE = re.compile(
    r"(?i)cookie|authorization|bearer\s|api[_ -]?key|access[_-]?token|sk-[\w-]{12,}|tvly-[\w-]{12,}|[a-z0-9]{24,}\.[a-z0-9_-]{8,}"
)
V2_CUTOFF_KEY = "live-20261214-130119-"

_GRAPH_CACHE: Dict[str, Any] = {}


def scrub(obj: Any) -> Any:
    if isinstance(obj, str):
        return "\n".join("[敏感内容已隐藏]" if SECRET_RE.search(line) else line for line in obj.splitlines())
    if isinstance(obj, dict):
        return {k: scrub(v) for k, v in obj.items() if not SECRET_RE.search(str(k))}
    if isinstance(obj, list):
        return [scrub(x) for x in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    return obj


def safe_read(p: pathlib.Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() and not p.is_symlink() else ""
    except OSError:
        return ""


def parse_json(text: str) -> Dict[str, Any]:
    try:
        d = json.loads(text)
        return d if isinstance(d, dict) else {}
    except (ValueError, TypeError):
        return {}


def parse_jsonl(p: pathlib.Path) -> List[Dict[str, Any]]:
    out = []
    for line in safe_read(p).splitlines():
        if line.strip():
            d = parse_json(line)
            if d:
                out.append(d)
    return out


def parse_epoch(iso_str: str) -> float:
    try:
        return dt.datetime.fromisoformat(iso_str).timestamp()
    except (TypeError, ValueError, OverflowError):
        return 0.0


def tail_lines(p: pathlib.Path, limit: int = 80) -> List[str]:
    if not p.is_file() or p.is_symlink():
        return []
    try:
        with p.open("rb") as fd:
            end = fd.seek(0, 2)
            buf = b""
            while end and buf.count(b"\n") <= limit:
                chunk = min(end, 16384)
                end -= chunk
                fd.seek(end)
                buf = fd.read(chunk) + buf
            return [scrub(line) for line in buf.decode("utf-8", errors="replace").splitlines()[-limit:]]
    except OSError:
        return []


def avg(xs: List[Any]) -> Optional[float]:
    vals = [float(x) for x in xs if isinstance(x, (int, float)) and math.isfinite(float(x))]
    return fmean(vals) if vals else None


def extract_clean_excerpt(md_text: str, max_len: int = 280) -> str:
    lines = md_text.splitlines()
    start = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                start = i + 1
                break
    paras, buf = [], []
    for line in lines[start:]:
        s = line.strip()
        if not s:
            if buf:
                paras.append(" ".join(buf))
                buf = []
            continue
        if s.startswith("#") or s.startswith("|") or s.startswith(">") or s.startswith("---"):
            if buf:
                paras.append(" ".join(buf))
                buf = []
            continue
        if s.startswith("- ") or s.startswith("* "):
            s = s[2:].strip()
        buf.append(s)
    if buf:
        paras.append(" ".join(buf))

    for p in paras:
        clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", p)
        clean = re.sub(r"[`*_]", "", clean)
        clean = re.sub(r"\s+", " ", clean).strip()
        if len(clean) >= 26 and not clean.startswith("定位：") and not clean.startswith("参见"):
            return clean[:max_len] + ("…" if len(clean) > max_len else "")
    return "慢层结构节点（包含跨周期定义、传导路径与关联边界）。"


def extract_link_contexts(md_text: str, all_names: set, self_name: str) -> Dict[str, Tuple[str, str]]:
    """Return {target_name: (edge_kind, context_sentence)} for every valid markdown link."""
    results: Dict[str, Tuple[str, str]] = {}
    in_assoc_section = False
    for raw_line in md_text.splitlines():
        s = raw_line.strip()
        if s.startswith("#"):
            in_assoc_section = any(k in s for k in ("关联", "相关", "核心机制", "上位", "下位"))
            continue
        if not LINK_RE.search(s):
            continue
        plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
        plain = re.sub(r"[`*_#>-]+", " ", plain)
        plain = re.sub(r"\s+", " ", plain).strip()
        for _, href in LINK_RE.findall(s):
            target = pathlib.Path(href).stem
            if target not in all_names or target == self_name:
                continue
            kind = "struct" if in_assoc_section else "prose"
            # Pick richest prose sentence if available
            existing = results.get(target)
            if not existing or (existing[0] == "struct" and len(plain) > len(existing[1])):
                # Trim sentence around mention cleanly
                snippet = plain[:150] + ("…" if len(plain) > 150 else "")
                results[target] = (kind, snippet)
    return results


def format_expectation(e: Dict[str, Any], node_name: str) -> Dict[str, Any]:
    etype = e.get("type", "预期")
    status = e.get("status", "活跃")
    sdate = e.get("source_date") or e.get("as_of") or ""
    holder = e.get("holder") or ""
    src = e.get("source")
    src_title = src.get("title", "") if isinstance(src, dict) else str(src or "")
    src_id = src.get("article_id", "") if isinstance(src, dict) else ""
    src_url = src.get("url", "") if isinstance(src, dict) else ""

    if etype == "共识与目标":
        head = " · ".join(x for x in (e.get("horizon"), e.get("scope"), e.get("metric")) if x)
        body = e.get("expected") or ""
    elif etype == "市场隐含":
        head = " · ".join(x for x in (e.get("market_venue"), e.get("metric")) if x)
        body = e.get("priced_in") or ""
    elif etype == "情景阈值":
        head = " · ".join(x for x in (e.get("horizon"), e.get("metric")) if x)
        cond, imp = e.get("condition") or "", e.get("expected_impact") or ""
        body = f"若 {cond} → {imp}" if cond and imp else (cond or imp)
    elif etype == "催化窗口":
        head = e.get("window_date") or ""
        desc, foc = e.get("event_desc") or "", e.get("key_focus") or ""
        body = f"{desc}（关注：{foc}）" if desc and foc else (desc or foc)
    else:
        head = e.get("metric") or ""
        body = str(e.get("expected") or e.get("priced_in") or e.get("condition") or e.get("event_desc") or "")

    return {
        "exp_id": e.get("exp_id", ""),
        "node": node_name,
        "type": etype,
        "status": status,
        "superseded": status in ("已上修", "已下修", "superseded", "已失效", "历史失效"),
        "date": sdate,
        "as_of": e.get("as_of", ""),
        "head": head[:100],
        "body": body,
        "holder": holder,
        "src_title": src_title,
        "src_id": str(src_id),
        "src_url": src_url,
    }


def _compute_layouts(nodes: List[Dict[str, Any]], edges: List[List[int]]) -> Tuple[List[List[float]], List[List[float]]]:
    sig_str = f"{len(nodes)}:{len(edges)}:" + ",".join(n["name"] for n in nodes[:40])
    sig = hashlib.sha256(sig_str.encode("utf-8")).hexdigest()[:16]

    if LAYOUT_CACHE_PATH.is_file():
        cached = parse_json(safe_read(LAYOUT_CACHE_PATH))
        if cached.get("sig") == sig and len(cached.get("p3", [])) == len(nodes):
            return cached["p3"], cached["p2"]

    rng = np.random.default_rng(20261217)
    N = len(nodes)
    centers_3d = np.array([
        [-48.0,  24.0,  22.0],
        [ 48.0,  20.0, -20.0],
        [-18.0, -38.0, -36.0],
        [ 28.0, -26.0,  40.0],
    ])
    pos3 = np.zeros((N, 3), dtype=np.float64)
    for i, n in enumerate(nodes):
        pos3[i] = centers_3d[n["dom"]] + rng.normal(0, 28.0, 3)

    edges_arr = np.array(edges, dtype=np.int32)
    src_idx, dst_idx = edges_arr[:, 0], edges_arr[:, 1]

    vel3 = np.zeros_like(pos3)
    for it in range(210):
        diff = pos3[:, None, :] - pos3[None, :, :]
        dist2 = np.sum(diff * diff, axis=2) + 22.0
        inv_dist3 = 1.0 / (dist2 * np.sqrt(dist2))
        np.fill_diagonal(inv_dist3, 0.0)
        f_rep = np.sum(diff * inv_dist3[:, :, None], axis=1) * 280.0

        e_diff = pos3[dst_idx] - pos3[src_idx]
        f_att = np.zeros_like(pos3)
        np.add.at(f_att, src_idx, e_diff * 0.016)
        np.add.at(f_att, dst_idx, -e_diff * 0.016)

        f_grav = -pos3 * 0.011
        for i, n in enumerate(nodes):
            if n["deg"] >= 14:
                f_grav[i] *= 1.45

        step = 0.88 * (1.0 - it / 260.0)
        vel3 = (vel3 + (f_rep + f_att + f_grav) * 0.45) * 0.80
        disp_norm = np.linalg.norm(vel3, axis=1, keepdims=True)
        vel3 = np.where(disp_norm > 6.5, vel3 / (disp_norm + 1e-9) * 6.5, vel3)
        pos3 += vel3 * step

    pos3 -= np.mean(pos3, axis=0)
    pos3 *= 108.0 / max(np.percentile(np.linalg.norm(pos3, axis=1), 96), 1.0)

    pos2 = pos3[:, [0, 2]].copy()
    vel2 = np.zeros_like(pos2)
    for it in range(150):
        diff = pos2[:, None, :] - pos2[None, :, :]
        dist2 = np.sum(diff * diff, axis=2) + 32.0
        inv_d2 = 1.0 / dist2
        np.fill_diagonal(inv_d2, 0.0)
        f_rep = np.sum(diff * inv_d2[:, :, None], axis=1) * 36.0

        e_diff = pos2[dst_idx] - pos2[src_idx]
        f_att = np.zeros_like(pos2)
        np.add.at(f_att, src_idx, e_diff * 0.014)
        np.add.at(f_att, dst_idx, -e_diff * 0.014)

        vel2 = (vel2 + (f_rep + f_att - pos2 * 0.013) * 0.4) * 0.78
        pos2 += vel2 * (0.9 * (1.0 - it / 200.0))

    pos2 -= np.mean(pos2, axis=0)
    pos2 *= 124.0 / max(np.percentile(np.linalg.norm(pos2, axis=1), 96), 1.0)

    p3 = [[round(float(r[0]), 2), round(float(r[1]), 2), round(float(r[2]), 2)] for r in pos3]
    p2 = [[round(float(r[0]), 2), round(float(r[1]), 2)] for r in pos2]
    try:
        LAYOUT_CACHE_PATH.write_text(json.dumps({"sig": sig, "p3": p3, "p2": p2}), encoding="utf-8")
    except OSError:
        pass
    return p3, p2


def load_graph_bundle() -> Dict[str, Any]:
    """Load complete slow + fast graph data with edge causal explanations (cached by mtime)."""
    cat_path = GRAPH_ROOT / "00_start" / "catalog_index.json"
    shocks_path = GRAPH_ROOT / "50_recent" / "shocks.jsonl"
    exp_files = sorted((GRAPH_ROOT / "50_recent" / "expectations").glob("*.jsonl"))
    mtime_sig = (
        cat_path.stat().st_mtime if cat_path.exists() else 0,
        shocks_path.stat().st_mtime if shocks_path.exists() else 0,
        len(exp_files),
        max((p.stat().st_mtime for p in exp_files), default=0),
    )
    if _GRAPH_CACHE.get("mtime_sig") == mtime_sig:
        return _GRAPH_CACHE["data"]

    cat = parse_json(safe_read(cat_path))
    group_map: Dict[str, str] = {}
    for bucket in ("concepts", "mechanisms"):
        for g in cat.get(bucket, []):
            g_title = g.get("title") or g.get("code") or "其他"
            for item in g.get("items", []):
                if item.get("name"):
                    group_map[item["name"]] = g_title

    concepts = sorted((GRAPH_ROOT / "10_concepts").glob("*.md"))
    mechs = sorted((GRAPH_ROOT / "20_mechanisms").glob("*.md"))
    all_files = [(p, "concept") for p in concepts] + [(p, "mechanism") for p in mechs]
    name_to_idx = {p.stem: i for i, (p, _) in enumerate(all_files)}
    all_names = set(name_to_idx.keys())

    # Fast-layer expectations
    exp_map: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    all_expectations: List[Dict[str, Any]] = []
    exp_type_counts: Counter = Counter()
    for ep in exp_files:
        for item in parse_jsonl(ep):
            fe = format_expectation(item, ep.stem)
            exp_map[ep.stem].append(fe)
            all_expectations.append(fe)
            exp_type_counts[fe["type"]] += 1

    # Fast-layer claims
    claim_map: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    claim_total = 0
    for cp in sorted((GRAPH_ROOT / "50_recent" / "claims").glob("*.jsonl")):
        for d in parse_jsonl(cp):
            claim_total += 1
            claim_map[cp.stem].append({
                "id": (d.get("claim_id") or "")[:65],
                "status": d.get("status", "博弈中"),
                "as_of": d.get("as_of", ""),
                "thesis": (d.get("thesis") or "")[:240],
                "anchor": (d.get("key_anchor") or "")[:140],
                "falsifier": (d.get("falsifier") or "")[:140],
            })

    # Fast-layer shocks
    shocks_raw = parse_jsonl(shocks_path)
    shocks_recent = sorted(
        shocks_raw,
        key=lambda x: str(x.get("event_time") or x.get("date") or x.get("as_of") or ""),
        reverse=True,
    )[:36]

    nodes: List[Dict[str, Any]] = []
    edges_info: Dict[Tuple[int, int], Tuple[str, str]] = {}

    for i, (p, kind) in enumerate(all_files):
        txt = safe_read(p)
        name = p.stem
        ctx_map = extract_link_contexts(txt, all_names, name)
        for target_name, (ekind, sentence) in ctx_map.items():
            j = name_to_idx[target_name]
            pair = (i, j)
            if pair not in edges_info:
                edges_info[pair] = (ekind, sentence)
        exps = exp_map.get(name, [])
        claims = claim_map.get(name, [])
        nodes.append({
            "id": i,
            "name": name,
            "kind": kind,
            "group": group_map.get(name, "未分组"),
            "excerpt": extract_clean_excerpt(txt),
            "exps": exps,
            "claims": claims[:5],
            "expCount": len(exps),
            "claimCount": len(claims),
            "hasFast": len(exps) > 0,
        })

    # Deduplicate undirected display edges while preserving causal explanation sentence!
    edge_pairs: List[List[int]] = []
    edge_why: Dict[str, str] = {}
    deg = Counter()
    seen_undir = set()
    for (a, b), (ekind, sentence) in sorted(edges_info.items()):
        u, v = (a, b) if a < b else (b, a)
        key = f"{u}-{v}"
        if (u, v) not in seen_undir:
            seen_undir.add((u, v))
            edge_pairs.append([a, b])
            deg[a] += 1
            deg[b] += 1
            edge_why[key] = f"{nodes[a]['name']} → {nodes[b]['name']}：{sentence}"
        elif len(sentence) > len(edge_why.get(key, "")) and ekind == "prose":
            edge_why[key] = f"{nodes[a]['name']} → {nodes[b]['name']}：{sentence}"

    def macro_domain(group: str, name: str) -> int:
        s = group + " " + name
        if any(k in s for k in ("人工智能", "AI", "算力", "芯片", "半导体", "GPU", "云", "模型", "OpenAI", "Anthropic", "CoreWeave", "NVIDIA", "数据中心", "软件", "网络", "量子", "戴尔", "甲骨文", "科技", "平台", "前沿大模型")):
            return 0
        if any(k in s for k in ("利率", "央行", "货币", "国债", "财政", "通胀", "就业", "工资", "美联储", "流动性", "汇率", "美元", "主权", "宏观", "景气", "预期", "金融条件")):
            return 1
        if any(k in s for k in ("铜", "金", "原油", "能源", "电力", "电网", "商品", "供应链", "贸易", "关税", "出口", "地缘", "欧洲", "地产", "房地产")):
            return 2
        return 3

    for n in nodes:
        n["deg"] = deg[n["id"]]
        n["dom"] = macro_domain(n["group"], n["name"])

    p3, p2 = _compute_layouts(nodes, edge_pairs)
    for i, n in enumerate(nodes):
        n["p3"] = p3[i]
        n["p2"] = p2[i]

    all_expectations.sort(key=lambda x: (x["superseded"], -(parse_epoch(x["date"] + "T00:00:00+08:00") if len(x["date"]) == 10 else 0)))

    bundle = {
        "stats": {
            "concepts": len(concepts),
            "mechanisms": len(mechs),
            "nodes": len(nodes),
            "edges": len(edge_pairs),
            "fastNodes": sum(1 for n in nodes if n["hasFast"]),
            "totalExps": len(all_expectations),
            "expTypes": dict(exp_type_counts),
            "totalClaims": claim_total,
            "totalShocks": len(shocks_raw),
        },
        "graph": {
            "nodes": nodes,
            "edges": edge_pairs,
            "edgeWhy": edge_why,
        },
        "expectations": all_expectations,
        "shocksRecent": [
            {
                "id": s.get("shock_id") or s.get("id", ""),
                "date": s.get("date") or s.get("event_time") or s.get("as_of", ""),
                "title": s.get("title") or s.get("headline") or s.get("summary", "")[:90],
                "node": s.get("primary_node") or s.get("node") or "",
                "summary": (s.get("summary") or s.get("fact") or "")[:180],
            }
            for s in shocks_recent
        ],
    }
    _GRAPH_CACHE["mtime_sig"] = mtime_sig
    _GRAPH_CACHE["data"] = bundle
    return bundle


def lookup_rag_docs(doc_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    if not doc_ids or not RAG_DB.is_file():
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    try:
        wal = RAG_DB.with_name(RAG_DB.name + "-wal")
        active = wal.exists() and wal.stat().st_size > 0
        if active and not RAG_DB.with_name(RAG_DB.name + "-shm").exists():
            return {}
        uri = RAG_DB.as_uri() + "?mode=ro" + ("" if active else "&immutable=1")
        with closing(sqlite3.connect(uri, uri=True, timeout=0.2)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            for key in doc_ids:
                row = db.execute(
                    "SELECT doc_id, title, author, published_at_iso AS published_at, substr(body_text, 1, 700) AS preview, url FROM docs WHERE doc_id = ?",
                    (key,),
                ).fetchone()
                if row:
                    out[key] = scrub(dict(row))
    except (OSError, sqlite3.Error):
        pass
    return out


def _collect_races(dataset: str) -> List[Tuple[str, pathlib.Path]]:
    """dataset: 'clean' (v2 live + replay), 'live' (v2 live only), 'replay' (7 masked replay), 'all_live'"""
    items: List[Tuple[str, pathlib.Path]] = []
    if dataset in ("clean", "live", "all_live") and (STORE_LIVE / "races").is_dir():
        for p in sorted((STORE_LIVE / "races").glob("*.json")):
            if dataset != "all_live" and p.stem.startswith("live-") and p.stem < V2_CUTOFF_KEY:
                continue
            items.append((p.stem, STORE_LIVE))
    if dataset in ("clean", "replay") and (STORE_REPLAY / "races").is_dir():
        for p in sorted((STORE_REPLAY / "races").glob("*.json")):
            items.append((p.stem, STORE_REPLAY))
    return items


def load_eval_summary(dataset: str = "live") -> Dict[str, Any]:
    pairs = _collect_races(dataset)
    mode_rows: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    cell_rows: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    events_list: List[Dict[str, Any]] = []

    for event_id, base in pairs:
        race = parse_json(safe_read(base / "races" / f"{event_id}.json"))
        quote = parse_json(safe_read(base / "quotes" / f"{event_id}.json"))
        ev = parse_json(safe_read(base / "events" / f"{event_id}.json")) or race.get("event") or {}
        qmap = {q.get("run_id"): q for q in (quote.get("runs") or []) if isinstance(q, dict)}
        runs = race.get("runs") or []

        ev_modes = []
        ev_g3_nodes: List[str] = []
        for r in runs:
            if not isinstance(r, dict):
                continue
            mode = str(r.get("mode") or "?")
            mf = str(r.get("model_family") or "?")
            ev_modes.append(mode)
            pred = r.get("prediction") if isinstance(r.get("prediction"), dict) else {}
            assets_pred = pred.get("affected_assets") if isinstance(pred.get("affected_assets"), list) else []
            valid = r.get("status") == "ok" and bool(pred) and isinstance(assets_pred, list)
            q = qmap.get(r.get("run_id"), {})
            q_assets = q.get("assets") if isinstance(q.get("assets"), list) else []
            abstain = valid and len([a for a in assets_pred if isinstance(a, dict) and a.get("direction") in ("bullish", "bearish")]) == 0

            if mode in ("G3", "G5"):
                for ref in r.get("retrieved_refs") or []:
                    if isinstance(ref, str) and not ref.startswith("http"):
                        nm = ref.split("#")[0].split(":")[-1].split("/")[-1].removesuffix(".md").removesuffix(".full")
                        if nm and nm not in ev_g3_nodes:
                            ev_g3_nodes.append(nm)

            row_rec = {
                "valid": valid,
                "abstain": abstain,
                "lat": r.get("latency_sec") if r.get("status") == "ok" else None,
                "tools": r.get("tool_calls") if r.get("status") == "ok" else None,
                "assets": q_assets,
                "signal_count": len([a for a in assets_pred if isinstance(a, dict) and a.get("direction") in ("bullish", "bearish")]),
                "fallback": "chat_fc_fallback_r1" in str(r.get("effort") or ""),
            }
            mode_rows[mode].append(row_rec)
            cell_rows[f"{mf}__{mode}"].append(row_rec)

        events_list.append({
            "event_id": event_id,
            "source_base": "replay" if base == STORE_REPLAY else "live",
            "title": ev.get("title") or event_id,
            "published_at": ev.get("published_at") or ev.get("detected_at") or "",
            "trigger_reason": ev.get("trigger_reason") or "",
            "ok_count": race.get("ok_count", 0),
            "entrants_count": race.get("entrants_count", len(runs)),
            "modes": sorted(set(ev_modes)),
            "g3_nodes": ev_g3_nodes[:8],
            "quote_status": quote.get("status", ""),
        })

    events_list.sort(key=lambda x: str(x["published_at"]), reverse=True)

    def summarize(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        perf: Dict[str, Dict[str, Any]] = {}
        all_assets = [a for r in rows for a in r["assets"] if isinstance(a, dict)]
        for w in WINDOWS:
            ws = []
            for a in all_assets:
                wd = (a.get("windows") or {}).get(w) or {}
                if wd.get("status") == "filled" and isinstance(wd.get("signed_ret"), (int, float)):
                    ws.append(wd)
            rets = [float(w["signed_ret"]) * 100.0 for w in ws]
            hits = [1.0 if w.get("hit") else 0.0 for w in ws if w["signed_ret"] != 0]
            perf[w] = {
                "ret": round(avg(rets), 3) if rets else None,
                "hit": round(avg(hits) * 100.0, 1) if hits else None,
                "n": len(ws),
            }
        valid_rows = [r for r in rows if r["valid"]]
        return {
            "runs": len(rows),
            "ok": len(valid_rows),
            "valid_rate": round(100.0 * len(valid_rows) / len(rows), 1) if rows else 0.0,
            "abstain_rate": round(100.0 * sum(1 for r in valid_rows if r["abstain"]) / len(valid_rows), 1) if valid_rows else 0.0,
            "avg_lat": round(avg([r["lat"] for r in rows]), 1) if any(r["lat"] is not None for r in rows) else None,
            "avg_tools": round(avg([r["tools"] for r in rows]), 1) if any(r["tools"] is not None for r in rows) else None,
            "avg_signals": round(avg([r["signal_count"] for r in valid_rows]), 2) if valid_rows else 0.0,
            "fallback": sum(1 for r in rows if r["fallback"]),
            "perf": perf,
        }

    by_mode = {m: summarize(mode_rows[m]) for m in ("G1", "G2", "G3", "G4", "G5") if m in mode_rows}
    by_cell = {k: summarize(v) for k, v in sorted(cell_rows.items())}

    return {
        "dataset": dataset,
        "event_count": len(events_list),
        "by_mode": by_mode,
        "by_cell": by_cell,
        "events": events_list,
    }


def load_race_detail(event_id: str) -> Dict[str, Any]:
    if not re.fullmatch(r"[\w.-]{1,200}", event_id):
        return {}
    base = STORE_REPLAY if event_id.startswith("replay-") else STORE_LIVE
    race = parse_json(safe_read(base / "races" / f"{event_id}.json"))
    if not race:
        return {}
    quote = parse_json(safe_read(base / "quotes" / f"{event_id}.json"))
    event = parse_json(safe_read(base / "events" / f"{event_id}.json")) or race.get("event") or {}
    qmap = {q.get("run_id"): q for q in (quote.get("runs") or []) if isinstance(q, dict)}

    runs_out = []
    for r in race.get("runs") or []:
        if not isinstance(r, dict):
            continue
        pred = r.get("prediction") if isinstance(r.get("prediction"), dict) else {}
        q = qmap.get(r.get("run_id"), {})
        q_assets = q.get("assets") if isinstance(q.get("assets"), list) else []
        # Merge any unmapped prediction assets
        assets_merged = list(q_assets)
        for pa in (pred.get("affected_assets") or []):
            if not isinstance(pa, dict):
                continue
            if not any((pa.get("asset") and pa.get("asset") == qa.get("asset")) for qa in assets_merged):
                assets_merged.append(pa)

        refs = [x for x in (r.get("retrieved_refs") or []) if isinstance(x, str)]
        graph_nodes = []
        if r.get("mode") in ("G3", "G5"):
            for ref in refs:
                if not ref.startswith("http"):
                    nm = ref.split("#")[0].split(":")[-1].split("/")[-1].removesuffix(".md").removesuffix(".full")
                    if nm and nm not in graph_nodes:
                        graph_nodes.append(nm)

        runs_out.append(scrub({
            "run_id": r.get("run_id"),
            "model_family": r.get("model_family"),
            "mode": r.get("mode"),
            "effort": r.get("effort"),
            "status": r.get("status"),
            "latency_sec": r.get("latency_sec"),
            "tool_calls": r.get("tool_calls", 0),
            "prompt_tokens": r.get("prompt_tokens"),
            "completion_tokens": r.get("completion_tokens"),
            "prediction": pred,
            "assets": assets_merged,
            "refs_count": len(refs),
            "graph_nodes": graph_nodes,
            "error_msg": r.get("error_msg", ""),
        }))

    return scrub({
        "event_id": event_id,
        "cutoff_ts": race.get("cutoff_ts"),
        "ok_count": race.get("ok_count"),
        "entrants_count": race.get("entrants_count"),
        "event": event,
        "quote_status": quote.get("status", ""),
        "runs": runs_out,
    })


def load_run_provenance(event_id: str, run_id: str) -> Dict[str, Any]:
    if not re.fullmatch(r"[\w.-]{1,200}", event_id):
        return {}
    base = STORE_REPLAY if event_id.startswith("replay-") else STORE_LIVE
    race = parse_json(safe_read(base / "races" / f"{event_id}.json"))
    for r in race.get("runs") or []:
        if isinstance(r, dict) and r.get("run_id") == run_id:
            refs = [x for x in (r.get("retrieved_refs") or []) if isinstance(x, str)]
            mode = str(r.get("mode") or "")
            docs = {}
            if mode == "G2":
                docs = lookup_rag_docs(refs)
            elif mode in ("G3", "G5"):
                art_ids = [x.split(":")[-1] for x in refs if x.startswith("article:")]
                if art_ids:
                    docs = lookup_rag_docs([f"wscn-{k}-{aid}" for aid in art_ids for k in ("vip", "free")])
            sources = []
            for ref in refs:
                if ref.startswith("http"):
                    sources.append({"kind": "url", "ref": ref, "url": ref})
                elif ref in docs:
                    sources.append({"kind": "rag_doc", "ref": ref, **docs[ref]})
                else:
                    nm = ref.split("#")[0].split(":")[-1].split("/")[-1].removesuffix(".md").removesuffix(".full")
                    sources.append({"kind": "graph_node", "ref": ref, "node": nm})
            return scrub({
                "run_id": run_id,
                "mode": mode,
                "model_family": r.get("model_family"),
                "effort": r.get("effort"),
                "latency_sec": r.get("latency_sec"),
                "tool_calls": r.get("tool_calls", 0),
                "sources": sources,
                "raw_output": (r.get("raw_output") or "")[:4000],
                "error_msg": r.get("error_msg", ""),
            })
    return {}


def load_ops_status() -> Dict[str, Any]:
    hb = parse_json(safe_read(STORE_LIVE / "daemon_heartbeat.json"))
    updated_at = hb.get("updated_at") or ""
    age_sec = int(max(0, dt.datetime.now(dt.timezone.utc).timestamp() - parse_epoch(updated_at))) if updated_at else None
    online = age_sec is not None and age_sec < 360

    corpus_count = 0
    cp = STORE_LIVE / "corpus_stream.jsonl"
    if cp.is_file():
        try:
            with cp.open("rb") as fd:
                corpus_count = sum(1 for _ in fd)
        except OSError:
            pass

    q_items = parse_jsonl(STORE_LIVE / "evolution_queue.jsonl")
    q_counts = Counter((x.get("target_pipeline") or x.get("pipeline") or "other", x.get("status") or "pending") for x in q_items)

    return scrub({
        "online": online,
        "age_sec": age_sec,
        "heartbeat": hb,
        "corpus_count": corpus_count,
        "queue": {f"{k[0]}:{k[1]}": v for k, v in q_counts.items()},
        "log_tail": tail_lines(STORE_LIVE / "daemon.log", limit=40),
    })


def build_bootstrap_payload() -> Dict[str, Any]:
    gb = load_graph_bundle()
    eval_live = load_eval_summary("live")
    eval_clean = load_eval_summary("clean")
    eval_replay = load_eval_summary("replay")
    ops = load_ops_status()
    return {
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "stats": gb["stats"],
        "graph": gb["graph"],
        "expectations": gb["expectations"],
        "shocksRecent": gb["shocksRecent"],
        "eval": {
            "live": eval_live,
            "clean": eval_clean,
            "replay": eval_replay,
        },
        "ops": ops,
    }
