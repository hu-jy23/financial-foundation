"""G3 极简只读双层图谱 Function Calling 工具 API（Part 2C · Hydrogen-C）。

供 DeepSeek API（路线 2 Function Calling 自主游走图谱）调用，提供 3 个极简、确定性、
严格按 `cutoff_ts` 防泄漏过滤的只读工具及 OpenAI-compatible `TOOL_SCHEMAS`：
1. `list_graph_nodes(keyword="", node_type="", limit=20)`
2. `read_fast_node(node_name, cutoff_ts)`
3. `read_slow_node(node_name, max_chars=4000)`
以及统一分发器 `dispatch_graph_tool(name, arguments, cutoff_ts) -> str`。

防泄漏原则：
- `TOOL_SCHEMAS` 不向模型暴露 `cutoff_ts` 参数；由调用方在 `dispatch_graph_tool` 中强制注入
  权威 `cutoff_ts`，即便模型试图在 `arguments` 中伪造 `cutoff_ts` 也会被无条件覆盖。
- 截点后新建的慢层节点与慢层事后修订段落均被严格隐藏。
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from .compiler import (
    ACTIONABLE_CATEGORIES,
    ALIAS_RULES,
    GraphContextCompiler,
    SlowNode,
    _compile_alias_pattern,
    _is_ascii_word,
    _normalize_date_str,
    _trim_sentence,
    get_default_compiler,
    parse_cutoff_ts,
)

# ---- OpenAI-compatible Function Calling Schemas（供 DeepSeek API tools 参数直接传入） ----
TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_graph_nodes",
            "description": (
                "按中英文关键词、别名或股票/商品代码检索双层金融图谱的 305 个慢层概念与机制节点"
                "（如搜 'Oracle' 返回 '甲骨文'，搜 'HBM' 返回 'HBM与存储芯片'/'Micron'），"
                "并标注各节点在快层是否拥有活跃非日历预期与叙事主线。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {
                        "type": "string",
                        "description": "中英文关键词、公司名、Ticker 或别名（留空则按快层活跃度列出热门节点）。",
                        "default": "",
                    },
                    "node_type": {
                        "type": "string",
                        "enum": ["", "concept", "mechanism"],
                        "description": "节点类型过滤：'' 全部，'concept' 仅概念/标的，'mechanism' 仅传导机制。",
                        "default": "",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "最多返回的节点数量（1–50，默认 20）。",
                        "default": 20,
                        "minimum": 1,
                        "maximum": 50,
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_fast_node",
            "description": (
                "读取指定节点在截点之前的快层状态：活跃非日历预期（标清来源日期、持有者与已替代旧值警示）、"
                "当前活跃叙事主线（含反证条件与观测哨兵）、最新 5 条预期变化时间线，"
                "以及顺慢层图谱直连的一二跳关联机制与关联概念清单，便于下一步顺藤摸瓜。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "node_name": {
                        "type": "string",
                        "description": "节点规范名（如 '甲骨文'、'CoreWeave'、'HBM与存储芯片'），也支持常见英文别名或节点 ID。",
                    },
                },
                "required": ["node_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_slow_node",
            "description": (
                "读取慢层概念或传导机制的 Markdown 结构定义、核心传导逻辑与生效边界摘要，"
                "并返回该节点直接相连的概念与机制清单（用于展开二阶受影响标的）。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "node_name": {
                        "type": "string",
                        "description": "慢层概念名或机制名（如 '供应商融资的信用风险传递'、'数据中心'、'甲骨文'）。",
                    },
                    "max_chars": {
                        "type": "integer",
                        "description": "返回正文摘要的最大字符数（默认 4000）。",
                        "default": 4000,
                        "minimum": 200,
                        "maximum": 12000,
                    },
                },
                "required": ["node_name"],
            },
        },
    },
]

# 仅在未指定 cutoff_ts 的独立调试调用中使用的兜底上界
_UNBOUNDED_CUTOFF_TS = "2099-12-31T23:59:59+08:00"


def _normalize_node_type_filter(node_type: str) -> str:
    s = (node_type or "").strip().lower()
    if s in ("", "all", "全部"):
        return ""
    if s in ("concept", "concepts", "概念", "对象", "entity"):
        return "concept"
    if s in ("mechanism", "mechanisms", "机制", "关系", "relation"):
        return "mechanism"
    return s


def _build_alias_lookup(compiler: GraphContextCompiler) -> Tuple[Dict[str, List[Tuple[str, float, str]]], List[Tuple[str, str, List[Tuple[str, float]]]]]:
    """构建轻量别名反查表：
    - exact_map: alias_lower -> [(node_id, weight, original_alias)]
    - alias_entries: [(alias_lower, original_alias, [(node_id, weight)])]
    """
    exact_map: Dict[str, List[Tuple[str, float, str]]] = {}
    entries: List[Tuple[str, str, List[Tuple[str, float]]]] = []
    for aliases, targets, _ in ALIAS_RULES:
        resolved: List[Tuple[str, float]] = []
        for tname, w in targets:
            tid = compiler.name_to_id.get(tname) or compiler.stem_to_id.get(tname.replace("/", "／"))
            if tid:
                resolved.append((tid, w))
        if not resolved:
            continue
        for al in aliases:
            al_low = al.strip().lower()
            if not al_low:
                continue
            entries.append((al_low, al, resolved))
            bucket = exact_map.setdefault(al_low, [])
            for tid, w in resolved:
                bucket.append((tid, w, al))
    return exact_map, entries


_ALIAS_CACHE: Dict[int, Tuple[Dict[str, List[Tuple[str, float, str]]], List[Tuple[str, str, List[Tuple[str, float]]]]]] = {}


def _get_alias_lookup(compiler: GraphContextCompiler) -> Tuple[Dict[str, List[Tuple[str, float, str]]], List[Tuple[str, str, List[Tuple[str, float]]]]]:
    key = id(compiler)
    cached = _ALIAS_CACHE.get(key)
    if cached is None:
        cached = _build_alias_lookup(compiler)
        _ALIAS_CACHE[key] = cached
    return cached


def _resolve_node(
    compiler: GraphContextCompiler,
    node_name: str,
    cutoff_date: str = "",
) -> Tuple[Optional[SlowNode], str]:
    """将用户输入（规范中文名 / 英文名 / 节点ID / 文件stem / 常见别名）解析为 SlowNode。

    返回 `(node_or_None, resolved_note)`；若目标节点在 cutoff_date 尚未生效则返回 None。
    """
    raw = (node_name or "").strip()
    if not raw:
        return None, ""

    def _ok(nid: Optional[str], note: str) -> Tuple[Optional[SlowNode], str]:
        if not nid or nid not in compiler.nodes:
            return None, ""
        node = compiler.nodes[nid]
        if cutoff_date and not node.is_available_at(cutoff_date):
            return None, ""
        return node, note

    # 1) 精确 ID / 规范名 / file_stem
    if raw in compiler.nodes:
        return _ok(raw, "id")
    if raw in compiler.name_to_id:
        return _ok(compiler.name_to_id[raw], "exact_name")
    stem_try = raw.replace("/", "／")
    if stem_try in compiler.stem_to_id:
        return _ok(compiler.stem_to_id[stem_try], "file_stem")

    # 2) 大小写不敏感匹配规范名 / ID / stem
    raw_low = raw.lower()
    for nid, node in compiler.nodes.items():
        if cutoff_date and not node.is_available_at(cutoff_date):
            continue
        if node.name.lower() == raw_low or nid.lower() == raw_low or node.file_stem.lower() == raw_low:
            return node, "case_insensitive_name"

    # 3) 精确别名词典（如 "Oracle" -> "甲骨文", "NVDA" -> "NVIDIA", "MU" -> "Micron"）
    exact_map, _ = _get_alias_lookup(compiler)
    hits = exact_map.get(raw_low)
    if hits:
        best = sorted(hits, key=lambda x: -x[1])
        for tid, _, orig_al in best:
            node, note = _ok(tid, f"alias:{orig_al}")
            if node is not None:
                return node, note

    # 4) 唯一前缀/子串匹配规范名（避免歧义：仅当最短规范名唯一高把握命中）
    sub_cands: List[Tuple[int, SlowNode]] = []
    for node in compiler.nodes.values():
        if cutoff_date and not node.is_available_at(cutoff_date):
            continue
        if raw_low in node.name.lower():
            sub_cands.append((len(node.name), node))
    if len(sub_cands) == 1:
        return sub_cands[0][1], "unique_substring"

    return None, ""


def _edge_allowed(
    compiler: GraphContextCompiler,
    target_id: str,
    sec_date: str,
    cutoff_date: str,
) -> bool:
    tnode = compiler.nodes.get(target_id)
    if tnode is None:
        return False
    if cutoff_date and not tnode.is_available_at(cutoff_date):
        return False
    if cutoff_date and sec_date and sec_date > cutoff_date:
        return False
    return True


def _rank_direct_neighbors(
    compiler: GraphContextCompiler,
    edges: Sequence[Tuple[str, str, str]],
    exclude_ids: Set[str],
    cutoff_date: str,
) -> List[str]:
    """按边类型优先级去重排序直接相连节点，返回节点 ID 列表。"""
    edge_prio = {
        "explicit_node": 0,
        "parent": 1,
        "parent_mech": 1,
        "child": 2,
        "child_mech": 2,
        "related_mech": 2,
        "body_link": 3,
    }
    best_rank: Dict[str, int] = {}
    for tid, ekind, sdate in edges:
        if tid in exclude_ids:
            continue
        if not _edge_allowed(compiler, tid, sdate, cutoff_date):
            continue
        rk = edge_prio.get(ekind, 9)
        prev = best_rank.get(tid)
        if prev is None or rk < prev:
            best_rank[tid] = rk

    ordered = sorted(
        best_rank.items(),
        key=lambda kv: (
            kv[1],
            0 if compiler.nodes[kv[0]].category in ACTIONABLE_CATEGORIES else 1,
            compiler.nodes[kv[0]].name,
        ),
    )
    return [nid for nid, _ in ordered]


def _serialize_expectation_item(exp: Dict[str, Any]) -> Dict[str, Any]:
    """将单条活跃非日历预期转为紧凑、信息无损的结构化字典（清晰标出旧值覆盖警示）。"""
    etype = exp.get("type") or "预期"
    if etype == "共识与目标":
        val = (exp.get("expected") or "").strip()
    elif etype == "市场隐含":
        venue = (exp.get("market_venue") or "").strip()
        body = (exp.get("priced_in") or exp.get("expected") or "").strip()
        val = f"[{venue}] {body}" if venue else body
    elif etype == "情景阈值":
        cond = (exp.get("condition") or "").strip()
        imp = (exp.get("expected_impact") or "").strip()
        val = f"若 {cond} → {imp}" if cond else imp
    elif etype == "催化窗口":
        wdate = (exp.get("window_date") or "").strip()
        desc = (exp.get("event_desc") or exp.get("metric") or "").strip()
        focus = (exp.get("key_focus") or "").strip()
        val = (f"[{wdate}] " if wdate else "") + desc + (f"｜关注：{focus}" if focus else "")
    else:
        val = (exp.get("expected") or exp.get("priced_in") or exp.get("event_desc") or "").strip()

    warning = ""
    rev = (exp.get("revision_note") or "").strip()
    prior = exp.get("_superseded_prior")
    if rev:
        warning = f"已替代旧值：{rev}"
    elif isinstance(prior, dict):
        p_st = prior.get("status") or "历史失效"
        p_dt = _normalize_date_str(prior.get("source_date") or prior.get("as_of"))
        p_val = _trim_sentence(
            str(prior.get("expected") or prior.get("priced_in") or prior.get("metric") or ""),
            80,
        )
        warning = f"已替代旧值[{p_st}/{p_dt}]：{p_val}（严禁引用旧值）"

    out: Dict[str, Any] = {
        "exp_id": exp.get("exp_id") or "",
        "type": etype,
        "status": exp.get("status") or "活跃",
        "source_date": _normalize_date_str(exp.get("source_date") or exp.get("as_of")),
        "as_of": _normalize_date_str(exp.get("as_of")),
        "metric": (exp.get("metric") or exp.get("event_desc") or "").strip(),
        "horizon": (exp.get("horizon") or exp.get("window_date") or "").strip(),
        "value": val,
        "holder": (exp.get("holder") or "").strip(),
    }
    div = (exp.get("divergence") or "").strip()
    if div:
        out["divergence"] = div
    if warning:
        out["superseded_old_value_warning"] = warning
    art = ((exp.get("source") or {}).get("article_id") or "").strip()
    if art:
        out["source_article_id"] = art
    return out


def list_graph_nodes(
    keyword: str = "",
    node_type: str = "",
    limit: int = 20,
    cutoff_ts: Optional[str] = None,
    snapshot_dir: str = "",
) -> Dict[str, Any]:
    """支持中英文别名模糊检索慢层图谱节点，并标注各节点在快层是否拥有活跃预期。"""
    compiler = get_default_compiler()
    fast_store = compiler._get_fast_store(snapshot_dir or "")
    fast_store.maybe_refresh()

    if cutoff_ts:
        cutoff_dt, cutoff_date = parse_cutoff_ts(cutoff_ts)
        enforced_date = cutoff_date
    else:
        cutoff_dt, cutoff_date = parse_cutoff_ts(_UNBOUNDED_CUTOFF_TS)
        enforced_date = ""

    kind_filter = _normalize_node_type_filter(node_type)
    lim = max(1, min(int(limit or 20), 50))
    kw_raw = (keyword or "").strip()
    kw_low = kw_raw.lower()
    tokens = [t for t in re.split(r"[\s,，、/|]+", kw_low) if t]

    exact_map, alias_entries = _get_alias_lookup(compiler)

    # 预计算符合条件（类型 & 截点）的候选慢层节点
    eligible_nodes: List[SlowNode] = []
    for node in compiler.nodes.values():
        if enforced_date and not node.is_available_at(enforced_date):
            continue
        if kind_filter and node.kind != kind_filter:
            continue
        eligible_nodes.append(node)

    # 若关键词为空：按快层活跃预期数、主线数、优先级列出节点
    if not kw_raw:
        ranked_empty: List[Tuple[int, int, int, int, str, SlowNode]] = []
        prio_map = {"P0": 0, "P1": 1, "P2": 2}
        for node in eligible_nodes:
            act_e, _ = fast_store.get_expectations(node.file_stem, cutoff_date, cutoff_dt=cutoff_dt)
            claims = fast_store.get_claims(node.file_stem, cutoff_dt, cutoff_date)
            evs = fast_store.get_node_events(node.file_stem, cutoff_dt, cutoff_date)
            ranked_empty.append((
                -len(act_e),
                -len(claims),
                -len(evs),
                prio_map.get(node.priority, 5),
                node.name,
                node,
            ))
        ranked_empty.sort(key=lambda x: x[:5])
        items_out = []
        for neg_e, neg_c, neg_ev, _, _, node in ranked_empty[:lim]:
            items_out.append({
                "id": node.id,
                "name": node.name,
                "node_type": node.kind,
                "category": node.category,
                "scope": _trim_sentence(node.scope, 100),
                "has_active_expectations": (-neg_e) > 0,
                "active_expectations_count": -neg_e,
                "has_active_claims": (-neg_c) > 0,
                "active_claims_count": -neg_c,
                "recent_events_count": -neg_ev,
                "match_reason": "browse_top_active",
            })
        return {
            "keyword": "",
            "node_type": kind_filter,
            "cutoff_ts": cutoff_ts or "",
            "total_matches": len(eligible_nodes),
            "returned": len(items_out),
            "nodes": items_out,
        }

    # 有关键词：多信号打分（精确名 > 精确别名 > 名称子串 > 别名模糊 > scope > 正文词频 + 强命中下位节点轻度展开）
    scores: Dict[str, float] = {}
    reasons: Dict[str, str] = {}
    strong_seed_ids: Set[str] = set()

    def _boost(nid: str, pts: float, reason: str) -> None:
        if nid not in compiler.nodes:
            return
        node = compiler.nodes[nid]
        if enforced_date and not node.is_available_at(enforced_date):
            return
        if kind_filter and node.kind != kind_filter:
            return
        prev = scores.get(nid, 0.0)
        scores[nid] = prev + pts
        if nid not in reasons or pts >= 60.0:
            reasons[nid] = reason

    # 1) 别名精确匹配与模糊匹配
    for q_tok in ([kw_low] + [t for t in tokens if t != kw_low]):
        if q_tok in exact_map:
            for tid, w, orig_al in exact_map[q_tok]:
                pts = (105.0 if q_tok == kw_low else 70.0) * (w / 6.0)
                _boost(tid, pts, f"alias:{orig_al}")
                if q_tok == kw_low and w >= 5.0:
                    strong_seed_ids.add(tid)

        if len(q_tok) >= 2:
            for al_low, orig_al, targets in alias_entries:
                if al_low == q_tok:
                    continue
                if (q_tok in al_low and len(q_tok) >= 3) or (al_low in q_tok and len(al_low) >= 3):
                    for tid, w in targets:
                        _boost(tid, 55.0 * (w / 6.0), f"alias_fuzzy:{orig_al}")

    # 2) 全量候选慢层节点的名称 / ID / scope / category / 截点前正文检索
    use_word_boundary = _is_ascii_word(kw_raw) and len(kw_raw) <= 4
    body_pat = (
        re.compile(rf"(?<![A-Za-z0-9]){re.escape(kw_raw)}(?![A-Za-z0-9])", re.IGNORECASE)
        if use_word_boundary
        else re.compile(re.escape(kw_raw), re.IGNORECASE)
    )
    tok_pats = [
        re.compile(rf"(?<![A-Za-z0-9]){re.escape(t)}(?![A-Za-z0-9])", re.IGNORECASE)
        if (_is_ascii_word(t) and len(t) <= 4)
        else re.compile(re.escape(t), re.IGNORECASE)
        for t in tokens
    ]

    for node in eligible_nodes:
        nid = node.id
        nlow = node.name.lower()
        if nlow == kw_low or nid.lower() == kw_low:
            _boost(nid, 120.0, "exact_name")
            strong_seed_ids.add(nid)
        elif kw_low in nlow or (len(nlow) >= 2 and nlow in kw_low):
            _boost(nid, 82.0, "name_substring")
            if kw_low in nlow:
                strong_seed_ids.add(nid)
        elif len(tokens) > 1 and all(t in nlow for t in tokens):
            _boost(nid, 76.0, "name_all_tokens")

        if node.scope and body_pat.search(node.scope):
            _boost(nid, 48.0, "scope_match")
        elif node.category and kw_low == node.category.lower():
            _boost(nid, 26.0, "category_match")

        # 仅在截点允许的慢层正文段落中检索（杜绝事后修订段落泄漏）
        kept_body_parts = [
            sec.text
            for sec in node.sections
            if not (enforced_date and sec.section_date and sec.section_date > enforced_date)
        ]
        if kept_body_parts:
            body_joined = "\n".join(kept_body_parts)
            hits_n = len(body_pat.findall(body_joined))
            if hits_n > 0:
                _boost(nid, 18.0 + min(24.0, 2.5 * hits_n), f"body_match:{hits_n}")
            elif len(tok_pats) > 1:
                tok_hit = sum(1 for tp in tok_pats if tp.search(body_joined))
                if tok_hit == len(tok_pats):
                    _boost(nid, 24.0, "body_all_tokens")

    # 3) 对强命中的类目节点轻度纳入其直接下位标的（例如 HBM -> HBM与存储芯片 -> 长鑫存储/Micron 等）
    for sid in strong_seed_ids:
        snode = compiler.nodes.get(sid)
        if snode is None:
            continue
        for cid in snode.child_ids:
            _boost(cid, 22.0, f"child_of:{snode.name}")

    # 排序并补充快层活跃预期标注
    scored_items: List[Tuple[float, int, str, SlowNode, int, int, int]] = []
    for nid, sc in scores.items():
        node = compiler.nodes[nid]
        act_e, _ = fast_store.get_expectations(node.file_stem, cutoff_date, cutoff_dt=cutoff_dt)
        claims = fast_store.get_claims(node.file_stem, cutoff_dt, cutoff_date)
        evs = fast_store.get_node_events(node.file_stem, cutoff_dt, cutoff_date)
        # 若快层有活跃预期给予极轻微平局加分（不影响主相关性排序）
        tie_bonus = 2.0 if act_e else (0.8 if claims else 0.0)
        scored_items.append((sc + tie_bonus, len(act_e), node.name, node, len(act_e), len(claims), len(evs)))

    scored_items.sort(key=lambda x: (-x[0], -x[1], x[2]))

    out_nodes: List[Dict[str, Any]] = []
    for _, _, _, node, exp_n, claim_n, ev_n in scored_items[:lim]:
        out_nodes.append({
            "id": node.id,
            "name": node.name,
            "node_type": node.kind,
            "category": node.category,
            "scope": _trim_sentence(node.scope, 100),
            "has_active_expectations": exp_n > 0,
            "active_expectations_count": exp_n,
            "has_active_claims": claim_n > 0,
            "active_claims_count": claim_n,
            "recent_events_count": ev_n,
            "match_reason": reasons.get(node.id, "match"),
        })

    return {
        "keyword": kw_raw,
        "node_type": kind_filter,
        "cutoff_ts": cutoff_ts or "",
        "total_matches": len(scored_items),
        "returned": len(out_nodes),
        "nodes": out_nodes,
    }


def read_fast_node(
    node_name: str,
    cutoff_ts: str,
    snapshot_dir: str = "",
) -> Dict[str, Any]:
    """返回指定节点严格早于 cutoff_ts 的活跃非日历预期、活跃主线、最新 5 条时间线及一二跳图谱邻居。"""
    compiler = get_default_compiler()
    cutoff_dt, cutoff_date = parse_cutoff_ts(cutoff_ts)
    fast_store = compiler._get_fast_store(snapshot_dir or "")
    fast_store.maybe_refresh()

    node, resolved_via = _resolve_node(compiler, node_name, cutoff_date=cutoff_date)
    if node is None:
        sugg = list_graph_nodes(keyword=node_name, limit=5, cutoff_ts=cutoff_ts, snapshot_dir=snapshot_dir)
        return {
            "found": False,
            "node_name": node_name,
            "cutoff_ts": cutoff_ts,
            "error": f"截至 {cutoff_ts} 未找到可用节点 '{node_name}'（可能名称不匹配或节点在截点时尚未建立）。",
            "suggestions": [n["name"] for n in sugg.get("nodes", [])],
        }

    # 1) 严格 < cutoff_ts 活跃非日历预期与已失效旧预期警示
    active_exps, expired_exps = fast_store.get_expectations(
        node.file_stem, cutoff_date, cutoff_dt=cutoff_dt
    )
    active_exp_out = [_serialize_expectation_item(e) for e in active_exps]
    expired_exp_out = [
        {
            "exp_id": e.get("exp_id") or "",
            "status": e.get("status") or "历史失效",
            "source_date": _normalize_date_str(e.get("source_date") or e.get("as_of")),
            "metric": (e.get("metric") or e.get("event_desc") or "").strip(),
            "warning": (
                f"已由新值替代（{e.get('superseded_by') or e.get('revision_note')}），严禁引用旧值"
                if (e.get("superseded_by") or e.get("revision_note"))
                else "已失效/已由新值替代，严禁作为当前预期引用"
            ),
        }
        for e in expired_exps
    ]

    # 2) 当前活跃叙事主线（含反证条件与观测哨兵）
    claims = fast_store.get_claims(node.file_stem, cutoff_dt, cutoff_date)
    claims_out: List[Dict[str, Any]] = []
    for cl in claims:
        ws = cl.get("watch_signals")
        ws_list = ws if isinstance(ws, list) else ([str(ws)] if ws else [])
        claims_out.append({
            "claim_id": cl.get("claim_id") or "",
            "status": cl.get("status") or "",
            "as_of": _normalize_date_str(cl.get("as_of")),
            "thesis": (cl.get("thesis") or "").strip(),
            "key_anchor": (cl.get("key_anchor") or "").strip(),
            "falsifier": (cl.get("falsifier") or "").strip(),
            "watch_signals": ws_list,
        })

    # 3) 最新 5 条预期变化时间线（严格 < cutoff_ts，已脱敏 post-cutoff after）
    events = fast_store.get_node_events(node.file_stem, cutoff_dt, cutoff_date)
    timeline_out: List[Dict[str, Any]] = []
    for ev_dt, rec, shock in events[:5]:
        raw_t = (rec.get("time_bjt") or (shock.get("time_bjt") if shock else "") or "").strip()
        ts_disp = raw_t if raw_t else (_normalize_date_str(rec.get("date")) or ev_dt.strftime("%Y-%m-%d"))
        dev_dir = ((shock or {}).get("deviation") or {}).get("direction") or ""
        title = ((shock or {}).get("title") or rec.get("after_label") or rec.get("shock_id") or "").strip()
        note = (rec.get("node_note") or rec.get("gist") or (shock or {}).get("gist") or "").strip()

        after_info = ""
        after = rec.get("after")
        if isinstance(after, dict):
            after_asof = _normalize_date_str(after.get("as_of"))
            if not after_asof or after_asof <= cutoff_date:
                alabel = (rec.get("after_label") or "").strip()
                aval = after.get("value")
                aunit = (after.get("unit") or "").strip()
                if alabel and aval is not None:
                    after_info = f"{alabel}={aval}{aunit}"
                elif alabel:
                    after_info = alabel

        item = {
            "time": ts_disp,
            "shock_id": rec.get("shock_id") or "",
            "status": rec.get("status") or "偏离",
            "deviation_direction": dev_dir,
            "title": title,
            "detail": _trim_sentence(note, 220),
        }
        if after_info:
            item["after"] = after_info
        timeline_out.append(item)

    # 4) 顺慢层图谱直连的一二跳关联机制与概念（严格按 cutoff_date 过滤，便于下一步顺藤摸瓜）
    nid = node.id
    if node.kind == "concept":
        hop1_mech_ids = _rank_direct_neighbors(
            compiler, compiler.concept_to_mechs.get(nid, []), {nid}, cutoff_date
        )
        hop1_concept_ids = _rank_direct_neighbors(
            compiler, compiler.concept_to_concepts.get(nid, []), {nid}, cutoff_date
        )

        # 二跳机制：经父概念（如 甲骨文 -> 云服务与超大规模云厂商 -> 供应商融资的信用风险传递）
        # 及经一跳机制的 related_mech / parent_mech / child_mech
        hop2_mech_edges: List[Tuple[str, str, str]] = []
        for pid in node.parent_ids:
            if pid in compiler.concept_ids and compiler.nodes[pid].is_available_at(cutoff_date):
                hop2_mech_edges.extend(compiler.concept_to_mechs.get(pid, []))
        for mid in hop1_mech_ids[:6]:
            hop2_mech_edges.extend(compiler.mech_to_mechs.get(mid, []))
        hop2_mech_ids = _rank_direct_neighbors(
            compiler, hop2_mech_edges, {nid} | set(hop1_mech_ids), cutoff_date
        )

        # 二跳概念：复用编译器 expand_graph 排序 + 补足经一二跳机制直连的概念
        _, exp_second_ids, _ = compiler.expand_graph(
            primary_ids=[nid],
            primary_scores={nid: 6.0},
            direct_mech_ids=[],
            event_text="",
            cutoff_dt=cutoff_dt,
            cutoff_date=cutoff_date,
            fast_store=fast_store,
            slow_only=False,
            max_mechanisms=6,
            max_second_order_nodes=12,
        )
        hop2_concept_ids: List[str] = []
        seen_c2: Set[str] = {nid} | set(hop1_concept_ids)
        for cid in exp_second_ids:
            if cid not in seen_c2:
                seen_c2.add(cid)
                hop2_concept_ids.append(cid)
        # 补充来自父节点下同级兄弟及核心联动机制的显式/直连概念
        extra_c2_edges: List[Tuple[str, str, str]] = []
        for mid in (hop1_mech_ids[:4] + hop2_mech_ids[:4]):
            extra_c2_edges.extend(compiler.mech_to_concepts.get(mid, []))
        for cid in _rank_direct_neighbors(compiler, extra_c2_edges, seen_c2, cutoff_date):
            if len(hop2_concept_ids) >= 12:
                break
            seen_c2.add(cid)
            hop2_concept_ids.append(cid)
    else:
        # 机制节点：直连概念与关联机制为 1 跳，再向外展开为 2 跳
        hop1_concept_ids = _rank_direct_neighbors(
            compiler, compiler.mech_to_concepts.get(nid, []), {nid}, cutoff_date
        )
        hop1_mech_ids = _rank_direct_neighbors(
            compiler, compiler.mech_to_mechs.get(nid, []), {nid}, cutoff_date
        )
        hop2_mech_edges = []
        for mid in hop1_mech_ids[:6]:
            hop2_mech_edges.extend(compiler.mech_to_mechs.get(mid, []))
        hop2_mech_ids = _rank_direct_neighbors(
            compiler, hop2_mech_edges, {nid} | set(hop1_mech_ids), cutoff_date
        )
        hop2_concept_edges: List[Tuple[str, str, str]] = []
        for cid in hop1_concept_ids[:8]:
            for child_id in compiler.nodes[cid].child_ids:
                hop2_concept_edges.append((child_id, "child", ""))
        for mid in hop1_mech_ids[:4]:
            hop2_concept_edges.extend(compiler.mech_to_concepts.get(mid, []))
        hop2_concept_ids = _rank_direct_neighbors(
            compiler, hop2_concept_edges, {nid} | set(hop1_concept_ids), cutoff_date
        )

    # 标注邻居中哪些在快层拥有活跃预期，提示模型优先追查
    neighbor_ids = (
        hop1_mech_ids[:8] + hop2_mech_ids[:8] + hop1_concept_ids[:10] + hop2_concept_ids[:12]
    )
    neighbors_with_exp: List[str] = []
    seen_ne: Set[str] = set()
    for nb_id in neighbor_ids:
        nb = compiler.nodes[nb_id]
        if nb.name in seen_ne:
            continue
        act_nb, _ = fast_store.get_expectations(nb.file_stem, cutoff_date, cutoff_dt=cutoff_dt)
        if act_nb:
            seen_ne.add(nb.name)
            neighbors_with_exp.append(nb.name)

    res: Dict[str, Any] = {
        "found": True,
        "id": node.id,
        "name": node.name,
        "node_type": node.kind,
        "category": node.category,
        "cutoff_ts": cutoff_ts,
        "active_expectations": active_exp_out,
        "expired_expectations_warnings": expired_exp_out,
        "active_claims": claims_out,
        "recent_timeline": timeline_out,
        "total_events_before_cutoff": len(events),
        "graph_neighbors": {
            "hop1_mechanisms": [compiler.nodes[x].name for x in hop1_mech_ids[:8]],
            "hop2_mechanisms": [compiler.nodes[x].name for x in hop2_mech_ids[:8]],
            "hop1_concepts": [compiler.nodes[x].name for x in hop1_concept_ids[:10]],
            "hop2_concepts": [compiler.nodes[x].name for x in hop2_concept_ids[:12]],
            "neighbors_with_active_expectations": neighbors_with_exp[:12],
        },
    }
    if resolved_via and resolved_via != "exact_name":
        res["resolved_from"] = node_name
        res["resolved_via"] = resolved_via
    return res


def read_slow_node(
    node_name: str,
    max_chars: int = 4000,
    cutoff_ts: Optional[str] = None,
) -> Dict[str, Any]:
    """返回慢层概念或机制的 Markdown 正文摘要及它直接相连的概念/机制清单。"""
    compiler = get_default_compiler()
    cutoff_date = ""
    if cutoff_ts:
        _, cutoff_date = parse_cutoff_ts(cutoff_ts)

    node, resolved_via = _resolve_node(compiler, node_name, cutoff_date=cutoff_date)
    if node is None:
        sugg = list_graph_nodes(keyword=node_name, limit=5, cutoff_ts=cutoff_ts)
        return {
            "found": False,
            "node_name": node_name,
            "cutoff_ts": cutoff_ts or "",
            "error": f"未找到可用慢层节点 '{node_name}'。",
            "suggestions": [n["name"] for n in sugg.get("nodes", [])],
        }

    budget = max(200, min(int(max_chars or 4000), 12000))
    summary = node.get_markdown_body(cutoff_date=cutoff_date, max_chars=budget)

    nid = node.id
    if node.kind == "concept":
        conn_concepts_ids = _rank_direct_neighbors(
            compiler, compiler.concept_to_concepts.get(nid, []), {nid}, cutoff_date
        )
        conn_mechs_ids = _rank_direct_neighbors(
            compiler, compiler.concept_to_mechs.get(nid, []), {nid}, cutoff_date
        )
    else:
        conn_concepts_ids = _rank_direct_neighbors(
            compiler, compiler.mech_to_concepts.get(nid, []), {nid}, cutoff_date
        )
        conn_mechs_ids = _rank_direct_neighbors(
            compiler, compiler.mech_to_mechs.get(nid, []), {nid}, cutoff_date
        )

    parent_names = [
        compiler.nodes[pid].name
        for pid in node.parent_ids
        if pid in compiler.nodes and (not cutoff_date or compiler.nodes[pid].is_available_at(cutoff_date))
    ]
    child_names = [
        compiler.nodes[cid].name
        for cid in node.child_ids
        if cid in compiler.nodes and (not cutoff_date or compiler.nodes[cid].is_available_at(cutoff_date))
    ]

    res: Dict[str, Any] = {
        "found": True,
        "id": node.id,
        "name": node.name,
        "node_type": node.kind,
        "category": node.category,
        "evidence_as_of": node.evidence_as_of,
        "cutoff_ts": cutoff_ts or "",
        "markdown_summary": summary,
        "chars": len(summary),
        "parent_nodes": parent_names,
        "child_nodes": child_names,
        "connected_concepts": [compiler.nodes[x].name for x in conn_concepts_ids],
        "connected_mechanisms": [compiler.nodes[x].name for x in conn_mechs_ids],
    }
    if resolved_via and resolved_via != "exact_name":
        res["resolved_from"] = node_name
        res["resolved_via"] = resolved_via
    return res


def dispatch_graph_tool(
    name: str,
    arguments: Any,
    cutoff_ts: str,
    snapshot_dir: str = "",
) -> str:
    """DeepSeek Function Calling 统一只读工具分发器（强制注入权威 cutoff_ts，返回 JSON 字符串）。"""
    # 兼容 OpenAI/DeepSeek 返回的 JSON 字符串或已解析 dict
    if arguments is None:
        args: Dict[str, Any] = {}
    elif isinstance(arguments, str):
        raw_s = arguments.strip()
        if not raw_s:
            args = {}
        else:
            try:
                parsed = json.loads(raw_s)
                if not isinstance(parsed, dict):
                    return json.dumps(
                        {"error": f"工具参数必须为 JSON 对象，收到：{type(parsed).__name__}"},
                        ensure_ascii=False,
                    )
                args = parsed
            except json.JSONDecodeError as exc:
                return json.dumps(
                    {"error": f"工具参数 JSON 解析失败：{exc}"},
                    ensure_ascii=False,
                )
    elif isinstance(arguments, dict):
        args = dict(arguments)
    else:
        return json.dumps(
            {"error": f"不支持的参数类型：{type(arguments).__name__}"},
            ensure_ascii=False,
        )

    # 安全红线：剥离模型可能擅自注入的 cutoff_ts / snapshot_dir，一律以调用方权威参数为准
    args.pop("cutoff_ts", None)
    args.pop("snapshot_dir", None)

    tool_name = (name or "").strip()
    try:
        if tool_name == "list_graph_nodes":
            result = list_graph_nodes(
                keyword=str(args.get("keyword") or ""),
                node_type=str(args.get("node_type") or ""),
                limit=int(args.get("limit") or 20),
                cutoff_ts=cutoff_ts,
                snapshot_dir=snapshot_dir,
            )
        elif tool_name == "read_fast_node":
            node_name = str(args.get("node_name") or "").strip()
            if not node_name:
                result = {"found": False, "error": "缺少必填参数 node_name"}
            else:
                result = read_fast_node(
                    node_name=node_name,
                    cutoff_ts=cutoff_ts,
                    snapshot_dir=snapshot_dir,
                )
        elif tool_name == "read_slow_node":
            node_name = str(args.get("node_name") or "").strip()
            if not node_name:
                result = {"found": False, "error": "缺少必填参数 node_name"}
            else:
                result = read_slow_node(
                    node_name=node_name,
                    max_chars=int(args.get("max_chars") or 4000),
                    cutoff_ts=cutoff_ts,
                )
        else:
            result = {
                "error": f"未知只读图谱工具：'{tool_name}'",
                "available_tools": ["list_graph_nodes", "read_fast_node", "read_slow_node"],
            }
    except Exception as exc:  # noqa: BLE001
        result = {"error": f"执行工具 '{tool_name}' 失败：{exc}"}

    return json.dumps(result, ensure_ascii=False)
