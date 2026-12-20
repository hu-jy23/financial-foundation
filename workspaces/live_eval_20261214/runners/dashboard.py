"""实时单文件 HTML 评测看板生成器（零外部 CDN 依赖 · G1/G2/G3/G4/G5 统一口径）。

读取：
- `store/events/*.json`
- `store/races/*.json`
- `store/quotes/*.json`（可选；支持尚未回填或部分回填状态）

生成：
- `store/dashboard.html`（纯内联 CSS + 原生 JS，离线直接浏览器双击打开）

展示内容：
1. 顶部汇总卡片：已捕获事件数、总完成赛跑数、各模式
   `G1 (裸LLM) / G2 (同源RAG) / G3 (双层图谱) / G4 (DeepResearch) / G5 (图谱 + DeepResearch)`
   平均响应延迟与平均自主查图/检索轮数（`tool_calls`）、JSON 合规率、DS 路线 1 回退计数，
   以及基于 `t_done + 1m Open` 的 `+30m / +2h / +1d` 平均策略收益率与方向胜率；
2. `Model × Mode` 二维对比矩阵表（含每格自主工具轮数、DS 路线 1 回退标记与各模式均值汇总行）；
3. 逐事件可展开详情面板：并排对比同一事件下各选手的 `t_done`、延迟、`tool_calls`（自主查图/检索轮数）、
   DS 路线 1 回退标记、`surprise_verdict`、一/二阶受影响标的清单与对应收益率。
"""
from __future__ import annotations

import argparse
import html
import json
import os
import pathlib
import sys
import threading
from typing import Any, Dict, List, Optional, Tuple, Union

_LIVE_EVAL_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(_LIVE_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_LIVE_EVAL_ROOT))

import schemas  # noqa: E402

CANONICAL_MODELS: Tuple[str, ...] = ("deepseek", "hydrogen", "codex_6luna", "codex_63astra")
CANONICAL_MODES: Tuple[str, ...] = ("G1", "G2", "G3", "G4", "G5")
HORIZONS: Tuple[str, ...] = ("30m", "2h", "12h", "1d", "2d", "3d")

MODEL_LABELS: Dict[str, str] = {
    "deepseek": "DeepSeek",
    "hydrogen": "Hydrogen (agy)",
    "codex_6luna": "Codex 6-Luna",
    "codex_63astra": "Codex 6.3-Astra",
}

MODE_LABELS: Dict[str, str] = {
    "G1": "G1 (裸LLM)",
    "G2": "G2 (同源RAG)",
    "G3": "G3 (双层图谱)",
    "G4": "G4 (DeepResearch)",
    "G5": "G5 (图谱 + DeepResearch)",
}

MODE_SHORT_DESC: Dict[str, str] = {
    "G1": "裸LLM",
    "G2": "同源RAG",
    "G3": "双层图谱",
    "G4": "DeepResearch",
    "G5": "图谱 + DeepResearch",
}

# 默认不参跑的格子（用于矩阵明确标注）
EXCLUDED_CELLS = {("codex_63astra", "G4"), ("codex_63astra", "G5")}


def _is_ds_fallback_r1(run: Dict[str, Any]) -> bool:
    """判断单条运行是否触发了 DeepSeek 路线 1 回退兜底。"""
    return str(run.get("effort") or "").strip().lower() == "chat_fc_fallback_r1"


def _safe_read_json(path: pathlib.Path) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _to_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
        return f if (f == f and abs(f) != float("inf")) else None
    except (TypeError, ValueError):
        return None


def _first_float(d: Dict[str, Any], keys: Tuple[str, ...]) -> Optional[float]:
    """按候选 key 顺序返回第一个合法浮点数（保留 0.0，避免 `or` 短路吞掉零值）。"""
    for k in keys:
        if k in d:
            v = _to_float(d.get(k))
            if v is not None:
                return v
    return None


def _direction_sign(direction: str) -> int:
    d = (direction or "").strip().lower()
    if d in ("bullish", "long", "up", "positive", "看多", "利好"):
        return 1
    if d in ("bearish", "short", "down", "negative", "看空", "利空"):
        return -1
    return 0


def _extract_horizon_metric(item, horizon, direction):
    value, hit = _read_horizon_metric(item, horizon, direction)
    if value is None or value == 0 or not _direction_sign(direction):
        return value, None
    for key in ("horizons", "returns", "windows"):
        container = item.get(key) or {}
        if isinstance(container, dict):
            row = container.get(horizon, container.get("+" + horizon))
            if isinstance(row, dict) and "hit" in row and row["hit"] is None:
                return value, None
    if item.get("hit_" + horizon, False) is None:
        return value, None
    return value, hit


def _read_horizon_metric(
    item: Dict[str, Any],
    horizon: str,
    direction: str,
) -> Tuple[Optional[float], Optional[bool]]:
    """从单条行情回填记录中提取某窗口（30m/2h/1d）的策略收益率（小数）与方向胜负。"""
    sign = _direction_sign(direction)

    # 1) 优先读取显式策略/带方向收益率
    for key in (
        f"strategy_ret_{horizon}",
        f"signed_ret_{horizon}",
        f"strat_ret_{horizon}",
        f"pnl_{horizon}",
    ):
        v = _to_float(item.get(key))
        if v is not None:
            hit = item.get(f"hit_{horizon}", item.get(f"win_{horizon}", item.get(f"correct_{horizon}")))
            return v, (bool(hit) if isinstance(hit, bool) else (v > 0))

    for pct_key in (f"strategy_ret_{horizon}_pct", f"signed_ret_{horizon}_pct"):
        v = _to_float(item.get(pct_key))
        if v is not None:
            dec = v / 100.0
            hit = item.get(f"hit_{horizon}", item.get(f"win_{horizon}"))
            return dec, (bool(hit) if isinstance(hit, bool) else (dec > 0))

    # 2) 嵌套 horizons / returns / windows 字典
    for container_key in ("horizons", "returns", "windows"):
        cont = item.get(container_key)
        if isinstance(cont, dict):
            sub = cont.get(horizon, cont.get(f"+{horizon}"))
            if isinstance(sub, dict):
                sv = _first_float(sub, ("strategy_ret", "signed_ret", "strategy_return"))
                if sv is not None:
                    h = sub.get("hit", sub.get("win", sub.get("correct")))
                    return sv, (bool(h) if isinstance(h, bool) else (sv > 0))
                rv = _first_float(sub, ("ret", "return", "raw_ret"))
                if rv is not None and sign != 0:
                    sv = rv * sign
                    h = sub.get("hit", sub.get("win", sub.get("correct")))
                    return sv, (bool(h) if isinstance(h, bool) else (sv > 0))
            else:
                rv = _to_float(sub)
                if rv is not None and sign != 0:
                    sv = rv * sign
                    return sv, (sv > 0)

    # 3) 原始收益率字段 × 方向符号
    for raw_key in (f"ret_{horizon}", f"return_{horizon}", f"raw_ret_{horizon}"):
        rv = _to_float(item.get(raw_key))
        if rv is not None and sign != 0:
            sv = rv * sign
            hit = item.get(f"hit_{horizon}", item.get(f"win_{horizon}", item.get(f"correct_{horizon}")))
            return sv, (bool(hit) if isinstance(hit, bool) else (sv > 0))

    for raw_pct_key in (f"ret_{horizon}_pct", f"return_{horizon}_pct"):
        rv = _to_float(item.get(raw_pct_key))
        if rv is not None and sign != 0:
            sv = (rv / 100.0) * sign
            hit = item.get(f"hit_{horizon}", item.get(f"win_{horizon}"))
            return sv, (bool(hit) if isinstance(hit, bool) else (sv > 0))

    return None, None


def _parse_quote_file(quote_data: Dict[str, Any]) -> Dict[str, Any]:
    """兼容多种 market/ 行情回填结构，规范化为按 run_id 索引的资产收益字典。"""
    by_run: Dict[str, Dict[str, Any]] = {}

    def _ensure_run(rid: str) -> Dict[str, Any]:
        if rid not in by_run:
            by_run[rid] = {"by_ticker": {}, "by_asset": {}, "items": [], "summary": {}}
        return by_run[rid]

    def _ingest_asset_item(rid: str, raw_item: Dict[str, Any]) -> None:
        if not rid:
            return
        bucket = _ensure_run(rid)
        direction = str(raw_item.get("direction") or "neutral")
        ticker = str(raw_item.get("ticker") or raw_item.get("symbol") or "").strip().upper()
        hint_ticker = str(raw_item.get("hint_ticker") or "").strip().upper()
        asset = str(raw_item.get("asset") or raw_item.get("name") or "").strip()
        canonical_name = str(raw_item.get("canonical_name") or "").strip()
        entry_price = _first_float(raw_item, ("entry_price", "entry_open", "t_done_open"))
        t_entry = str(
            raw_item.get("entry_ts_iso")
            or raw_item.get("t_entry")
            or raw_item.get("entry_ts")
            or raw_item.get("entry_time")
            or ""
        )
        norm: Dict[str, Any] = {
            "ticker": ticker,
            "asset": asset,
            "direction": direction,
            "entry_price": entry_price,
            "t_entry": t_entry,
            "session_type": str(raw_item.get("session_type") or ""),
            "raw_item": raw_item,
            "metrics": {},
        }
        for hz in HORIZONS:
            sret, hit = _extract_horizon_metric(raw_item, hz, direction)
            if sret is not None:
                norm["metrics"][hz] = {"strategy_ret": sret, "hit": hit}
        bucket["items"].append(norm)
        if ticker:
            bucket["by_ticker"][ticker] = norm
        if hint_ticker and hint_ticker not in bucket["by_ticker"]:
            bucket["by_ticker"][hint_ticker] = norm
        if asset:
            bucket["by_asset"][asset] = norm
        if canonical_name and canonical_name not in bucket["by_asset"]:
            bucket["by_asset"][canonical_name] = norm

    def _ingest_run_summary(rid: str, summ: Any) -> None:
        if not rid or not isinstance(summ, dict):
            return
        bucket = _ensure_run(rid)
        by_win = summ.get("by_window")
        if isinstance(by_win, dict):
            for hz in HORIZONS:
                w = by_win.get(hz)
                if isinstance(w, dict):
                    sret = _first_float(w, ("mean_signed_ret", "strategy_ret"))
                    wrate = _first_float(w, ("hit_rate", "win_rate"))
                    if sret is not None or wrate is not None:
                        bucket["summary"][hz] = {"strategy_ret": sret, "win_rate": wrate}
        for hz in HORIZONS:
            if hz in bucket["summary"]:
                continue
            sret = _first_float(summ, (f"avg_strategy_ret_{hz}", f"strategy_ret_{hz}", f"ret_{hz}"))
            wrate = _first_float(summ, (f"win_rate_{hz}", f"hit_rate_{hz}"))
            if sret is not None or wrate is not None:
                bucket["summary"][hz] = {"strategy_ret": sret, "win_rate": wrate}

    # 结构 A/B：runs 字典或列表
    runs_node = quote_data.get("runs") or quote_data.get("by_run")
    if isinstance(runs_node, dict):
        for rid, rval in runs_node.items():
            if not isinstance(rval, dict):
                continue
            _ensure_run(str(rid))
            items = (
                rval.get("assets")
                or rval.get("calls")
                or rval.get("evaluations")
                or rval.get("items")
                or rval.get("asset_returns")
            )
            if isinstance(items, list):
                for it in items:
                    if isinstance(it, dict):
                        _ingest_asset_item(str(rid), it)
            elif isinstance(items, dict):
                for tk, it in items.items():
                    if isinstance(it, dict):
                        it_copy = dict(it)
                        it_copy.setdefault("ticker", tk)
                        _ingest_asset_item(str(rid), it_copy)
            if not items:
                for k, v in rval.items():
                    if k in ("summary", "run_id", "t_done", "status"):
                        continue
                    if isinstance(v, dict) and any(
                        x in v for x in ("ret_30m", "ret_2h", "ret_1d", "strategy_ret_30m", "entry_price", "horizons")
                    ):
                        v_copy = dict(v)
                        v_copy.setdefault("ticker", k)
                        _ingest_asset_item(str(rid), v_copy)
            _ingest_run_summary(str(rid), rval.get("summary"))
    elif isinstance(runs_node, list):
        for rval in runs_node:
            if not isinstance(rval, dict):
                continue
            rid = str(rval.get("run_id") or "")
            if not rid:
                continue
            items = rval.get("assets") or rval.get("calls") or rval.get("evaluations") or rval.get("items") or []
            if isinstance(items, list):
                for it in items:
                    if isinstance(it, dict):
                        _ingest_asset_item(rid, it)
            _ingest_run_summary(rid, rval.get("summary"))

    # 结构 C：扁平列表
    for list_key in ("evaluations", "calls", "records", "items", "asset_returns", "quotes", "results"):
        lst = quote_data.get(list_key)
        if isinstance(lst, list):
            for it in lst:
                if isinstance(it, dict):
                    rid = str(it.get("run_id") or "")
                    if rid:
                        _ingest_asset_item(rid, it)

    return {"by_run": by_run}


def _match_asset_quote(
    run_quote: Optional[Dict[str, Any]],
    asset_call: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    if not run_quote:
        return None
    ticker = str(asset_call.get("ticker") or "").strip().upper()
    asset = str(asset_call.get("asset") or "").strip()
    if ticker and ticker in run_quote["by_ticker"]:
        return run_quote["by_ticker"][ticker]
    if asset and asset in run_quote["by_asset"]:
        return run_quote["by_asset"][asset]
    return None


def _avg(values: List[float]) -> Optional[float]:
    return (sum(values) / len(values)) if values else None


def _fmt_pct(val: Optional[float], signed: bool = True) -> str:
    if val is None:
        return "待回填"
    sign = "+" if (signed and val > 0) else ""
    return f"{sign}{val * 100:.2f}%"


def _fmt_win(val: Optional[float]) -> str:
    if val is None:
        return "—"
    return f"{val * 100:.0f}%"


def _fmt_sec(val: Optional[float]) -> str:
    if val is None:
        return "—"
    return f"{val:.2f}s"


def _fmt_tools(val: Optional[float]) -> str:
    if val is None:
        return "—"
    return f"{val:.1f}"


def _short_ts(iso_str: str) -> str:
    s = str(iso_str or "")
    if "T" in s:
        date_p, time_p = s.split("T", 1)
        time_core = time_p.split("+")[0].split("Z")[0][:8]
        return f"{date_p[5:]} {time_core}"
    return s[:19]


def collect_dashboard_data(
    store_dir: Optional[Union[str, pathlib.Path]] = None,
) -> Dict[str, Any]:
    """加载 store/events、store/races、store/quotes 并计算全量聚合指标。"""
    sdir = pathlib.Path(store_dir) if store_dir is not None else schemas.STORE_DIR
    events_dir = sdir / "events"
    races_dir = sdir / "races"
    quotes_dir = sdir / "quotes"

    events_by_id: Dict[str, Dict[str, Any]] = {}
    if events_dir.exists():
        for p in sorted(events_dir.glob("*.json")):
            obj = _safe_read_json(p)
            if obj and obj.get("event_id"):
                events_by_id[str(obj["event_id"])] = obj

    races_by_id: Dict[str, Dict[str, Any]] = {}
    if races_dir.exists():
        for p in sorted(races_dir.glob("*.json")):
            obj = _safe_read_json(p)
            if obj and obj.get("event_id"):
                eid = str(obj["event_id"])
                races_by_id[eid] = obj
                if eid not in events_by_id and isinstance(obj.get("event"), dict):
                    events_by_id[eid] = obj["event"]

    quotes_by_id: Dict[str, Dict[str, Any]] = {}
    if quotes_dir.exists():
        for p in sorted(quotes_dir.glob("*.json")):
            obj = _safe_read_json(p)
            if not obj:
                continue
            eid = str(obj.get("event_id") or p.stem)
            quotes_by_id[eid] = _parse_quote_file(obj)

    def _new_bucket() -> Dict[str, Any]:
        return {
            "total": 0,
            "ok": 0,
            "timeout": 0,
            "error": 0,
            "json_valid": 0,
            "fallback_r1_count": 0,
            "latencies": [],
            "tokens": [],
            "tool_calls": [],
            "returns": {hz: [] for hz in HORIZONS},
            "hits": {hz: [] for hz in HORIZONS},
        }

    overall = _new_bucket()
    by_mode: Dict[str, Dict[str, Any]] = {m: _new_bucket() for m in CANONICAL_MODES}
    by_cell: Dict[Tuple[str, str], Dict[str, Any]] = {}
    discovered_models: List[str] = list(CANONICAL_MODELS)

    def _add_to_bucket(
        b: Dict[str, Any],
        run: Dict[str, Any],
        run_returns: Dict[str, List[float]],
        run_hits: Dict[str, List[bool]],
    ) -> None:
        b["total"] += 1
        st = str(run.get("status") or "error")
        if st == "ok":
            b["ok"] += 1
        elif st == "timeout":
            b["timeout"] += 1
        else:
            b["error"] += 1
        if isinstance(run.get("prediction"), dict):
            b["json_valid"] += 1
        if _is_ds_fallback_r1(run):
            b["fallback_r1_count"] += 1
        lat = _to_float(run.get("latency_sec"))
        if lat is not None and lat >= 0:
            b["latencies"].append(lat)
        pt = int(run.get("prompt_tokens") or 0)
        ct = int(run.get("completion_tokens") or 0)
        if pt or ct:
            b["tokens"].append(float(pt + ct))
        b["tool_calls"].append(float(int(run.get("tool_calls") or 0)))
        for hz in HORIZONS:
            b["returns"][hz].extend(run_returns[hz])
            b["hits"][hz].extend(run_hits[hz])

    event_rows: List[Dict[str, Any]] = []
    all_event_ids = sorted(
        set(events_by_id.keys()) | set(races_by_id.keys()),
        key=lambda eid: str(
            (events_by_id.get(eid) or {}).get("detected_at")
            or (events_by_id.get(eid) or {}).get("published_at")
            or eid
        ),
        reverse=True,
    )

    for eid in all_event_ids:
        ev = events_by_id.get(eid) or {"event_id": eid, "title": eid}
        race = races_by_id.get(eid)
        quote_bundle = quotes_by_id.get(eid)
        enriched_runs: List[Dict[str, Any]] = []

        if race and isinstance(race.get("runs"), list):
            for run in race["runs"]:
                if not isinstance(run, dict):
                    continue
                mf = str(run.get("model_family") or "unknown")
                md = str(run.get("mode") or "G1").upper()
                rid = str(run.get("run_id") or f"{mf}__{md}")
                if mf not in discovered_models:
                    discovered_models.append(mf)
                if md not in by_mode:
                    by_mode[md] = _new_bucket()
                if (mf, md) not in by_cell:
                    by_cell[(mf, md)] = _new_bucket()

                run_quote = (quote_bundle["by_run"].get(rid) if quote_bundle else None)
                run_returns: Dict[str, List[float]] = {hz: [] for hz in HORIZONS}
                run_hits: Dict[str, List[bool]] = {hz: [] for hz in HORIZONS}

                pred = run.get("prediction") if isinstance(run.get("prediction"), dict) else None
                assets_view: List[Dict[str, Any]] = []
                if pred and isinstance(pred.get("affected_assets"), list):
                    for ac in pred["affected_assets"]:
                        if not isinstance(ac, dict):
                            continue
                        aq = _match_asset_quote(run_quote, ac)
                        ac_copy = dict(ac)
                        if aq:
                            resolved_metrics = dict(aq.get("metrics") or {})
                            call_dir = str(ac.get("direction") or "neutral")
                            raw_q_item = aq.get("raw_item")
                            if isinstance(raw_q_item, dict):
                                for hz in HORIZONS:
                                    if hz not in resolved_metrics:
                                        sret, hit = _extract_horizon_metric(raw_q_item, hz, call_dir)
                                        if sret is not None:
                                            resolved_metrics[hz] = {"strategy_ret": sret, "hit": hit}
                            aq_view = {
                                "entry_price": aq.get("entry_price"),
                                "t_entry": aq.get("t_entry"),
                                "metrics": resolved_metrics,
                            }
                            ac_copy["quote"] = aq_view
                            for hz in HORIZONS:
                                m_obj = resolved_metrics.get(hz)
                                if m_obj and m_obj.get("strategy_ret") is not None:
                                    run_returns[hz].append(float(m_obj["strategy_ret"]))
                                    if m_obj.get("hit") is not None:
                                        run_hits[hz].append(bool(m_obj["hit"]))
                        else:
                            ac_copy["quote"] = None
                        assets_view.append(ac_copy)

                if run_quote and run_quote.get("summary"):
                    for hz in HORIZONS:
                        if not run_returns[hz] and hz in run_quote["summary"]:
                            s_ret = run_quote["summary"][hz].get("strategy_ret")
                            if s_ret is not None:
                                run_returns[hz].append(float(s_ret))
                                # An aggregate return does not encode individual wins.

                _add_to_bucket(overall, run, run_returns, run_hits)
                _add_to_bucket(by_mode[md], run, run_returns, run_hits)
                _add_to_bucket(by_cell[(mf, md)], run, run_returns, run_hits)

                run_copy = dict(run)
                run_copy["ds_fallback_r1"] = _is_ds_fallback_r1(run)
                run_copy["assets_view"] = assets_view
                run_copy["run_avg_returns"] = {hz: _avg(run_returns[hz]) for hz in HORIZONS}
                run_copy["run_win_rates"] = {
                    hz: (sum(1 for h in run_hits[hz] if h) / len(run_hits[hz]) if run_hits[hz] else None)
                    for hz in HORIZONS
                }
                enriched_runs.append(run_copy)

        event_rows.append(
            {
                "event_id": eid,
                "event": ev,
                "race": race,
                "runs": enriched_runs,
                "has_quotes": bool(quote_bundle and quote_bundle.get("by_run")),
            }
        )

    def _finalize_bucket(b: Dict[str, Any]) -> Dict[str, Any]:
        total = b["total"]
        return {
            "total": total,
            "ok": b["ok"],
            "timeout": b["timeout"],
            "error": b["error"],
            "json_compliance": (b["json_valid"] / total) if total else None,
            "fallback_r1_count": b["fallback_r1_count"],
            "avg_latency": _avg(b["latencies"]),
            "avg_tokens": _avg(b["tokens"]),
            "avg_tool_calls": _avg(b["tool_calls"]),
            "total_tool_calls": int(sum(b["tool_calls"])),
            "avg_returns": {hz: _avg(b["returns"][hz]) for hz in HORIZONS},
            "win_rates": {
                hz: (sum(1 for h in b["hits"][hz] if h) / len(b["hits"][hz]) if b["hits"][hz] else None)
                for hz in HORIZONS
            },
            "return_samples": {hz: len(b["returns"][hz]) for hz in HORIZONS},
        }

    return {
        "generated_at": schemas.now_bjt_iso(),
        "events_count": len(events_by_id),
        "completed_races_count": len(races_by_id),
        "quoted_events_count": sum(1 for r in event_rows if r["has_quotes"]),
        "overall": _finalize_bucket(overall),
        "by_mode": {m: _finalize_bucket(b) for m, b in by_mode.items()},
        "by_cell": {f"{mf}__{md}": _finalize_bucket(b) for (mf, md), b in by_cell.items()},
        "models": discovered_models,
        "modes": list(CANONICAL_MODES),
        "event_rows": event_rows,
    }


def _ret_css_class(val: Optional[float]) -> str:
    if val is None:
        return "muted"
    if val > 0:
        return "pos"
    if val < 0:
        return "neg"
    return "muted"


def _render_matrix_cell(cell: Optional[Dict[str, Any]], excluded: bool = False) -> str:
    if excluded and (not cell or cell["total"] == 0):
        return '<td class="cell-excluded"><div class="excluded-tag">— 不参跑</div></td>'
    if not cell or cell["total"] == 0:
        return '<td class="cell-empty"><span class="muted">暂无数据</span></td>'

    comp = _fmt_win(cell["json_compliance"])
    lat = _fmt_sec(cell["avg_latency"])
    tok = f"{int(cell['avg_tokens']):,}" if cell["avg_tokens"] is not None else "—"
    avg_tc = _fmt_tools(cell.get("avg_tool_calls"))
    fb_cnt = int(cell.get("fallback_r1_count") or 0)
    fb_chip = (
        f'<div class="cell-fb"><span class="badge fallback-badge">DS 路线1回退 ×{fb_cnt}</span></div>'
        if fb_cnt > 0
        else ""
    )

    ret_lines = []
    for hz in HORIZONS:
        rv = cell["avg_returns"][hz]
        wv = cell["win_rates"][hz]
        cls = _ret_css_class(rv)
        ret_str = _fmt_pct(rv)
        win_str = f" ({_fmt_win(wv)})" if wv is not None else ""
        ret_lines.append(
            f'<div class="ret-row"><span class="hz">+{hz}</span>'
            f'<span class="val {cls}">{html.escape(ret_str)}{html.escape(win_str)}</span></div>'
        )

    return (
        f'<td>'
        f'  <div class="cell-top">'
        f'    <span class="pill ok-pill">{cell["ok"]}/{cell["total"]} OK</span>'
        f'    <span class="cell-lat">{html.escape(lat)}</span>'
        f'  </div>'
        f'  <div class="cell-sub">JSON {html.escape(comp)} · {html.escape(tok)} tok · 工具均 {html.escape(avg_tc)} 轮</div>'
        f'  {fb_chip}'
        f'  <div class="cell-rets">{"".join(ret_lines)}</div>'
        f'</td>'
    )


def _render_asset_row(ac: Dict[str, Any]) -> str:
    asset = html.escape(str(ac.get("asset") or "—"))
    ticker = html.escape(str(ac.get("ticker") or ""))

    direction = str(ac.get("direction") or "neutral").lower()
    dir_map = {"bullish": ("看多", "dir-bull"), "bearish": ("看空", "dir-bear"), "neutral": ("中性", "dir-neu")}
    dir_label, dir_cls = dir_map.get(direction, ("中性", "dir-neu"))
    conf = _to_float(ac.get("confidence"))
    conf_str = f"{conf:.2f}" if conf is not None else "—"
    horizon = html.escape(str(ac.get("horizon") or "1d"))
    rationale = html.escape(str(ac.get("rationale") or ""))

    q = ac.get("quote") if isinstance(ac.get("quote"), dict) else None
    entry_str = f"{q['entry_price']:.3f}" if (q and q.get("entry_price") is not None) else "—"
    hz_cells = []
    for hz in HORIZONS:
        m = (q.get("metrics") or {}).get(hz) if q else None
        if m and m.get("strategy_ret") is not None:
            sv = float(m["strategy_ret"])
            cls = _ret_css_class(sv)
            mark = "—" if m.get("hit") is None else ("✓" if m["hit"] else "✗")
            hz_cells.append(f'<td class="num {cls}">{html.escape(_fmt_pct(sv))} {mark}</td>')
        else:
            hz_cells.append('<td class="num muted">—</td>')

    ticker_html = f' <span class="ticker">{ticker}</span>' if ticker else ""
    return (
        f'<tr>'
        f'  <td><strong>{asset}</strong>{ticker_html}</td>'
        f'  <td><span class="badge {dir_cls}">{dir_label}</span></td>'
        f'  <td class="num">{conf_str} / {horizon}</td>'
        f'  <td class="num muted">{entry_str}</td>'
        f'  {"".join(hz_cells)}'
        f'  <td class="rationale">{rationale}</td>'
        f'</tr>'
    )


def _render_run_card(run: Dict[str, Any]) -> str:
    rid = html.escape(str(run.get("run_id") or ""))
    mf = str(run.get("model_family") or "")
    md = str(run.get("mode") or "G1").upper()
    mode_label = html.escape(MODE_LABELS.get(md, md))
    effort = html.escape(str(run.get("effort") or ""))
    is_fb = bool(run.get("ds_fallback_r1") or _is_ds_fallback_r1(run))
    status = str(run.get("status") or "error")
    st_cls = "st-ok" if status == "ok" else ("st-timeout" if status == "timeout" else "st-err")
    t_done = html.escape(_short_ts(str(run.get("finished_at") or "")))
    lat = _fmt_sec(_to_float(run.get("latency_sec")))
    pt = int(run.get("prompt_tokens") or 0)
    ct = int(run.get("completion_tokens") or 0)
    tc = int(run.get("tool_calls") or 0)

    pred = run.get("prediction") if isinstance(run.get("prediction"), dict) else None
    verdict = html.escape(str(pred.get("surprise_verdict") or "—")) if pred else "解析失败"
    anchor = html.escape(str(pred.get("prior_expectation_anchor") or "")) if pred else ""
    trans = html.escape(str(pred.get("core_transmission") or "")) if pred else ""
    watch = html.escape(str(pred.get("watch_next") or "")) if pred else ""
    err_msg = html.escape(str(run.get("error_msg") or ""))

    assets_view = run.get("assets_view") or []
    asset_cnt = len(assets_view)

    ret_pills = []
    for hz in HORIZONS:
        rv = (run.get("run_avg_returns") or {}).get(hz)
        cls = _ret_css_class(rv)
        ret_pills.append(f'<span class="ret-pill {cls}">+{hz}: {html.escape(_fmt_pct(rv))}</span>')

    assets_table = ""
    if assets_view:
        rows_html = "".join(_render_asset_row(ac) for ac in assets_view)
        assets_table = (
            '<div class="table-wrap"><table class="asset-table">'
            '<thead><tr>'
            '<th>标的</th><th>方向</th><th class="num">置信/周期</th>'
            '<th class="num">入场价(t_done+1m)</th>'
            + "".join(f'<th class="num">+{hz}</th>' for hz in HORIZONS) +
            '<th>传导逻辑</th>'
            '</tr></thead>'
            f'<tbody>{rows_html}</tbody></table></div>'
        )
    elif err_msg:
        assets_table = f'<div class="error-box"><strong>错误/超时信息：</strong>{err_msg}</div>'
    else:
        assets_table = '<div class="muted" style="padding:8px 0;">无受影响标的记录</div>'

    refs = run.get("retrieved_refs") or []
    refs_html = ""
    if refs:
        items = "".join(f'<li><code>{html.escape(str(r))}</code></li>' for r in refs[:12])
        refs_html = f'<details class="refs-box"><summary>参考来源 / Refs ({len(refs)})</summary><ul>{items}</ul></details>'

    fb_badge = (
        '<span class="badge fallback-badge" title="DeepSeek Function Calling 异常/超轮次或显式启用路线 1 回退补跑">DS 路线1回退</span>'
        if is_fb
        else ""
    )

    return (
        f'<div class="run-card" data-mode="{html.escape(md)}" data-model="{html.escape(mf)}" data-fallback="{"1" if is_fb else "0"}">'
        f'  <div class="run-head">'
        f'    <div class="run-title">'
        f'      <span class="mode-tag mode-{html.escape(md.lower())}" title="{mode_label}">{html.escape(md)}</span>'
        f'      <strong>{rid}</strong>'
        f'      <span class="effort-tag">{effort}</span>'
        f'      {fb_badge}'
        f'      <span class="badge {st_cls}">{html.escape(status.upper())}</span>'
        f'    </div>'
        f'    <div class="run-meta">'
        f'      <span>t_done: <code>{t_done}</code></span>'
        f'      <span>延迟: <strong>{html.escape(lat)}</strong></span>'
        f'      <span class="tools-pill" title="自主查图 / RAG 检索 / 联网工具调用总轮数">自主查图/检索: <strong>{tc}</strong> 轮</span>'
        f'      <span>Tokens: {pt:,}/{ct:,}</span>'
        f'    </div>'
        f'  </div>'
        f'  <div class="run-verdict-bar">'
        f'    <span class="verdict-pill">预期差结论：{verdict}</span>'
        f'    <span class="asset-count">标的：{asset_cnt} 个</span>'
        f'    <span class="ret-strip">{"".join(ret_pills)}</span>'
        f'  </div>'
        + (f'  <div class="run-text"><strong>事前预期锚：</strong>{anchor}</div>' if anchor else '')
        + (f'  <div class="run-text"><strong>核心传导链：</strong>{trans}</div>' if trans else '')
        + (f'  <div class="run-text"><strong>后续验证点：</strong>{watch}</div>' if watch else '')
        + f'  {assets_table}'
        + f'  {refs_html}'
        + '</div>'
    )


def _render_event_panel(row: Dict[str, Any], index: int) -> str:
    eid = str(row["event_id"])
    ev = row["event"]
    race = row["race"]
    runs = row["runs"]

    title = html.escape(str(ev.get("title") or eid))
    body = html.escape(str(ev.get("body") or ""))
    source_kind = html.escape(str(ev.get("source_kind") or "unknown"))
    trigger = html.escape(str(ev.get("trigger_reason") or ""))
    pub = html.escape(_short_ts(str(ev.get("published_at") or "")))
    det = html.escape(_short_ts(str(ev.get("detected_at") or "")))
    search_blob = html.escape(
        f"{eid} {ev.get('title','')} {ev.get('body','')} {ev.get('source_kind','')} {ev.get('trigger_reason','')}".lower()
    )

    ok_cnt = sum(1 for r in runs if r.get("status") == "ok")
    tot_cnt = len(runs)
    fb_cnt = sum(1 for r in runs if r.get("ds_fallback_r1") or _is_ds_fallback_r1(r))
    lats = [_to_float(r.get("latency_sec")) for r in runs]
    valid_lats = [x for x in lats if x is not None]
    lat_range = f"{min(valid_lats):.2f}s ~ {max(valid_lats):.2f}s" if valid_lats else "未开跑"

    verdict_counts: Dict[str, int] = {}
    for r in runs:
        p = r.get("prediction")
        if isinstance(p, dict) and p.get("surprise_verdict"):
            v = str(p["surprise_verdict"])
            verdict_counts[v] = verdict_counts.get(v, 0) + 1
    verdict_summary = " / ".join(f"{k}:{v}" for k, v in sorted(verdict_counts.items(), key=lambda kv: -kv[1])) or "—"

    cal_html = ""
    cm = ev.get("calendar_meta")
    if isinstance(cm, dict) and cm:
        cal_html = (
            f'<div class="meta-bar">日历数据：'
            f'今值 <strong>{html.escape(str(cm.get("actual","—")))}</strong> ｜ '
            f'预期 <strong>{html.escape(str(cm.get("forecast","—")))}</strong> ｜ '
            f'前值 <strong>{html.escape(str(cm.get("previous","—")))}</strong> ｜ '
            f'国家 {html.escape(str(cm.get("country","—")))} ｜ '
            f'星级 {html.escape(str(cm.get("star","—")))}</div>'
        )

    ctx_html = ""
    if race and isinstance(race.get("context_meta"), dict):
        chips = []
        for md in CANONICAL_MODES:
            cm_info = race["context_meta"].get(md)
            if not isinstance(cm_info, dict):
                continue
            route_desc = html.escape(str(cm_info.get("backend") or cm_info.get("route") or md))
            prep_s = float(cm_info.get("latency_sec") or 0.0)
            fb_note = " · DS路线1回退" if cm_info.get("ds_fallback_route1") else ""
            chips.append(
                f'<span class="ctx-chip"><strong>{html.escape(MODE_LABELS.get(md, md))}</strong>: '
                f'{route_desc} · prep {prep_s:.3f}s{fb_note}</span>'
            )
        if chips:
            ctx_html = f'<div class="ctx-audit">路线 2 沙盒与截点审计（零未来泄漏）：{"".join(chips)}</div>'

    fb_summary_pill = f'<span class="badge fallback-badge">DS 路线1回退 {fb_cnt}</span>' if fb_cnt > 0 else ""
    runs_html = "".join(_render_run_card(r) for r in runs) if runs else '<div class="muted">该事件尚无赛跑记录。</div>'
    open_attr = " open" if index == 0 else ""

    return (
        f'<details class="event-card" data-search="{search_blob}"{open_attr}>'
        f'  <summary class="event-summary">'
        f'    <div class="ev-left">'
        f'      <span class="badge src-badge">{source_kind}</span>'
        f'      <span class="ev-title">{title}</span>'
        f'    </div>'
        f'    <div class="ev-right">'
        f'      <span class="pill">{ok_cnt}/{tot_cnt} OK</span>'
        f'      {fb_summary_pill}'
        f'      <span class="pill">延迟 {html.escape(lat_range)}</span>'
        f'      <span class="pill">共识 {html.escape(verdict_summary)}</span>'
        f'      <span class="ev-time">截点 {det}</span>'
        f'    </div>'
        f'  </summary>'
        f'  <div class="event-body">'
        f'    <div class="meta-bar">'
        f'      <span><strong>Event ID:</strong> <code>{html.escape(eid)}</code></span>'
        f'      <span><strong>发布时间:</strong> {pub}</span>'
        f'      <span><strong>截点 cutoff_ts:</strong> {det}</span>'
        f'      <span><strong>触发原因:</strong> {trigger or "—"}</span>'
        f'    </div>'
        f'    {cal_html}'
        f'    <div class="ev-content">{body}</div>'
        f'    {ctx_html}'
        f'    <div class="runs-grid">{runs_html}</div>'
        f'  </div>'
        f'</details>'
    )


def render_dashboard_html(data: Dict[str, Any]) -> str:
    """将聚合后的评测数据渲染为零外部 CDN 依赖的单文件 HTML 字符串。"""
    ov = data["overall"]
    by_mode = data["by_mode"]

    # 顶部各模式延迟 & 自主工具轮数条
    mode_lat_chips = []
    for m in CANONICAL_MODES:
        mb = by_mode.get(m, {})
        mlabel = html.escape(MODE_LABELS[m])
        avg_tc = _fmt_tools(mb.get("avg_tool_calls"))
        mode_lat_chips.append(
            f'<div class="mini-row">'
            f'<span class="mode-tag mode-{m.lower()}">{mlabel}</span>'
            f'<strong>{html.escape(_fmt_sec(mb.get("avg_latency")))}</strong>'
            f'<span class="muted">工具均 {html.escape(avg_tc)} 轮 ({mb.get("ok",0)}/{mb.get("total",0)})</span>'
            f'</div>'
        )

    # 顶部各窗口策略收益 + 胜率条（汇总 + 按 G1/G2/G3/G4/G5 模式）
    horizon_cards = []
    for hz in HORIZONS:
        ov_ret = ov["avg_returns"][hz]
        ov_win = ov["win_rates"][hz]
        ov_n = ov["return_samples"][hz]
        per_mode_bits = []
        for m in CANONICAL_MODES:
            mb = by_mode.get(m, {})
            mr = mb.get("avg_returns", {}).get(hz)
            mw = mb.get("win_rates", {}).get(hz)
            per_mode_bits.append(
                f'<div class="mini-row"><span class="mode-tag mode-{m.lower()}">{html.escape(MODE_LABELS[m])}</span>'
                f'<span class="{_ret_css_class(mr)}">{html.escape(_fmt_pct(mr))}</span>'
                f'<span class="muted">胜率 {html.escape(_fmt_win(mw))}</span></div>'
            )
        horizon_cards.append(
            f'<div class="kpi-card">'
            f'  <div class="kpi-label">入场收益 +{hz}（t_done+1m Open）</div>'
            f'  <div class="kpi-value {_ret_css_class(ov_ret)}">{html.escape(_fmt_pct(ov_ret))}</div>'
            f'  <div class="kpi-sub">方向胜率 <strong>{html.escape(_fmt_win(ov_win))}</strong> · 样本 {ov_n}</div>'
            f'  <div class="mini-grid">{"".join(per_mode_bits)}</div>'
            f'</div>'
        )

    # Model x Mode 二维矩阵行
    matrix_rows_html = []
    for mf in data["models"]:
        label = html.escape(MODEL_LABELS.get(mf, mf))
        cells = []
        for md in CANONICAL_MODES:
            c = data["by_cell"].get(f"{mf}__{md}")
            cells.append(_render_matrix_cell(c, excluded=(mf, md) in EXCLUDED_CELLS))
        matrix_rows_html.append(
            f'<tr><th class="row-head">{label}<div class="muted small">{html.escape(mf)}</div></th>{"".join(cells)}</tr>'
        )

    # 模式汇总行
    summary_cells = [_render_matrix_cell(by_mode.get(md), excluded=False) for md in CANONICAL_MODES]
    matrix_rows_html.append(
        f'<tr class="summary-row"><th class="row-head">模式均值汇总<div class="muted small">Mode Average</div></th>{"".join(summary_cells)}</tr>'
    )

    events_html = (
        "".join(_render_event_panel(row, i) for i, row in enumerate(data["event_rows"]))
        if data["event_rows"]
        else '<div class="empty-state">尚未捕获任何事件或赛跑记录。运行 <code>live_race.py</code> 后将自动刷新本看板。</div>'
    )

    fb_total = int(ov.get("fallback_r1_count") or 0)
    avg_tc_overall = _fmt_tools(ov.get("avg_tool_calls"))

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Live Eval 实时多路线并发评测看板（G1/G2/G3/G4/G5）</title>
<style>
  :root {{
    --bg: #f5f7fb;
    --card: #ffffff;
    --border: #e2e8f0;
    --text: #0f172a;
    --muted: #64748b;
    --accent: #2563eb;
    --pos: #059669;
    --pos-bg: #ecfdf5;
    --neg: #dc2626;
    --neg-bg: #fef2f2;
    --warn: #d97706;
    --warn-bg: #fffbeb;
    --g1: #475569;
    --g2: #0284c7;
    --g3: #7c3aed;
    --g4: #ea580c;
    --g5: #087e83;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.5;
    font-size: 14px;
  }}
  code {{
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 12px;
    background: #f1f5f9;
    padding: 1px 5px;
    border-radius: 4px;
  }}
  .page {{ max-width: 1520px; margin: 0 auto; padding: 20px 24px 48px; }}
  .header {{
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end;
    gap: 12px; margin-bottom: 20px; padding-bottom: 14px; border-bottom: 1px solid var(--border);
  }}
  .header h1 {{ margin: 0; font-size: 22px; letter-spacing: -0.02em; }}
  .header .subtitle {{ color: var(--muted); font-size: 13px; margin-top: 4px; }}
  .ts-badge {{ background: #e0e7ff; color: #1e40af; padding: 5px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; }}

  .kpi-grid {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
    gap: 14px; margin-bottom: 22px;
  }}
  .kpi-card {{
    background: var(--card); border: 1px solid var(--border); border-radius: 12px;
    padding: 14px 16px; box-shadow: 0 1px 2px rgba(15,23,42,0.04);
  }}
  .kpi-label {{ color: var(--muted); font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.02em; }}
  .kpi-value {{ font-size: 26px; font-weight: 700; margin: 4px 0; }}
  .kpi-sub {{ font-size: 12px; color: var(--muted); }}
  .mini-grid {{ margin-top: 8px; padding-top: 8px; border-top: 1px dashed var(--border); display: grid; gap: 4px; }}
  .mini-row {{ display: flex; align-items: center; justify-content: space-between; font-size: 12px; gap: 6px; }}

  .section {{
    background: var(--card); border: 1px solid var(--border); border-radius: 12px;
    padding: 16px 18px; margin-bottom: 22px; box-shadow: 0 1px 2px rgba(15,23,42,0.04);
  }}
  .section-title {{ margin: 0 0 12px; font-size: 16px; display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; }}

  .table-wrap {{ overflow-x: auto; }}
  table.matrix {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  table.matrix th, table.matrix td {{ border: 1px solid var(--border); padding: 10px 12px; vertical-align: top; text-align: left; }}
  table.matrix thead th {{ background: #f8fafc; font-weight: 700; }}
  table.matrix th.row-head {{ width: 170px; background: #f8fafc; }}
  table.matrix tr.summary-row td, table.matrix tr.summary-row th {{ background: #f1f5f9; font-weight: 600; }}
  .cell-top {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; margin-bottom: 4px; }}
  .cell-lat {{ font-weight: 700; color: var(--text); }}
  .cell-sub {{ font-size: 12px; color: var(--muted); margin-bottom: 5px; }}
  .cell-fb {{ margin-bottom: 5px; }}
  .cell-rets {{ display: grid; gap: 2px; border-top: 1px dashed #e2e8f0; padding-top: 5px; font-size: 12px; }}
  .ret-row {{ display: flex; justify-content: space-between; }}
  .hz {{ color: var(--muted); font-weight: 600; }}
  .cell-excluded {{ background: #fafafa; text-align: center !important; vertical-align: middle !important; }}
  .excluded-tag {{ color: #94a3b8; font-size: 12px; font-style: italic; }}
  .cell-empty {{ text-align: center !important; vertical-align: middle !important; }}

  .toolbar {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
  .toolbar input {{
    padding: 6px 10px; border: 1px solid var(--border); border-radius: 8px; font-size: 13px; min-width: 210px;
  }}
  .btn {{
    border: 1px solid var(--border); background: #fff; color: var(--text);
    padding: 5px 10px; border-radius: 8px; cursor: pointer; font-size: 12px; font-weight: 600;
  }}
  .btn:hover {{ background: #f1f5f9; }}
  .btn.active {{ background: var(--accent); color: #fff; border-color: var(--accent); }}

  .event-card {{
    border: 1px solid var(--border); border-radius: 10px; margin-bottom: 12px;
    background: #fff; overflow: hidden;
  }}
  .event-summary {{
    list-style: none; cursor: pointer; padding: 12px 14px; background: #f8fafc;
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px;
  }}
  .event-summary::-webkit-details-marker {{ display: none; }}
  .ev-left {{ display: flex; align-items: center; gap: 8px; flex: 1 1 360px; min-width: 0; }}
  .ev-title {{ font-weight: 700; font-size: 14px; }}
  .ev-right {{ display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 12px; }}
  .ev-time {{ color: var(--muted); font-family: ui-monospace, monospace; }}
  .event-body {{ padding: 14px; border-top: 1px solid var(--border); }}
  .meta-bar {{ display: flex; flex-wrap: wrap; gap: 14px; font-size: 12px; color: var(--muted); margin-bottom: 8px; }}
  .ev-content {{
    background: #f8fafc; border-left: 3px solid var(--accent); padding: 10px 12px;
    border-radius: 6px; margin: 8px 0 10px; white-space: pre-wrap; font-size: 13px;
  }}
  .ctx-audit {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; font-size: 12px; color: var(--muted); margin-bottom: 12px; }}
  .ctx-chip {{ background: #f1f5f9; padding: 3px 8px; border-radius: 6px; color: var(--text); }}

  .runs-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(560px, 1fr)); gap: 12px; }}
  @media (max-width: 680px) {{ .runs-grid {{ grid-template-columns: 1fr; }} }}
  .run-card {{ border: 1px solid var(--border); border-radius: 10px; padding: 12px; background: #fff; }}
  .run-head {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 8px; }}
  .run-title {{ display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }}
  .run-meta {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; font-size: 12px; color: var(--muted); }}
  .run-verdict-bar {{
    display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
    background: #f8fafc; padding: 6px 10px; border-radius: 6px; margin-bottom: 8px; font-size: 12px;
  }}
  .verdict-pill {{ font-weight: 700; color: #1e293b; }}
  .asset-count {{ color: var(--muted); }}
  .ret-strip {{ margin-left: auto; display: flex; gap: 8px; flex-wrap: wrap; }}
  .ret-pill {{ font-weight: 600; }}
  .run-text {{ font-size: 12.5px; margin-bottom: 5px; color: #334155; }}

  table.asset-table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 6px; }}
  table.asset-table th, table.asset-table td {{ border-bottom: 1px solid #f1f5f9; padding: 5px 6px; text-align: left; }}
  table.asset-table th {{ color: var(--muted); font-weight: 600; background: #f8fafc; }}
  .num {{ text-align: right !important; white-space: nowrap; font-variant-numeric: tabular-nums; }}
  .rationale {{ color: #475569; max-width: 280px; }}
  .ticker {{ color: var(--muted); font-family: ui-monospace, monospace; font-size: 11px; }}

  .badge, .pill, .mode-tag, .effort-tag, .tools-pill {{
    display: inline-block; padding: 2px 7px; border-radius: 999px; font-size: 11px; font-weight: 700;
  }}
  .pill {{ background: #f1f5f9; color: #334155; font-weight: 600; }}
  .ok-pill {{ background: #e0f2fe; color: #0369a1; }}
  .tools-pill {{ background: #eef2ff; color: #3730a3; font-weight: 600; }}
  .fallback-badge {{ background: var(--warn-bg); color: var(--warn); border: 1px solid #fcd34d; }}
  .src-badge {{ background: #e2e8f0; color: #334155; }}
  .effort-tag {{ background: #f1f5f9; color: #475569; }}
  .mode-tag {{ color: #fff; }}
  .mode-g1 {{ background: var(--g1); }}
  .mode-g2 {{ background: var(--g2); }}
  .mode-g3 {{ background: var(--g3); }}
  .mode-g4 {{ background: var(--g4); }}
  .mode-g5 {{ background: var(--g5); }}

  .st-ok {{ background: var(--pos-bg); color: var(--pos); }}
  .st-timeout {{ background: var(--warn-bg); color: var(--warn); }}
  .st-err {{ background: var(--neg-bg); color: var(--neg); }}
  .tier-1 {{ background: #dbeafe; color: #1d4ed8; }}
  .tier-2 {{ background: #f3e8ff; color: #6d28d9; }}
  .dir-bull {{ background: var(--pos-bg); color: var(--pos); }}
  .dir-bear {{ background: var(--neg-bg); color: var(--neg); }}
  .dir-neu {{ background: #f1f5f9; color: #475569; }}

  .pos {{ color: var(--pos); font-weight: 600; }}
  .neg {{ color: var(--neg); font-weight: 600; }}
  .muted {{ color: var(--muted); }}
  .small {{ font-size: 11px; font-weight: 400; }}
  .error-box {{ background: var(--neg-bg); color: var(--neg); padding: 8px 10px; border-radius: 6px; font-size: 12px; margin-top: 6px; }}
  .refs-box {{ margin-top: 8px; font-size: 12px; color: var(--muted); }}
  .refs-box ul {{ margin: 4px 0 0 18px; padding: 0; }}
  .empty-state {{ text-align: center; color: var(--muted); padding: 28px; }}
</style>
</head>
<body>
<div class="page">
  <div class="header">
    <div>
      <h1>24/7 实时事件驱动多路线并发评测看板</h1>
      <div class="subtitle">同起跑线对比 G1 (裸LLM) / G2 (同源RAG · 路线2) / G3 (双层图谱 · 路线2) / G4 (DeepResearch) / G5 (图谱 + DeepResearch) · 入场价口径：t_done + 1m Open</div>
    </div>
    <div class="ts-badge">刷新时间：{html.escape(data["generated_at"])}</div>
  </div>

  <!-- 顶部汇总卡片 -->
  <div class="kpi-grid">
    <div class="kpi-card">
      <div class="kpi-label">已捕获事件 / 赛跑场次</div>
      <div class="kpi-value">{data["events_count"]} <span class="muted" style="font-size:15px">/ {data["completed_races_count"]} 场</span></div>
      <div class="kpi-sub">总完成选手运行：<strong>{ov["ok"]}/{ov["total"]} OK</strong>（超时 {ov["timeout"]} · 错误 {ov["error"]}）</div>
      <div class="kpi-sub" style="margin-top:4px;">已回填行情事件：{data["quoted_events_count"]} 场 · 自主工具均 {html.escape(avg_tc_overall)} 轮</div>
      <div class="kpi-sub" style="margin-top:4px;">DS 路线1回退触发：<strong>{fb_total}</strong> 次</div>
    </div>

    <div class="kpi-card">
      <div class="kpi-label">JSON 合规率 · 延迟与自主查库轮数</div>
      <div class="kpi-value">{html.escape(_fmt_win(ov["json_compliance"]))}</div>
      <div class="kpi-sub">总体均延迟：<strong>{html.escape(_fmt_sec(ov["avg_latency"]))}</strong></div>
      <div class="mini-grid">{"".join(mode_lat_chips)}</div>
    </div>

    {"".join(horizon_cards)}
  </div>

  <!-- Model x Mode 二维对比矩阵表 -->
  <div class="section">
    <div class="section-title">
      <span>Model × Mode 二维对比矩阵</span>
      <span class="muted small">每格显示：成功数 / 均延迟 · JSON 合规率 / 均工具轮数 / DS 路线1回退 · +30m/+2h/+12h/+1d/+2d/+3d 平均策略收益率（括号内为方向胜率）</span>
    </div>
    <div class="table-wrap">
      <table class="matrix">
        <thead>
          <tr>
            <th>模型家族</th>
            <th><span class="mode-tag mode-g1">G1</span> 裸LLM</th>
            <th><span class="mode-tag mode-g2">G2</span> 同源RAG</th>
            <th><span class="mode-tag mode-g3">G3</span> 双层图谱</th>
            <th><span class="mode-tag mode-g4">G4</span> DeepResearch</th>
            <th><span class="mode-tag mode-g5">G5</span> 图谱 + DeepResearch</th>
          </tr>
        </thead>
        <tbody>
          {"".join(matrix_rows_html)}
        </tbody>
      </table>
    </div>
  </div>

  <!-- 逐事件可展开详情面板 -->
  <div class="section">
    <div class="section-title">
      <span>逐事件并发赛跑详情（{len(data["event_rows"])}）</span>
      <div class="toolbar">
        <input id="evSearch" type="text" placeholder="搜索事件标题 / ID / 关键词..." oninput="filterEvents()" />
        <button class="btn active" data-mode-filter="ALL" onclick="setModeFilter('ALL', this)">全部模式</button>
        <button class="btn" data-mode-filter="G1" onclick="setModeFilter('G1', this)">G1 (裸LLM)</button>
        <button class="btn" data-mode-filter="G2" onclick="setModeFilter('G2', this)">G2 (同源RAG)</button>
        <button class="btn" data-mode-filter="G3" onclick="setModeFilter('G3', this)">G3 (双层图谱)</button>
        <button class="btn" data-mode-filter="G4" onclick="setModeFilter('G4', this)">G4 (DeepResearch)</button>
        <button class="btn" data-mode-filter="G5" onclick="setModeFilter('G5', this)">G5 (图谱 + DeepResearch)</button>
        <button class="btn" data-mode-filter="FALLBACK_R1" onclick="setModeFilter('FALLBACK_R1', this)">仅看 DS 路线1回退</button>
        <button class="btn" onclick="toggleAllEvents(true)">全部展开</button>
        <button class="btn" onclick="toggleAllEvents(false)">全部折叠</button>
      </div>
    </div>
    <div id="eventsContainer">
      {events_html}
    </div>
  </div>
</div>

<script>
let currentMode = 'ALL';
function setModeFilter(mode, btn) {{
  currentMode = mode;
  document.querySelectorAll('[data-mode-filter]').forEach(b => b.classList.remove('active'));
  if (btn) btn.classList.add('active');
  document.querySelectorAll('.run-card').forEach(card => {{
    if (mode === 'ALL') {{
      card.style.display = '';
    }} else if (mode === 'FALLBACK_R1') {{
      card.style.display = (card.dataset.fallback === '1') ? '' : 'none';
    }} else {{
      card.style.display = (card.dataset.mode === mode) ? '' : 'none';
    }}
  }});
}}
function filterEvents() {{
  const q = (document.getElementById('evSearch').value || '').trim().toLowerCase();
  document.querySelectorAll('.event-card').forEach(card => {{
    const blob = card.dataset.search || '';
    card.style.display = (!q || blob.includes(q)) ? '' : 'none';
  }});
}}
function toggleAllEvents(open) {{
  document.querySelectorAll('.event-card').forEach(card => {{ card.open = open; }});
}}
</script>
</body>
</html>
"""


def build_dashboard(
    store_dir: Optional[Union[str, pathlib.Path]] = None,
    output_path: Optional[Union[str, pathlib.Path]] = None,
) -> Tuple[pathlib.Path, Dict[str, Any]]:
    """读取 store 数据并原子写出零外部 CDN 的单文件 dashboard.html。"""
    sdir = pathlib.Path(store_dir) if store_dir is not None else schemas.STORE_DIR
    out_path = pathlib.Path(output_path) if output_path is not None else (sdir / "dashboard.html")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    data = collect_dashboard_data(store_dir=sdir)
    html_text = render_dashboard_html(data)

    tmp_path = out_path.with_suffix(out_path.suffix + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp_path.write_text(html_text, encoding="utf-8")
    os.replace(tmp_path, out_path)
    return out_path, data


def _build_cli() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="生成单文件零 CDN 实时 HTML 评测看板（G1/G2/G3/G4/G5）")
    ap.add_argument("--store-dir", default=None, help="自定义 store 目录（默认 schemas.STORE_DIR）")
    ap.add_argument("--out", default=None, help="输出 HTML 路径（默认 <store_dir>/dashboard.html）")
    return ap


def main(argv: Optional[List[str]] = None) -> int:
    ap = _build_cli()
    args = ap.parse_args(argv)
    out_path, data = build_dashboard(store_dir=args.store_dir, output_path=args.out)
    print(
        json.dumps(
            {
                "dashboard_html": str(out_path),
                "events_count": data["events_count"],
                "completed_races_count": data["completed_races_count"],
                "total_runs": data["overall"]["total"],
                "ok_runs": data["overall"]["ok"],
                "fallback_r1_count": data["overall"]["fallback_r1_count"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
