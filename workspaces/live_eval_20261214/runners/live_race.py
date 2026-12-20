"""多路线同起跑线并发赛跑调度器（Part 2D 核心引擎 · G1/G2/G3/G4/G5 + 路线 2 Agentic 自主查库/翻图）。

工作流：
1. 读取单个 `LiveEvent`（JSON 路径 / LiveEvent / dict），冻结截点 `cutoff_ts = detected_at`；
2. 模式口径（共 18 位选手，6.3-Astra 不参跑 G4/G5）：
   - `G1`（裸 LLM / Base）：空临时目录 + 禁联网，仅事件原文（4 选手）；
   - `G2`（同源 Hybrid RAG · 路线 2）：Hydrogen/Codex 在无 `graph/` 的 `/tmp/live_eval_g2_ws_<id>/`
     沙盒自主多轮调用写死 `cutoff_ts` 的 `rag_query.py`；DeepSeek 默认走 Function Calling（最多 5 轮），
     支持 `--ds-fallback-route1` 或 FC 失败/超轮次时自动回退路线 1 兜底并标记 `effort="chat_fc_fallback_r1"`（4 选手）；
   - `G3`（双层自演化图谱 · 路线 2）：懒加载 `graph_ctx.workspace_builder.build_readonly_graph_workspace`
     为 Hydrogen/Codex 创建只读冻结图谱沙盒（同事件多 CLI 选手共享只读快照），Agent 自主顺链翻图；
     DeepSeek 默认走 Function Calling 调 `graph_ctx.tools_api` 三只读工具，支持显式/自动回退路线 1（4 选手）；
   - `G4`（Deep Research）：DeepSeek（Tavily + Reasoner）、Hydrogen（`xhigh` + 联网）、
     Codex 6-Luna（`xhigh`/`max` + `web_search="live"`）（3 选手）；
   - G5（图谱 + Deep Research）共享 G3 沙盒与预热，使用 G4 的联网和推理配置（3 选手）。
3. 使用 `ThreadPoolExecutor` 同秒并发拉起所选 `Model × Mode` 矩阵选手，隔离单选手超时/异常；
4. 原子落盘 `store/races/<event_id>.json`；
5. 赛跑完全落盘后，立即刷新 `store/dashboard.html`，并将事件入队 `evolution_queue.jsonl`
   交由 Part 3 异步自演化（绝不反向污染本次赛跑！）。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import hashlib
import importlib
import inspect
import json
import os
import pathlib
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

_LIVE_EVAL_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(_LIVE_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_LIVE_EVAL_ROOT))

import schemas  # noqa: E402

if __package__:
    from . import backends, post_race_router
else:
    from runners import backends, post_race_router  # type: ignore

# -----------------------------------------------------------------------------
# 默认参赛矩阵（严格对应拍板配置：G1/G2/G3 各 4 + G4/G5 各 3 = 18 选手，6.3-Astra 不跑 G4/G5）
# -----------------------------------------------------------------------------
DEFAULT_MATRIX: List[Tuple[str, str]] = [
    # G1: 裸 LLM（Base）（4）
    ("deepseek", "G1"),
    ("hydrogen", "G1"),
    ("codex_6luna", "G1"),
    ("codex_63astra", "G1"),
    # G2: 同源 Hybrid RAG · 路线 2（4）
    ("deepseek", "G2"),
    ("hydrogen", "G2"),
    ("codex_6luna", "G2"),
    ("codex_63astra", "G2"),
    # G3: 双层自演化图谱 · 路线 2（4）
    ("deepseek", "G3"),
    ("hydrogen", "G3"),
    ("codex_6luna", "G3"),
    ("codex_63astra", "G3"),
    # G4: Deep Research（3；codex_63astra 不参跑）
    ("deepseek", "G4"),
    ("hydrogen", "G4"),
    ("codex_6luna", "G4"),
    ("deepseek", "G5"),
    ("hydrogen", "G5"),
    ("codex_6luna", "G5"),
]

ALL_MODELS: Tuple[str, ...] = ("deepseek", "hydrogen", "codex_6luna", "codex_63astra")
DEFAULT_ENTRANTS = DEFAULT_MATRIX
ALL_MODES: Tuple[str, ...] = ("G1", "G2", "G3", "G4", "G5")
CLI_MODELS = frozenset({"hydrogen", "codex_6luna", "codex_63astra"})


def _parse_filter_list(val: Optional[Union[str, Sequence[str]]]) -> Optional[List[str]]:
    if val is None:
        return None
    if isinstance(val, str):
        items = [x.strip() for x in val.split(",") if x.strip()]
        return items or None
    items = [str(x).strip() for x in val if str(x).strip()]
    return items or None


def select_entrants(
    models: Optional[Union[str, Sequence[str]]] = None,
    modes: Optional[Union[str, Sequence[str]]] = None,
    matrix: Sequence[Tuple[str, str]] = DEFAULT_MATRIX,
) -> List[Tuple[str, str]]:
    """按 --models / --modes 筛选参赛子集，保持默认矩阵顺序。"""
    model_list = _parse_filter_list(models)
    mode_list = _parse_filter_list(modes)
    model_set = {m.lower() for m in model_list} if model_list else None
    mode_set = {m.upper() for m in mode_list} if mode_list else None

    selected: List[Tuple[str, str]] = []
    for model_family, mode in matrix:
        if model_set is not None and model_family.lower() not in model_set:
            continue
        if mode_set is not None and mode.upper() not in mode_set:
            continue
        selected.append((model_family, mode.upper()))
    return selected


def _sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _load_event_dict(
    event: Union[str, pathlib.Path, schemas.LiveEvent, Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    """标准化输入事件，返回 (event_dict, source_file_path_or_empty)。"""
    if isinstance(event, (str, pathlib.Path)):
        p = pathlib.Path(event)
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Event file does not contain a JSON object: {p}")
        return dict(data), str(p.resolve())
    if dataclasses.is_dataclass(event):
        return dataclasses.asdict(event), ""
    if isinstance(event, dict):
        return dict(event), ""
    raise TypeError(f"Unsupported event input type: {type(event)!r}")


def _call_with_accepted_kwargs(fn: Callable[..., Any], **kwargs: Any) -> Any:
    """按目标函数签名自动适配关键字参数，兼容并行开发模块的细微签名差异。"""
    sig = inspect.signature(fn)
    params = sig.parameters
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    if has_var_kw:
        return fn(**kwargs)
    filtered = {k: v for k, v in kwargs.items() if k in params}
    if filtered:
        return fn(**filtered)
    positional = [
        p for p in params.values()
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    if positional and "event" in kwargs:
        return fn(kwargs["event"])
    return fn()


def fetch_rag_context(
    event: Dict[str, Any],
    top_k: int = 8,
    max_chars: int = 10000,
    mock: bool = False,
    rag_retriever: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """路线 1 兜底辅助：单次检索 G2 同源 Hybrid RAG 上下文（严格 `< cutoff_ts`）。"""
    cutoff_ts = str(event.get("detected_at") or schemas.now_bjt_iso())
    query = backends._build_rag_query_from_event(event)
    t0 = time.monotonic()

    if rag_retriever is not None:
        try:
            raw = _call_with_accepted_kwargs(
                rag_retriever,
                query=query, exclude_source_id=event.get("source_id"),
                cutoff_ts=cutoff_ts,
                top_k=top_k,
                max_chars=max_chars,
                event=event,
            )
            wall_lat = time.monotonic() - t0
            ctx, refs, reported_lat, backend = backends._extract_context_bundle(raw, "injected_rag")
            lat = round(max(wall_lat, reported_lat), 4)
            return {
                "context_text": ctx,
                "refs": refs,
                "latency_sec": lat,
                "backend": backend,
                "chars": len(ctx),
                "sha256": _sha256_text(ctx),
                "warning": "",
            }
        except Exception as exc:
            wall_lat = round(time.monotonic() - t0, 4)
            return {
                "context_text": "",
                "refs": [],
                "latency_sec": wall_lat,
                "backend": "injected_rag_error",
                "chars": 0,
                "sha256": _sha256_text(""),
                "warning": f"rag_retriever failed: {exc}",
            }

    if mock:
        time.sleep(0.01)
        title = str(event.get("title") or "突发事件")
        ctx = (
            f"[Mock Hybrid RAG | strictly < {cutoff_ts}]\n"
            f"[Doc#3786006 | 2026-12-11T08:30:00+08:00 | VIP研报] 关于「{title[:36]}」的事前市场预期与产业链跟踪。"
        )
        lat = round(time.monotonic() - t0, 4)
        return {
            "context_text": ctx[:max_chars],
            "refs": ["3786006", "3786412"],
            "latency_sec": lat,
            "backend": "mock_hybrid_rag",
            "chars": len(ctx[:max_chars]),
            "sha256": _sha256_text(ctx[:max_chars]),
            "warning": "",
        }

    try:
        mod = importlib.import_module("rag.retriever")
        retrieve_fn = getattr(mod, "retrieve")
        raw = _call_with_accepted_kwargs(
            retrieve_fn,
            query=query, exclude_source_id=event.get("source_id"),
            cutoff_ts=cutoff_ts,
            top_k=top_k,
            max_chars=max_chars,
        )
        wall_lat = time.monotonic() - t0
        ctx, refs, reported_lat, backend = backends._extract_context_bundle(raw, "rag.retriever")
        lat = round(max(wall_lat, reported_lat), 4)
        return {
            "context_text": ctx,
            "refs": refs,
            "latency_sec": lat,
            "backend": backend,
            "chars": len(ctx),
            "sha256": _sha256_text(ctx),
            "warning": "",
        }
    except Exception as exc:
        wall_lat = round(time.monotonic() - t0, 4)
        return {
            "context_text": "",
            "refs": [],
            "latency_sec": wall_lat,
            "backend": "rag_error",
            "chars": 0,
            "sha256": _sha256_text(""),
            "warning": f"rag.retriever unavailable or error: {exc}",
        }


def fetch_graph_context(
    event: Dict[str, Any],
    max_chars: int = 10000,
    mock: bool = False,
    graph_compiler: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """路线 1 兜底辅助：单次编译 G3 双层图谱上下文（严格 `< cutoff_ts`）。"""
    cutoff_ts = str(event.get("detected_at") or schemas.now_bjt_iso())
    cutoff_date = cutoff_ts[:10] if len(cutoff_ts) >= 10 else ""
    snapshot_dir = str(event.get("snapshot_dir") or "") or None
    t0 = time.monotonic()

    if graph_compiler is not None:
        try:
            raw = _call_with_accepted_kwargs(
                graph_compiler,
                event=event,
                cutoff_ts=cutoff_ts,
                cutoff_date=cutoff_date,
                snapshot_dir=snapshot_dir,
                max_chars=max_chars,
            )
            wall_lat = time.monotonic() - t0
            ctx, refs, reported_lat, backend = backends._extract_context_bundle(raw, "injected_graph_ctx")
            lat = round(max(wall_lat, reported_lat), 4)
            return {
                "context_text": ctx,
                "refs": refs,
                "latency_sec": lat,
                "backend": backend,
                "chars": len(ctx),
                "sha256": _sha256_text(ctx),
                "warning": "",
            }
        except Exception as exc:
            wall_lat = round(time.monotonic() - t0, 4)
            return {
                "context_text": "",
                "refs": [],
                "latency_sec": wall_lat,
                "backend": "injected_graph_error",
                "chars": 0,
                "sha256": _sha256_text(""),
                "warning": f"graph_compiler failed: {exc}",
            }

    if mock:
        time.sleep(0.008)
        nodes = event.get("candidate_nodes") or ["甲骨文", "AI算力资本开支", "黄金"]
        ctx = (
            f"[Mock Dual-Layer Graph Context | snapshot <= {cutoff_date} | cutoff < {cutoff_ts}]\n"
            f"一阶命中节点：{' / '.join(str(x) for x in nodes)}"
        )
        lat = round(time.monotonic() - t0, 4)
        return {
            "context_text": ctx[:max_chars],
            "refs": [f"node:{n}" for n in nodes],
            "latency_sec": lat,
            "backend": "mock_graph_ctx",
            "chars": len(ctx[:max_chars]),
            "sha256": _sha256_text(ctx[:max_chars]),
            "warning": "",
        }

    try:
        mod = importlib.import_module("graph_ctx.compiler")
        compile_fn = getattr(mod, "compile_context")
        raw = _call_with_accepted_kwargs(
            compile_fn,
            event=event,
            cutoff_ts=cutoff_ts,
            cutoff_date=cutoff_date,
            snapshot_dir=snapshot_dir,
            max_chars=max_chars,
        )
        wall_lat = time.monotonic() - t0
        ctx, refs, reported_lat, backend = backends._extract_context_bundle(raw, "graph_ctx.compiler")
        lat = round(max(wall_lat, reported_lat), 4)
        return {
            "context_text": ctx,
            "refs": refs,
            "latency_sec": lat,
            "backend": backend,
            "chars": len(ctx),
            "sha256": _sha256_text(ctx),
            "warning": "",
        }
    except Exception as exc:
        wall_lat = round(time.monotonic() - t0, 4)
        return {
            "context_text": "",
            "refs": [],
            "latency_sec": wall_lat,
            "backend": "graph_ctx_error",
            "chars": 0,
            "sha256": _sha256_text(""),
            "warning": f"graph_ctx.compiler unavailable or error: {exc}",
        }


def _normalize_prediction(pred: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """温和清洗解析出的 AgentPrediction 字典，保障下游 market/ 与 dashboard 稳健消费。"""
    if not isinstance(pred, dict):
        return None
    out = dict(pred)
    out.setdefault("surprise_verdict", "信息不足")
    out.setdefault("prior_expectation_anchor", "")
    out.setdefault("core_transmission", "")
    out.setdefault("watch_next", "")

    raw_assets = out.get("affected_assets")
    norm_assets: List[Dict[str, Any]] = []
    if isinstance(raw_assets, list):
        for item in raw_assets:
            if not isinstance(item, dict):
                continue
            direction = str(item.get("direction") or "neutral").strip().lower()
            if direction not in ("bullish", "bearish", "neutral"):
                if direction in ("long", "up", "positive", "看多", "利好"):
                    direction = "bullish"
                elif direction in ("short", "down", "negative", "看空", "利空"):
                    direction = "bearish"
                else:
                    direction = "neutral"
            try:
                conf = float(item.get("confidence", 0.5))
            except (TypeError, ValueError):
                conf = 0.5
            conf = round(max(0.0, min(1.0, conf)), 3)
            norm_assets.append(
                {
                    "asset": str(item.get("asset") or "").strip(),
                    "ticker": str(item.get("ticker") or "").strip().upper(),
                    "direction": direction,
                    "confidence": conf,
                    "horizon": str(item.get("horizon") or "1d").strip(),
                    "rationale": str(item.get("rationale") or "").strip(),
                }
            )
    out["affected_assets"] = norm_assets
    return out


def _atomic_write_json(path: pathlib.Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _run_single_entrant(
    *,
    event: Dict[str, Any],
    model_family: str,
    mode: str,
    prompt: str,
    prep_latency_sec: float,
    timeout_sec: int,
    mock: bool,
    mock_behavior: Optional[Dict[str, Any]],
    backend_config: Optional[Dict[str, Any]],
    ds_fallback_route1: bool,
    workspace_dir: Optional[Union[str, pathlib.Path]],
    workspace_error: str,
    rag_retriever: Optional[Callable[..., Any]],
    graph_tool_dispatcher: Optional[Callable[..., Any]],
    graph_compiler: Optional[Callable[..., Any]],
    graph_workspace_builder: Optional[Callable[..., Any]],
) -> schemas.RaceRunRecord:
    """单个选手线程任务：记录精确时间、调用后端、解析 JSON、隔离所有异常。"""
    event_id = str(event.get("event_id") or "")
    cutoff_ts = str(event.get("detected_at") or "")
    run_id = f"{model_family}__{mode}"
    # 仅 DeepSeek 支持路线 1 回退标记
    apply_ds_r1 = bool(ds_fallback_route1 and model_family == "deepseek" and mode in ("G2", "G3"))
    default_effort = backends.effort_label_for(
        model_family, mode, config=backend_config, ds_fallback_route1=apply_ds_r1
    )

    started_at = schemas.now_bjt_iso()
    t0 = time.monotonic()

    if workspace_error:
        res = backends.BackendResult(
            raw_text="",
            prompt_tokens=0,
            completion_tokens=0,
            tool_calls=0,
            retrieved_refs=[],
            error_msg=workspace_error,
        )
    else:
        try:
            res = backends.invoke_backend(
                model_family=model_family,
                mode=mode,
                prompt=prompt,
                timeout_sec=timeout_sec,
                event=event,
                mock=mock,
                mock_behavior=mock_behavior,
                config=backend_config,
                ds_fallback_route1=apply_ds_r1,
                workspace_dir=workspace_dir,
                rag_retriever=rag_retriever,
                graph_tool_dispatcher=graph_tool_dispatcher,
                graph_compiler=graph_compiler,
                graph_workspace_builder=graph_workspace_builder,
            )
        except Exception as exc:
            res = backends.BackendResult(
                raw_text="",
                prompt_tokens=0,
                completion_tokens=0,
                tool_calls=0,
                retrieved_refs=[],
                error_msg=backends.redact_secrets(f"unhandled backend exception: {exc}"),
            )

    model_latency_sec = time.monotonic() - t0
    finished_at = schemas.now_bjt_iso()
    total_latency_sec = round(prep_latency_sec + model_latency_sec, 3)

    prediction = _normalize_prediction(schemas.extract_json_prediction(res.raw_text))
    merged_refs = list(dict.fromkeys(res.retrieved_refs or []))
    effort = res.effort_override or default_effort
    ctx_chars = int(res.context_chars or 0)

    err = (res.error_msg or "").strip()
    if err:
        status = "timeout" if "timeout" in err.lower() else "error"
    elif prediction is None:
        status = "error"
        err = "json_parse_failed: model output did not contain a valid AgentPrediction JSON object"
    else:
        status = "ok"

    return schemas.RaceRunRecord(
        event_id=event_id,
        run_id=run_id,
        model_family=model_family,
        mode=mode,
        effort=effort,
        cutoff_ts=cutoff_ts,
        started_at=started_at,
        finished_at=finished_at,
        latency_sec=total_latency_sec,
        status=status,
        prediction=prediction,
        raw_output=res.raw_text,
        context_chars=ctx_chars,
        prompt_tokens=int(res.prompt_tokens or 0),
        completion_tokens=int(res.completion_tokens or 0),
        tool_calls=int(res.tool_calls or 0),
        retrieved_refs=merged_refs,
        error_msg=err,
    )


def run_race(
    event: Union[str, pathlib.Path, schemas.LiveEvent, Dict[str, Any]],
    models: Optional[Union[str, Sequence[str]]] = None,
    modes: Optional[Union[str, Sequence[str]]] = None,
    mock: bool = False,
    mock_behavior: Optional[Dict[str, Any]] = None,
    ds_fallback_route1: bool = False,
    timeout_fast: int = backends.DEFAULT_TIMEOUT_FAST,
    timeout_deep: int = backends.DEFAULT_TIMEOUT_DEEP,
    max_workers: Optional[int] = None,
    store_dir: Optional[Union[str, pathlib.Path]] = None,
    refresh_dashboard: bool = True,
    enqueue_evolution: bool = True,
    rag_retriever: Optional[Callable[..., Any]] = None,
    graph_compiler: Optional[Callable[..., Any]] = None,
    graph_tool_dispatcher: Optional[Callable[..., Any]] = None,
    graph_workspace_builder: Optional[Callable[..., Any]] = None,
    backend_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """针对单个事件执行全矩阵（或筛选子集）同起跑线并发赛跑并落盘。"""
    event_dict, src_event_file = _load_event_dict(event)
    event_id = str(event_dict.get("event_id") or "").strip()
    if not event_id:
        raise ValueError("LiveEvent missing non-empty 'event_id'")
    if not event_dict.get("detected_at"):
        event_dict["detected_at"] = schemas.now_bjt_iso()
    cutoff_ts = str(event_dict["detected_at"])

    entrants = select_entrants(models=models, modes=modes)
    if not entrants:
        raise ValueError(f"No entrants matched filter: models={models!r}, modes={modes!r}")

    sdir = pathlib.Path(store_dir) if store_dir is not None else schemas.STORE_DIR
    events_dir = sdir / "events"
    races_dir = sdir / "races"
    quotes_dir = sdir / "quotes"
    for d in (sdir, events_dir, races_dir, quotes_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 确保事件已存档于 store/events/<event_id>.json，供看板与复盘统一读取
    event_file = events_dir / f"{event_id}.json"
    if not event_file.exists():
        _atomic_write_json(event_file, event_dict)

    race_started_at = schemas.now_bjt_iso()
    active_modes = {mode for _, mode in entrants}

    # 1) 路线 2 准备阶段：
    #    - G1：空沙盒，零外设；
    #    - G2：CLI 选手各自生成独立 /tmp/live_eval_g2_ws_<id>/（写死 cutoff_ts 的 rag_query.py，无 graph/）；
    #          DeepSeek 走 FC search_rag（支持 --ds-fallback-route1 / 自动回退路线 1）；
    #    - G3：若存在 G3 CLI 选手（且非 mock 或显式注入了 builder），共享构建一次冻结只读图谱沙盒；
    #          DeepSeek 走 FC graph_ctx.tools_api（支持 --ds-fallback-route1 / 自动回退路线 1）；
    #    - G4：深度联网 Deep Research。
    g3_cli_ws_path: Optional[pathlib.Path] = None
    g3_cli_ws_owned = False
    g3_cli_ws_prep_sec = 0.0
    g3_cli_ws_error = ""
    has_g3_cli = any(mf in CLI_MODELS and md in ("G3", "G5") for mf, md in entrants)
    if has_g3_cli and (not mock or graph_workspace_builder is not None):
        try:
            g3_cli_ws_path, g3_meta = backends.build_g3_graph_workspace(
                cutoff_ts=cutoff_ts,
                snapshot_dir=event_dict.get("snapshot_dir"),
                workspace_builder=graph_workspace_builder,
            )
            g3_cli_ws_owned = bool(g3_meta.get("owned", False))
            g3_cli_ws_prep_sec = float(g3_meta.get("build_latency_sec") or 0.0)
        except Exception as exc:
            g3_cli_ws_error = backends.redact_secrets(f"G3 readonly graph workspace build failed: {exc}")

    # 为每个 (model_family, mode) 生成对应路线 2 Prompt（保证同模式下 CLI 选手收到一致指令）
    prompts_by_entrant: Dict[Tuple[str, str], str] = {}
    for mf, md in entrants:
        hint = backends.build_agentic_hint(mf, md)
        prompts_by_entrant[(mf, md)] = schemas.build_eval_prompt(event_dict, md, agentic_hint=hint)

    mode_meta_desc = {
        "G1": ("base", "none", 0.0, ""),
        "G2": (
            "route2_agentic_rag",
            "rag_query.py + deepseek_fc" + (" (ds_fallback_r1)" if ds_fallback_route1 else ""),
            0.0,
            "",
        ),
        "G3": (
            "route2_agentic_graph",
            "readonly_graph_ws + deepseek_fc" + (" (ds_fallback_r1)" if ds_fallback_route1 else ""),
            round(g3_cli_ws_prep_sec, 4),
            g3_cli_ws_error,
        ),
        "G5": ("graph_plus_live_web", "readonly_graph_ws + live_web", round(g3_cli_ws_prep_sec, 4), g3_cli_ws_error),
        "G4": ("deep_research_live_web", "live_web", 0.0, ""),
    }
    context_meta: Dict[str, Dict[str, Any]] = {}
    for md in ALL_MODES:
        if md not in active_modes:
            continue
        route_name, backend_desc, prep_lat, warn = mode_meta_desc[md]
        sample_prompt = next(prompts_by_entrant[(mf, m)] for mf, m in entrants if m == md)
        context_meta[md] = {
            "route": route_name,
            "backend": backend_desc,
            "latency_sec": prep_lat,
            "ds_fallback_route1": bool(ds_fallback_route1 and md in ("G2", "G3")),
            "g3_workspace_dir": str(g3_cli_ws_path) if (md in ("G3", "G5") and g3_cli_ws_path) else "",
            "prompt_chars": len(sample_prompt),
            "prompt_sha256": _sha256_text(sample_prompt),
            "warning": warn,
        }

    # 2) 使用 ThreadPoolExecutor 同秒并发拉起全部选手（赛后清理本场创建的临时冻结图谱沙盒）
    workers = max_workers if max_workers is not None else max(1, len(entrants))
    results_by_run_id: Dict[str, schemas.RaceRunRecord] = {}
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            future_map = {}
            for model_family, mode in entrants:
                run_id = f"{model_family}__{mode}"
                timeout_sec = timeout_deep if mode in ("G4", "G5") else timeout_fast
                is_g3_cli = (mode in ("G3", "G5") and model_family in CLI_MODELS)
                fut = executor.submit(
                    _run_single_entrant,
                    event=event_dict,
                    model_family=model_family,
                    mode=mode,
                    prompt=prompts_by_entrant[(model_family, mode)],
                    prep_latency_sec=g3_cli_ws_prep_sec if is_g3_cli else 0.0,
                    timeout_sec=timeout_sec,
                    mock=mock,
                    mock_behavior=mock_behavior,
                    backend_config=backend_config,
                    ds_fallback_route1=ds_fallback_route1,
                    workspace_dir=g3_cli_ws_path if is_g3_cli else None,
                    workspace_error=g3_cli_ws_error if is_g3_cli else "",
                    rag_retriever=rag_retriever,
                    graph_tool_dispatcher=graph_tool_dispatcher,
                    graph_compiler=graph_compiler,
                    graph_workspace_builder=graph_workspace_builder,
                )
                future_map[fut] = run_id

            for fut in concurrent.futures.as_completed(future_map):
                rid = future_map[fut]
                try:
                    rec = fut.result()
                except Exception as exc:
                    mf, md = rid.split("__", 1)
                    rec = schemas.RaceRunRecord(
                        event_id=event_id,
                        run_id=rid,
                        model_family=mf,
                        mode=md,
                        effort=backends.effort_label_for(mf, md, config=backend_config),
                        cutoff_ts=cutoff_ts,
                        started_at=race_started_at,
                        finished_at=schemas.now_bjt_iso(),
                        latency_sec=0.0,
                        status="error",
                        error_msg=backends.redact_secrets(f"executor exception: {exc}"),
                    )
                results_by_run_id[rid] = rec
    finally:
        if g3_cli_ws_owned and g3_cli_ws_path is not None:
            backends.cleanup_g3_graph_workspace(g3_cli_ws_path)

    ordered_runs = [results_by_run_id[f"{mf}__{md}"].to_dict() for mf, md in entrants]
    race_finished_at = schemas.now_bjt_iso()

    # 3) 落盘 store/races/<event_id>.json
    race_file = races_dir / f"{event_id}.json"
    race_payload: Dict[str, Any] = {
        "event_id": event_id,
        "cutoff_ts": cutoff_ts,
        "race_started_at": race_started_at,
        "race_finished_at": race_finished_at,
        "mock": bool(mock),
        "ds_fallback_route1": bool(ds_fallback_route1),
        "entrants_count": len(ordered_runs),
        "ok_count": sum(1 for r in ordered_runs if r["status"] == "ok"),
        "timeout_count": sum(1 for r in ordered_runs if r["status"] == "timeout"),
        "error_count": sum(1 for r in ordered_runs if r["status"] == "error"),
        "context_meta": context_meta,
        "event": event_dict,
        "runs": ordered_runs,
    }
    _atomic_write_json(race_file, race_payload)

    # 4) 赛跑落盘后：立即刷新看板 + 异步入队自演化（严格隔离，绝不污染本次赛跑）
    dashboard_file = ""
    if refresh_dashboard:
        try:
            if __package__:
                from . import dashboard as _dashboard
            else:
                from runners import dashboard as _dashboard  # type: ignore
            dash_path, _ = _dashboard.build_dashboard(store_dir=sdir)
            dashboard_file = str(dash_path)
        except Exception as exc:
            race_payload["dashboard_warning"] = str(exc)

    evolution_entry: Optional[Dict[str, Any]] = None
    if enqueue_evolution:
        evolution_entry = post_race_router.enqueue_for_evolution(
            event_dict,
            queue_path=sdir / "evolution_queue.jsonl",
            race_file=str(race_file),
            event_file=str(src_event_file or event_file),
        )

    race_payload["race_file"] = str(race_file)
    race_payload["dashboard_file"] = dashboard_file
    race_payload["evolution_entry"] = evolution_entry
    return race_payload


def _build_cli() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="多模型 × 多模式同起跑线并发赛跑调度器（G1/G2/G3/G4/G5 · 路线 2）")
    ap.add_argument("--event", required=True, help="LiveEvent JSON 文件路径")
    ap.add_argument(
        "--models",
        default=None,
        help="逗号分隔筛选模型子集，如 deepseek,hydrogen,codex_6luna,codex_63astra",
    )
    ap.add_argument(
        "--modes",
        default=None,
        help="逗号分隔筛选模式子集，如 G1,G2,G3,G4,G5",
    )
    ap.add_argument("--mock", action="store_true", help="启用零成本离线 Mock 赛跑")
    ap.add_argument(
        "--ds-fallback-route1",
        action="store_true",
        help="仅对 DeepSeek 在 G2/G3 显式跳过 Function Calling 直接回退路线 1 注入兜底（标记 effort=chat_fc_fallback_r1）",
    )
    ap.add_argument("--timeout-fast", type=int, default=backends.DEFAULT_TIMEOUT_FAST, help="G1/G2/G3 单选手超时秒数")
    ap.add_argument("--timeout-deep", type=int, default=backends.DEFAULT_TIMEOUT_DEEP, help="G4/G5 单选手超时秒数")
    ap.add_argument("--max-workers", type=int, default=None, help="并发线程数（默认等于参赛人数）")
    ap.add_argument("--store-dir", default=None, help="自定义 store 目录（默认 schemas.STORE_DIR）")
    ap.add_argument("--no-dashboard", action="store_true", help="跳过赛后刷新 dashboard.html")
    ap.add_argument("--no-evolution", action="store_true", help="跳过赛后入队 evolution_queue.jsonl")
    ap.add_argument("--dry-run-matrix", action="store_true", help="仅打印筛选后的参赛矩阵并退出")
    return ap


def main(argv: Optional[List[str]] = None) -> int:
    ap = _build_cli()
    args = ap.parse_args(argv)

    entrants = select_entrants(models=args.models, modes=args.modes)
    if args.dry_run_matrix:
        print(json.dumps([f"{m}__{md}" for m, md in entrants], ensure_ascii=False, indent=2))
        return 0

    result = run_race(
        event=args.event,
        models=args.models,
        modes=args.modes,
        mock=args.mock,
        ds_fallback_route1=args.ds_fallback_route1,
        timeout_fast=args.timeout_fast,
        timeout_deep=args.timeout_deep,
        max_workers=args.max_workers,
        store_dir=args.store_dir,
        refresh_dashboard=not args.no_dashboard,
        enqueue_evolution=not args.no_evolution,
    )

    summary = {
        "event_id": result["event_id"],
        "mock": result["mock"],
        "ds_fallback_route1": result["ds_fallback_route1"],
        "entrants": result["entrants_count"],
        "ok": result["ok_count"],
        "timeout": result["timeout_count"],
        "error": result["error_count"],
        "race_file": result["race_file"],
        "dashboard_file": result["dashboard_file"],
        "evolution_route": (result.get("evolution_entry") or {}).get("route", ""),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
