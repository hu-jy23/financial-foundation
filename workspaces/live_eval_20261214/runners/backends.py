"""三家模型后端统一适配器（DeepSeek API + Tavily G4 / Codex CLI / Hydrogen CLI）。

模式统一口径（G1 / G2 / G3 / G4 / G5，彻底移除旧 G0）：
- G1（裸 LLM / Base）：空临时目录 + 禁联网，仅事件原文；
- G2（同源 Hybrid RAG · 路线 2）：
  - Hydrogen (`agy -p`) & Codex (`codex exec`)：在独立临时沙盒 `/tmp/live_eval_g2_ws_<id>/`
    （绝对不含 `graph/`）中生成写死 `cutoff_ts` 的只读脚本 `rag_query.py`，Agent 自主多轮调用检索（禁联网）；
  - DeepSeek API：默认走 Multi-turn Function Calling（最多 5 轮）挂载 `search_rag(query)`，
    支持显式 `--ds-fallback-route1` 或 FC 报错/超轮次时**仅 DeepSeek 自动回退路线 1** 补跑并标记
    `effort="chat_fc_fallback_r1"`；
- G3（双层自演化图谱 · 路线 2）：
  - Hydrogen & Codex：懒加载 `graph_ctx.workspace_builder.build_readonly_graph_workspace`
    创建冻结只读图谱沙盒并将 `cwd` / `-C` 指向该目录，Agent 自主顺链翻图（禁联网）；
  - DeepSeek API：默认走 Multi-turn Function Calling（最多 5 轮）挂载 `graph_ctx.tools_api`
    三只读工具 `list_graph_nodes` / `read_fast_node` / `read_slow_node`，支持显式/自动回退路线 1；
- G4（Deep Research · 深度联网）：
  - DeepSeek（Tavily + `deepseek-reasoner`）、Hydrogen（`xhigh` + 联网）、Codex 6-Luna（`xhigh`/`max` + `web_search="live"`）。

- G5 共享 G3 的冻结图谱和预热专家，使用 G4 的推理与联网配置，DeepSeek 同轮挂载图谱和 Tavily。

所有适配器统一返回 `BackendResult`（前 6 项兼容旧契约，额外附带 `effort_override` 与 `context_chars`）：
    (raw_text, prompt_tokens, completion_tokens, tool_calls, retrieved_refs, error_msg, effort_override, context_chars)

安全红线：
- 严禁打印、记录或落盘任何 API Key；凭证仅运行时经 `schemas.load_secret()` 只读加载；
- 所有错误消息与 stderr 输出均经过 `redact_secrets()` 脱敏；
- G1/G2 绝不包含 `graph/` 目录；所有 RAG / 图谱检索工具硬编码锁定 `cutoff_ts`，杜绝 Agent 篡改截点。
"""
from __future__ import annotations

import copy
import dataclasses
import hashlib
import importlib
import inspect
import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple, Union

import requests

_LIVE_EVAL_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(_LIVE_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_LIVE_EVAL_ROOT))

import schemas  # noqa: E402

DEFAULT_TIMEOUT_FAST = 180   # G1 / G2 / G3 默认超时（秒；兼容路线 2 多轮查库/翻图）
DEFAULT_TIMEOUT_DEEP = 480   # G4/G5 Deep Research 默认超时（秒）

# 可集中调整的三家后端配置表
BACKEND_CONFIG: Dict[str, Any] = {
    "deepseek": {
        "base_url": "https://api.deepseek.com/chat/completions",
        # 严格单一基座模型对照：G1/G2/G3 与 G4 均固定为 deepseek-v4-pro，仅通过 thinking 开关控制思考深度
        "chat_model": os.environ.get("DEEPSEEK_BASE_MODEL", "deepseek-v4-pro"),
        "reasoner_model": os.environ.get("DEEPSEEK_BASE_MODEL", "deepseek-v4-pro"),
        "thinking_non_g4": {"type": "disabled"},
        "thinking_g4": {"type": "enabled"},
        "temperature": 0.2,
        "max_fc_rounds": 5,
        "fc_round_timeout_sec": 45.0,
        "max_tool_output_chars": 8000,
        "rag_top_k": 6,
        "rag_max_chars": 8000,
        "fallback_max_chars": 10000,
        "tavily_url": "https://api.tavily.com/search",
        "tavily_depth": "advanced",
        "tavily_max_results": 5,
        "max_queries": 3,
        "max_research_chars": 14000,
    },
    "codex": {
        "models": {
            "codex_6luna": os.environ.get("CODEX_MODEL_6LUNA", "gpt-6-luna"),
            "codex_63astra": os.environ.get("CODEX_MODEL_63ASTRA", "gpt-6.3-astra"),
        },
        "effort_non_g4": "low",
        # codex exec 实测接受 -c model_reasoning_effort="xhigh"（可按需改为 "max"）
        "effort_g4": os.environ.get("CODEX_G4_EFFORT", "xhigh"),
        # codex exec 实测通过 -c web_search="live" / "disabled" 控制联网搜索
        "search_non_g4": "disabled",
        "search_g4": "live",
        "sandbox": "read-only",
    },
    "hydrogen": {
        # 显式锁定 Hydrogen 模型，避免沿用 IDE 默认模型（可由 AGY_MODEL 覆盖）
        "model": os.environ.get("AGY_MODEL", ""),
        "model_non_g4": os.environ.get("AGY_MODEL_NON_G4", "gemini-4-hydrogen-low"),
        "model_g4": os.environ.get("AGY_MODEL_G4", "gemini-4-hydrogen-xhigh"),
        "effort_non_g4": "low",
        "effort_g4": "xhigh",
        "sandbox_non_g4": True,
        "disable_slash_commands": True,
    },
}

G1_ISOLATION_GUARD = (
    "【G1 裸模型沙箱与公平评测铁律】\n"
    "当前处于 G1 裸模型无联网隔离模式：严禁调用任何联网搜索、网页抓取、本地文件读取或终端命令工具；"
    "仅依据本提示词内给出的事件原文与你的先验知识直接输出合法 JSON 代码块。\n\n"
)

G2_CLI_AGENTIC_HINT = (
    "当前工作目录已为你准备好只读同源历史语料检索脚本 `rag_query.py`（截点时间 `cutoff_ts` 已在脚本内硬性锁定，不可修改；"
    "严禁联网搜索，严禁读取或访问当前工作目录之外的任何文件或图谱）。\n"
    '你可以用 `python3 rag_query.py "<你的检索词>"` 多轮查询同源历史语料库（建议 2–4 次，'
    "核实事件主体、事前市场共识、最新预期修订与产业链传导），充分核实后输出最终 JSON。"
)

G3_CLI_AGENTIC_HINT = (
    "当前目录就是严格冻结于事件截点前的只读双层金融图谱（严禁联网搜索，严禁访问当前目录之外的任何文件）。\n"
    "请结合你已掌握的图谱设计结构与节点目录，自主查阅相关的 `50_recent/views/<节点>.md`、`10_concepts/` 和 `20_mechanisms/`，"
    "核实截点前最新活跃预期（区分已失效旧值）与传导关系后输出最终 JSON。"
)

G2_DEEPSEEK_FC_HINT = (
    "你已挂载只读同源历史语料检索工具 `search_rag(query)`（截点时间 `cutoff_ts` 已由系统硬性锁定，严禁联网）。\n"
    "请自主调用 `search_rag` 多轮查询同源历史语料库（建议 2–4 次，核实事件主体、事前市场预期与产业链传导），"
    "核实充分后直接输出最终 JSON。"
)

G3_DEEPSEEK_FC_HINT = (
    "你已挂载 3 个只读双层图谱工具：`list_graph_nodes`、`read_fast_node`、`read_slow_node`"
    "（截点时间 `cutoff_ts` 已由系统硬性锁定，严禁联网）。\n"
    "请结合你已掌握的图谱结构与全图节点目录，自主调用这 3 个工具查阅相关快层预期/主线（识别已失效旧预期）"
    "与慢层概念/传导机制（建议 2–5 次调用），核实充分后直接输出最终 JSON。"
)


G5_CLI_AGENTIC_HINT = (
    "只读查阅当前目录的 50_recent/views、10_concepts、20_mechanisms，禁止读取目录外文件。"
    "随后用联网搜索查证，打开原始来源。"
)
G5_DEEPSEEK_FC_HINT = (
    "先用 list_graph_nodes、read_fast_node、read_slow_node 查阅冻结图谱，再用 search_web 核验公开来源。"
)
WEB_TOOL = {
    "type": "function",
    "function": {
        "name": "search_web", "description": "Tavily 搜索公开网页，需核对发布时间",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}},
                       "required": ["query"], "additionalProperties": False},
    },
}


def build_agentic_hint(model_family: str, mode: str) -> str:
    """为路线 2（G2 / G3 / G5）按模型家族生成对应的 Agentic 自主查库/翻图指令。"""
    m = mode.upper()
    if m == "G2":
        return G2_DEEPSEEK_FC_HINT if model_family == "deepseek" else G2_CLI_AGENTIC_HINT
    if m == "G5":
        return G5_DEEPSEEK_FC_HINT if model_family == "deepseek" else G5_CLI_AGENTIC_HINT
    if m == "G3":
        return G3_DEEPSEEK_FC_HINT if model_family == "deepseek" else G3_CLI_AGENTIC_HINT
    return ""


class BackendResult(NamedTuple):
    """后端统一返回结果（前 6 项兼容旧契约，附带可选 effort_override 与 context_chars）。"""

    raw_text: str
    prompt_tokens: int
    completion_tokens: int
    tool_calls: int
    retrieved_refs: List[str]
    error_msg: str
    effort_override: str = ""
    context_chars: int = 0


_SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{10,}"),
    re.compile(r"tvly-[A-Za-z0-9_\-]{10,}"),
    re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._\-]{12,}"),
    re.compile(r'(?i)("api_key"\s*:\s*")[^"]+(")'),
    re.compile(r"(?i)(api[_-]?key\s*[=:]\s*)[^\s,;\"']+"),
]

_URL_RE = re.compile(r"https?://[^\s\"'<>)\]]+")
_RAG_REFS_LINE_RE = re.compile(r"\[RAG_REFS\]\s*([^\r\n\"}\\]+)")
_GRAPH_PATH_RE = re.compile(
    r"(?:00_start/catalog_index\.json|50_recent/views/[^\s\"'<>`)\]}]+\.md"
    r"|10_concepts/[^\s\"'<>`)\]}]+\.md|20_mechanisms/[^\s\"'<>`)\]}]+\.md)"
)


def redact_secrets(text: str, extra_secrets: Sequence[str] = ()) -> str:
    """对错误日志与 stderr 做脱敏，确保绝不泄露任何 API Key。"""
    if not text:
        return ""
    out = str(text)
    for sec in extra_secrets:
        if sec and len(sec) >= 6:
            out = out.replace(sec, "[REDACTED]")
    out = _SECRET_PATTERNS[0].sub("sk-[REDACTED]", out)
    out = _SECRET_PATTERNS[1].sub("tvly-[REDACTED]", out)
    out = _SECRET_PATTERNS[2].sub(r"\1[REDACTED]", out)
    out = _SECRET_PATTERNS[3].sub(r"\1[REDACTED]\2", out)
    out = _SECRET_PATTERNS[4].sub(r"\1[REDACTED]", out)
    return out


def default_timeout_for_mode(mode: str) -> int:
    return DEFAULT_TIMEOUT_DEEP if mode.upper() in ("G4", "G5") else DEFAULT_TIMEOUT_FAST


def effort_label_for(
    model_family: str,
    mode: str,
    config: Optional[Dict[str, Any]] = None,
    ds_fallback_route1: bool = False,
) -> str:
    """返回写入 RaceRunRecord.effort 的标准强度/路线标签。"""
    cfg = config or BACKEND_CONFIG
    m = mode.upper()
    if model_family == "deepseek":
        if m in ("G4", "G5"):
            return "reasoner"
        if m in ("G2", "G3"):
            return "chat_fc_fallback_r1" if ds_fallback_route1 else "chat_fc"
        return "chat"
    if model_family == "hydrogen":
        hcfg = cfg.get("hydrogen", BACKEND_CONFIG["hydrogen"])
        return str(hcfg["effort_g4"] if m in ("G4", "G5") else hcfg["effort_non_g4"])
    if model_family.startswith("codex"):
        ccfg = cfg.get("codex", BACKEND_CONFIG["codex"])
        return str(ccfg["effort_g4"] if m in ("G4", "G5") else ccfg["effort_non_g4"])
    return "low"


def _dedup_preserve_order(items: Sequence[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for x in items:
        s = str(x or "").strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def _call_with_accepted_kwargs(fn: Callable[..., Any], *pos_args: Any, **kwargs: Any) -> Any:
    """按目标函数签名自动适配关键字参数，兼容并行开发模块的细微签名差异。"""
    sig = inspect.signature(fn)
    params = sig.parameters
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    if has_var_kw:
        return fn(*pos_args, **kwargs)
    filtered = {k: v for k, v in kwargs.items() if k in params}
    return fn(*pos_args, **filtered)


def _safe_rmtree(path: Union[str, pathlib.Path]) -> None:
    """清理临时沙盒目录（先恢复只读文件写权限，确保 0o555/0o444 脚本也能无报错删除）。"""
    p = pathlib.Path(path)
    if not p.exists():
        return

    def _on_exc(func: Callable[..., Any], fpath: str, _exc: Any) -> None:
        try:
            os.chmod(fpath, stat.S_IRWXU)
            parent = os.path.dirname(fpath)
            if parent:
                os.chmod(parent, stat.S_IRWXU)
            func(fpath)
        except OSError:
            pass

    shutil.rmtree(p, onerror=_on_exc)


def _extract_refs_from_text(text: str) -> List[str]:
    """从 CLI 工具输出中提取 URL、RAG 文档 ID 以及图谱节点相对路径。"""
    if not text:
        return []
    refs: List[str] = []
    refs.extend(_URL_RE.findall(text))
    for m in _RAG_REFS_LINE_RE.finditer(text):
        for tok in m.group(1).split(","):
            t = tok.strip().strip("\"'`")
            if t and t != "(none)":
                refs.append(t)
    refs.extend(_GRAPH_PATH_RE.findall(text))
    return _dedup_preserve_order(refs)


def _extract_refs_from_obj(obj: Any) -> List[str]:
    """递归遍历 JSON 对象中的字符串字段提取 refs，避免把 JSON 引号/括号误纳入。"""
    refs: List[str] = []
    if isinstance(obj, str):
        return _extract_refs_from_text(obj)
    if isinstance(obj, dict):
        for v in obj.values():
            refs.extend(_extract_refs_from_obj(v))
    elif isinstance(obj, list):
        for item in obj:
            refs.extend(_extract_refs_from_obj(item))
    return _dedup_preserve_order(refs)


def _build_rag_query_from_event(event: Optional[Dict[str, Any]], prompt: str = "") -> str:
    ev = event or {}
    title = str(ev.get("title") or "").strip()
    body = str(ev.get("body") or "").strip()
    nodes = [str(n).strip() for n in (ev.get("candidate_nodes") or []) if str(n).strip()]
    parts = [p for p in (title, " ".join(nodes[:5]), body[:320]) if p]
    if parts:
        return "\n".join(parts)
    return (prompt or "").strip()[:320] or "财经突发事件 预期 共识"


def _extract_context_bundle(raw: Any, default_backend: str) -> Tuple[str, List[str], float, str]:
    """统一解析 rag.retriever.retrieve / graph_ctx.compiler.compile_context 返回值。"""
    if raw is None:
        return "", [], 0.0, default_backend
    if isinstance(raw, str):
        return raw, [], 0.0, default_backend
    if dataclasses.is_dataclass(raw):
        raw = dataclasses.asdict(raw)
    if isinstance(raw, dict):
        ctx = str(
            raw.get("context_text")
            or raw.get("context")
            or raw.get("context_block")
            or raw.get("text")
            or ""
        )
        refs_raw = raw.get("refs") or raw.get("retrieved_refs") or raw.get("nodes") or raw.get("hit_nodes") or []
        refs = [str(x).strip() for x in refs_raw if str(x).strip()] if isinstance(refs_raw, list) else []
        lat = float(raw.get("latency_sec") or 0.0)
        backend = str(raw.get("backend") or default_backend)
        return ctx, refs, lat, backend
    ctx = str(
        getattr(raw, "context_text", "")
        or getattr(raw, "context", "")
        or getattr(raw, "text", "")
        or ""
    )
    refs_raw = getattr(raw, "refs", None) or getattr(raw, "nodes", None) or []
    refs = [str(x).strip() for x in refs_raw if str(x).strip()]
    lat = float(getattr(raw, "latency_sec", 0.0) or 0.0)
    backend = str(getattr(raw, "backend", default_backend) or default_backend)
    return ctx, refs, lat, backend


# =============================================================================
# 路线 2 沙盒构造器：G2（固定 cutoff_ts 的只读 RAG 沙盒） & G3（冻结只读图谱沙盒）
# =============================================================================

_RAG_QUERY_SCRIPT_TEMPLATE = '''#!{preferred_python_shebang}
"""G2 路线 2 只读同源 RAG 检索包装脚本（cutoff_ts 由评测框架硬性锁定，严禁篡改）。"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request

LOCKED_CUTOFF_TS = {locked_cutoff_literal}
EXCLUDED_SOURCE_ID = {excluded_literal}
LIVE_EVAL_ROOT = {live_eval_root_literal}
SERVER_URL = {server_url_literal}
PREFERRED_PYTHON = {preferred_python_literal}
DEFAULT_TOP_K = {default_top_k}
DEFAULT_MAX_CHARS = {default_max_chars}

if (
    not SERVER_URL
    and PREFERRED_PYTHON
    and os.path.exists(PREFERRED_PYTHON)
    and os.path.realpath(sys.executable) != os.path.realpath(PREFERRED_PYTHON)
):
    os.execv(PREFERRED_PYTHON, [PREFERRED_PYTHON, *sys.argv])


def _reject_cutoff_override(argv: list[str]) -> None:
    for arg in argv:
        low = arg.strip().lower()
        if low in ("--cutoff", "--cutoff-ts", "-cutoff") or low.startswith(("--cutoff=", "--cutoff-ts=")):
            sys.stderr.write("ERROR: cutoff_ts is strictly locked by evaluation harness and cannot be overridden.\\n")
            raise SystemExit(2)


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    _reject_cutoff_override(raw_argv)

    parser = argparse.ArgumentParser(
        description="只读查询截点时间之前的同源历史语料库（cutoff_ts 已硬性锁定）。"
    )
    parser.add_argument("query_parts", nargs="*", help="检索词（可传入单引号/双引号字符串或多个词）")
    parser.add_argument("--query", "-q", dest="query_opt", default="", help="显式指定检索词")
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K, help="返回片段数（1-12）")
    parser.add_argument("--max-chars", type=int, default=DEFAULT_MAX_CHARS, help="返回最大字符数（500-12000）")
    parser.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出")
    args = parser.parse_args(raw_argv)

    query = (args.query_opt or " ".join(args.query_parts)).strip()
    if not query:
        sys.stderr.write("Usage: python3 rag_query.py \\"<你的检索词>\\"\\n")
        return 2

    top_k = max(1, min(12, int(args.top_k)))
    max_chars = max(500, min(12000, int(args.max_chars)))

    if SERVER_URL:
        payload = json.dumps({{"query": query, "top_k": top_k, "max_chars": max_chars}}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(SERVER_URL, data=payload, headers={{"Content-Type": "application/json"}})
        with urllib.request.urlopen(req, timeout=45) as resp:
            res = json.loads(resp.read().decode("utf-8"))
    else:
        if LIVE_EVAL_ROOT not in sys.path:
            sys.path.insert(0, LIVE_EVAL_ROOT)
        from rag import retriever  # noqa: E402
        res = retriever.retrieve(
            query=query,
            cutoff_ts=LOCKED_CUTOFF_TS, exclude_source_id=EXCLUDED_SOURCE_ID,
            top_k=top_k,
            max_chars=max_chars,
        )
    if args.as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    refs = res.get("refs") or []
    hits = res.get("hits") or []
    backend = res.get("backend") or "unknown"
    ctx = res.get("context_text") or "（截点前无命中历史语料片段）"
    print(f"[RAG_META] cutoff_ts={{LOCKED_CUTOFF_TS}} backend={{backend}} hits={{len(hits)}}")
    print(f"[RAG_REFS] {{', '.join(str(r) for r in refs) if refs else '(none)'}}")
    print(ctx)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


def _default_tmp_root(base_dir: Optional[str] = None) -> str:
    if base_dir:
        return base_dir
    if os.path.isdir("/tmp"):
        return "/tmp"
    return tempfile.gettempdir()


class _LocalRagServer:
    """单次 G2 运行专用的本机回环只读检索服务（宿主侧锁死 cutoff_ts，沙盒零依赖纯 stdlib 访问）。"""

    def __init__(self, cutoff_ts: str, exclude_source_id: Optional[str] = None) -> None:
        import http.server
        import threading

        self.cutoff_ts = str(cutoff_ts or "").strip() or schemas.now_bjt_iso()
        self.exclude_source_id = exclude_source_id
        self.call_count = 0
        self.refs: List[str] = []
        self._lock = threading.Lock()
        parent = self

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                try:
                    ln = int(self.headers.get("Content-Length", "0"))
                    body = json.loads(self.rfile.read(ln).decode("utf-8"))
                    q = str(body.get("query") or "").strip()
                    tk = max(1, min(12, int(body.get("top_k") or 6)))
                    mc = max(500, min(12000, int(body.get("max_chars") or 8000)))
                    from rag import retriever as _rag_ret
                    res = _rag_ret.retrieve(query=q, cutoff_ts=parent.cutoff_ts, exclude_source_id=parent.exclude_source_id, top_k=tk, max_chars=mc)
                    with parent._lock:
                        parent.call_count += 1
                        for rf in (res.get("refs") or []):
                            if rf:
                                parent.refs.append(str(rf))
                    data = json.dumps(res, ensure_ascii=False).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(data)
                except Exception as exc:
                    err = json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8")
                    self.send_response(500)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(err)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        self._srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.port = int(self._srv.server_address[1])
        self.url = f"http://127.0.0.1:{self.port}/query"
        self._thread = threading.Thread(target=self._srv.serve_forever, daemon=True)
        self._thread.start()

    def close(self) -> None:
        try:
            self._srv.shutdown()
            self._srv.server_close()
        except Exception:
            pass


def build_g2_rag_workspace(
    cutoff_ts: str,
    *,
    live_eval_root: Optional[pathlib.Path] = None,
    default_top_k: int = 6,
    default_max_chars: int = 8000,
    base_dir: Optional[str] = None,
    server_url: str = "",
    exclude_source_id: Optional[str] = None,
) -> pathlib.Path:
    """创建 G2 独立临时沙盒 `/tmp/live_eval_g2_ws_<id>/`（绝对不含 `graph/`），
    仅写入硬编码 `cutoff_ts` 的只读 CLI 脚本 `rag_query.py`。
    """
    locked_cutoff = str(cutoff_ts or "").strip() or schemas.now_bjt_iso()
    root_path = pathlib.Path(live_eval_root or _LIVE_EVAL_ROOT).resolve()
    ws_dir = pathlib.Path(
        tempfile.mkdtemp(prefix="live_eval_g2_ws_", dir=_default_tmp_root(base_dir))
    )
    script_content = _RAG_QUERY_SCRIPT_TEMPLATE.format(
        preferred_python_shebang="/usr/bin/env python3" if server_url else sys.executable,
        preferred_python_literal=json.dumps("" if server_url else sys.executable, ensure_ascii=False),
        server_url_literal=json.dumps(str(server_url or ""), ensure_ascii=False),
        excluded_literal=repr(exclude_source_id),
        locked_cutoff_literal=json.dumps(locked_cutoff, ensure_ascii=False),
        live_eval_root_literal=json.dumps(str(root_path), ensure_ascii=False),
        default_top_k=int(default_top_k),
        default_max_chars=int(default_max_chars),
    )
    script_path = ws_dir / "rag_query.py"
    script_path.write_text(script_content, encoding="utf-8")
    # 设为只读可执行（0o555），防止沙盒内 Agent 篡改 LOCKED_CUTOFF_TS
    try:
        os.chmod(script_path, 0o555)
    except OSError:
        pass
    return ws_dir


def _extract_workspace_path(raw: Any) -> Tuple[pathlib.Path, Dict[str, Any]]:
    meta: Dict[str, Any] = {}
    if isinstance(raw, (str, pathlib.Path)):
        return pathlib.Path(raw).resolve(), meta
    if dataclasses.is_dataclass(raw):
        raw = dataclasses.asdict(raw)
    if isinstance(raw, dict):
        meta = dict(raw)
        for key in ("workspace_dir", "workspace_path", "path", "root", "dir"):
            val = raw.get(key)
            if val:
                return pathlib.Path(str(val)).resolve(), meta
        raise ValueError(f"build_readonly_graph_workspace dict missing path key: {list(raw.keys())}")
    for attr in ("workspace_dir", "workspace_path", "path", "root", "dir"):
        val = getattr(raw, attr, None)
        if val:
            return pathlib.Path(str(val)).resolve(), meta
    raise TypeError(f"Unsupported workspace return type: {type(raw)!r}")


def build_g3_graph_workspace(
    cutoff_ts: str,
    *,
    snapshot_dir: Optional[str] = None,
    workspace_builder: Optional[Callable[..., Any]] = None,
) -> Tuple[pathlib.Path, Dict[str, Any]]:
    """懒加载调用 `graph_ctx.workspace_builder.build_readonly_graph_workspace` 创建 G3 冻结只读图谱沙盒。"""
    t0 = time.monotonic()
    builder = workspace_builder
    used_default_builder = builder is None
    if builder is None:
        mod = importlib.import_module("graph_ctx.workspace_builder")
        builder = getattr(mod, "build_readonly_graph_workspace")

    snap = str(snapshot_dir).strip() if snapshot_dir else None
    raw = _call_with_accepted_kwargs(
        builder,
        cutoff_ts=str(cutoff_ts),
        snapshot_dir=snap,
    )
    ws_path, meta = _extract_workspace_path(raw)
    if not ws_path.exists() or not ws_path.is_dir():
        raise FileNotFoundError(f"G3 readonly graph workspace does not exist or is not a dir: {ws_path}")
    meta["build_latency_sec"] = round(time.monotonic() - t0, 4)
    meta["workspace_dir"] = str(ws_path)
    # 仅对默认 workspace_builder 生成的标准临时沙盒（graph_sandbox_*）标记自动清理权
    meta["owned"] = bool(used_default_builder and ws_path.name.startswith("graph_sandbox_"))
    return ws_path, meta


def cleanup_g3_graph_workspace(workspace_path: Union[str, pathlib.Path]) -> None:
    """安全清理 G3 只读冻结图谱临时沙盒（优先调用 graph_ctx.workspace_builder.cleanup_graph_workspace）。"""
    p = pathlib.Path(workspace_path)
    if not p.exists():
        return
    try:
        mod = importlib.import_module("graph_ctx.workspace_builder")
        fn = getattr(mod, "cleanup_graph_workspace", None)
        if callable(fn):
            fn(p)
            return
    except Exception:
        pass
    _safe_rmtree(p)


# =============================================================================
# CLI 可执行文件定位与命令构造（便于单测断言参数准确性）
# =============================================================================

def find_codex_bin() -> str:
    if os.environ.get("CODEX_BIN"):
        return os.environ["CODEX_BIN"]
    found = shutil.which("codex")
    if found:
        return found
    candidates = [
        pathlib.Path.home() / ".npm-global/bin/codex",
        pathlib.Path.home() / ".local/lib/node-v22.22.1-linux-x64/bin/codex",
        pathlib.Path("/usr/local/bin/codex"),
    ]
    for cand in candidates:
        if cand.exists():
            return str(cand)
    raise FileNotFoundError("找不到 codex 可执行文件；请安装 codex 或设置环境变量 CODEX_BIN")


def find_agy_bin() -> str:
    if os.environ.get("AGY_BIN"):
        return os.environ["AGY_BIN"]
    found = shutil.which("agy")
    if found:
        return found
    candidates = [
        pathlib.Path.home() / ".local/bin/agy",
        pathlib.Path("/usr/local/bin/agy"),
    ]
    for cand in candidates:
        if cand.exists():
            return str(cand)
    raise FileNotFoundError("找不到 agy 可执行文件；请安装 agy 或设置环境变量 AGY_BIN")


def build_codex_command(
    model_family: str,
    mode: str,
    tmp_cwd: str,
    tmp_out: str,
    codex_bin: str = "codex",
    config: Optional[Dict[str, Any]] = None,
    fork_session_id: Optional[str] = None,
) -> List[str]:
    """构造 `codex exec`（或 `codex exec fork <sid>`）无头命令行（G1/G2/G3 严禁联网；G4/G5 开启 `web_search="live"`）。"""
    cfg = (config or BACKEND_CONFIG).get("codex", BACKEND_CONFIG["codex"])
    m = mode.upper()
    models_map = cfg.get("models", BACKEND_CONFIG["codex"]["models"])
    model_name = models_map.get(model_family, model_family)
    search_mode = cfg["search_g4"] if m in ("G4", "G5") else cfg["search_non_g4"]
    effort = cfg["effort_g4"] if m in ("G4", "G5") else cfg["effort_non_g4"]
    sandbox = cfg.get("sandbox", "read-only")

    if fork_session_id:
        return [
            codex_bin,
            "exec",
            "-s",
            sandbox,
            "-C",
            tmp_cwd,
            "fork",
            "--skip-git-repo-check",
            "--ephemeral",
            "--json",
            "-o",
            tmp_out,
            "-c",
            f'web_search="{search_mode}"',
            "-c",
            f'model_reasoning_effort="{effort}"',
            "-m",
            model_name,
            fork_session_id,
            "-",
        ]

    return [
        codex_bin,
        "exec",
        "--skip-git-repo-check",
        "--ephemeral",
        "--json",
        "-s",
        sandbox,
        "-C",
        tmp_cwd,
        "-o",
        tmp_out,
        "-c",
        f'web_search="{search_mode}"',
        "-c",
        f'model_reasoning_effort="{effort}"',
        "-m",
        model_name,
        "-",
    ]


def build_hydrogen_command(
    mode: str,
    timeout_sec: int,
    agy_bin: str = "agy",
    config: Optional[Dict[str, Any]] = None,
    prompt_text: Optional[str] = None,
    add_dirs: Optional[Sequence[str]] = None,
) -> List[str]:
    """构造 `agy -p` 无头命令行（注意：agy 的 `-p` 必须携带 prompt 文本参数，放在标志末尾）。"""
    cfg = (config or BACKEND_CONFIG).get("hydrogen", BACKEND_CONFIG["hydrogen"])
    m = mode.upper()
    effort = cfg["effort_g4"] if m in ("G4", "G5") else cfg["effort_non_g4"]
    cmd = [
        agy_bin,
        "--effort",
        str(effort),
        "--output-format",
        "stream-json",
    ]
    if cfg.get("disable_slash_commands", True):
        cmd.append("--disable-slash-commands")
    cmd += ["--print-timeout", f"{max(1, int(timeout_sec))}s"]
    if m == "G2":
        # G2 沙盒仅含只读 rag_query.py（通过本机回环只读检索服务访问 RAG，零图谱/零密钥暴露）
        cmd.append("--dangerously-skip-permissions")
    elif m in ("G3", "G4", "G5"):
        # 非交互模式下自动批准只读读图/联网工具，避免阻塞审批
        cmd += ["--mode", "auto"]
    # 注意：G2 的 rag_query.py 需访问本地 rag.sqlite 与智谱向量 API，G1/G3 保持 --sandbox 强隔离
    if m in ("G1", "G3") and cfg.get("sandbox_non_g4", True):
        cmd.append("--sandbox")
    for ad in (add_dirs or []):
        if str(ad).strip():
            cmd += ["--add-dir", str(ad)]
    model_override = str(
        cfg.get("model")
        or (cfg.get("model_g4") if m in ("G4", "G5") else cfg.get("model_non_g4"))
        or ""
    ).strip()
    if model_override:
        cmd += ["--model", model_override]
    cmd.append("-p")
    if prompt_text is not None:
        cmd.append(prompt_text)
    return cmd


# =============================================================================
# Backend 1 · DeepSeek API
#   - G1: deepseek-chat（裸 LLM）
#   - G2: deepseek-chat + FC search_rag(query)（最多 5 轮；支持显式/自动回退路线 1）
#   - G3: deepseek-chat + FC graph_ctx.tools_api（最多 5 轮；支持显式/自动回退路线 1）
#   - G4: Tavily + deepseek-reasoner
# =============================================================================

DEEPSEEK_G2_TOOLS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_rag",
            "description": (
                "检索截点时间之前的同源历史财经语料库（华尔街见闻VIP深度研报、免费深文与实时快讯）。"
                "时间截点已由系统硬性锁定，不可修改。可按关键词、主体与产业链主题多次调用（建议 2–4 次）。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "中英文检索词，例如 '甲骨文 OCI 资本开支 预期' 或 'CoreWeave GPU 租赁 债务成本'",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "返回最相关语料片段数（默认 6，范围 1–10）",
                    },
                },
                "required": ["query"],
            },
        },
    }
]

DEEPSEEK_G3_TOOLS_DEFAULT: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_graph_nodes",
            "description": (
                "按中英文关键词、别名或股票/商品代码检索冻结双层金融图谱的慢层概念与机制节点（截点已锁定，零未来泄漏）。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {
                        "type": "string",
                        "description": "中英文关键词、公司名、Ticker 或别名（留空列出热门活跃节点）",
                    },
                    "node_type": {
                        "type": "string",
                        "enum": ["", "concept", "mechanism"],
                        "description": "节点类型过滤：'' 全部，'concept' 仅概念/标的，'mechanism' 仅传导机制",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "最多返回节点数（默认 20）",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_fast_node",
            "description": (
                "读取指定节点在截点之前的快层状态卡片（50_recent）：含最新活跃非日历预期、"
                "已失效/被替代的旧预期警示、主导/博弈主线（claims）与近期冲击事件（shocks）。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "node_name": {
                        "type": "string",
                        "description": "节点中文名、ID 或别名，例如 '甲骨文' / 'CoreWeave' / '黄金'",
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
                "读取指定节点或传导机制在截点之前的慢层结构文档（10_concepts / 20_mechanisms），"
                "获取核心定义、传导机制与 1–2 跳关联标的。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "node_name": {
                        "type": "string",
                        "description": "概念或机制节点名/ID，例如 '甲骨文' / '数据中心' / 'M-TECH-01'",
                    },
                    "max_chars": {
                        "type": "integer",
                        "description": "返回正文摘要的最大字符数（默认 4000）",
                    },
                },
                "required": ["node_name"],
            },
        },
    },
]


def _load_g3_tool_schemas() -> List[Dict[str, Any]]:
    """优先从 `graph_ctx.tools_api` 懒加载只读工具 OpenAI Schema（`TOOL_SCHEMAS`），不可用时回退内置标准 3 工具定义。"""
    try:
        mod = importlib.import_module("graph_ctx.tools_api")
        for attr in ("TOOL_SCHEMAS", "OPENAI_TOOLS", "OPENAI_TOOLS_SCHEMA", "GRAPH_TOOLS_SCHEMA", "TOOLS_SCHEMA", "TOOLS"):
            val = getattr(mod, attr, None)
            if isinstance(val, list) and val:
                return copy.deepcopy(val)
        for attr in ("get_openai_tools", "get_tools_schema", "get_tool_definitions"):
            fn = getattr(mod, attr, None)
            if callable(fn):
                res = fn()
                if isinstance(res, list) and res:
                    return copy.deepcopy(res)
    except Exception:
        pass
    return copy.deepcopy(DEEPSEEK_G3_TOOLS_DEFAULT)


def _deepseek_post_chat_raw(
    api_key: str,
    model: str,
    messages: List[Dict[str, Any]],
    timeout_sec: float,
    temperature: Optional[float] = 0.2,
    base_url: str = "https://api.deepseek.com/chat/completions",
    tools: Optional[List[Dict[str, Any]]] = None,
    tool_choice: Optional[Any] = None,
    thinking: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], int, int, str]:
    """调用 DeepSeek Chat Completions API，返回 (message_dict, prompt_tokens, completion_tokens, err)。"""
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload: Dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": False,
    }
    thinking_enabled = isinstance(thinking, dict) and str(thinking.get("type") or "").lower() == "enabled"
    if thinking is not None:
        payload["thinking"] = thinking
    if temperature is not None and "reasoner" not in model and not thinking_enabled:
        payload["temperature"] = temperature
    if tools:
        payload["tools"] = tools
        if tool_choice is not None:
            payload["tool_choice"] = tool_choice

    try:
        resp = requests.post(
            base_url,
            headers=headers,
            json=payload,
            timeout=max(5.0, float(timeout_sec)),
        )
    except requests.Timeout:
        return {}, 0, 0, f"timeout calling deepseek ({model}) after {int(timeout_sec)}s"
    except requests.RequestException as exc:
        return {}, 0, 0, redact_secrets(f"deepseek request error: {exc}", [api_key])

    if resp.status_code != 200:
        body_preview = redact_secrets(resp.text[:500], [api_key])
        return {}, 0, 0, f"deepseek HTTP {resp.status_code}: {body_preview}"

    try:
        data = resp.json()
    except Exception as exc:
        return {}, 0, 0, f"deepseek invalid JSON response: {exc}"

    choices = data.get("choices") or []
    msg = (choices[0].get("message") or {}) if choices else {}
    if not isinstance(msg, dict):
        msg = {}
    usage = data.get("usage") or {}
    pt = int(usage.get("prompt_tokens") or 0)
    ct = int(usage.get("completion_tokens") or 0)
    return msg, pt, ct, ""


def _deepseek_post_chat(
    api_key: str,
    model: str,
    messages: List[Dict[str, Any]],
    timeout_sec: float,
    temperature: Optional[float] = 0.2,
    base_url: str = "https://api.deepseek.com/chat/completions",
    thinking: Optional[Dict[str, Any]] = None,
) -> Tuple[str, int, int, str]:
    """调用 DeepSeek Chat Completions API（纯文本便捷封装）。"""
    msg, pt, ct, err = _deepseek_post_chat_raw(
        api_key=api_key,
        model=model,
        messages=messages,
        timeout_sec=timeout_sec,
        temperature=temperature,
        base_url=base_url,
        thinking=thinking,
    )
    if err:
        return "", pt, ct, err
    content = str(msg.get("content") or "")
    if not content and msg.get("reasoning_content"):
        content = str(msg.get("reasoning_content") or "")
    return content, pt, ct, ""


def _invoke_rag_retrieve(
    query: str,
    cutoff_ts: str,
    top_k: int = 6,
    max_chars: int = 8000,
    rag_retriever: Optional[Callable[..., Any]] = None,
    exclude_source_id: Optional[str] = None,
) -> Tuple[str, List[str]]:
    """执行一次严格锁定 `cutoff_ts` 的同源 RAG 检索。"""
    fn = rag_retriever
    if fn is None:
        mod = importlib.import_module("rag.retriever")
        fn = getattr(mod, "retrieve")
    raw = _call_with_accepted_kwargs(
        fn,
        query=query, exclude_source_id=exclude_source_id,
        cutoff_ts=cutoff_ts,
        top_k=top_k,
        max_chars=max_chars,
    )
    ctx, refs, _lat, _backend = _extract_context_bundle(raw, "rag.retriever")
    return ctx, refs


def _invoke_graph_compile(
    event: Dict[str, Any],
    cutoff_ts: str,
    max_chars: int = 10000,
    graph_compiler: Optional[Callable[..., Any]] = None,
) -> Tuple[str, List[str]]:
    """执行一次严格锁定 `cutoff_ts` 的路线 1 双层图谱编译（仅用于 DeepSeek G3 回退兜底）。"""
    fn = graph_compiler
    if fn is None:
        mod = importlib.import_module("graph_ctx.compiler")
        fn = getattr(mod, "compile_context")
    cutoff_date = cutoff_ts[:10] if len(cutoff_ts) >= 10 else ""
    snapshot_dir = str(event.get("snapshot_dir") or "") or None
    raw = _call_with_accepted_kwargs(
        fn,
        event=event,
        cutoff_ts=cutoff_ts,
        cutoff_date=cutoff_date,
        snapshot_dir=snapshot_dir,
        max_chars=max_chars,
    )
    ctx, refs, _lat, _backend = _extract_context_bundle(raw, "graph_ctx.compiler")
    return ctx, refs


def _invoke_graph_tool(
    tool_name: str,
    arguments: Dict[str, Any],
    cutoff_ts: str,
    snapshot_dir: Optional[str] = None,
    graph_tool_dispatcher: Optional[Callable[..., Any]] = None,
) -> Tuple[str, List[str]]:
    """调用 `graph_ctx.tools_api.dispatch_graph_tool` 执行 G3 只读图谱工具（强制硬传 `cutoff_ts`）。"""
    fn = graph_tool_dispatcher
    if fn is None:
        mod = importlib.import_module("graph_ctx.tools_api")
        fn = getattr(mod, "dispatch_graph_tool")

    # 剥离模型可能擅自传入的任何时间截点参数，彻底杜绝越权篡改
    safe_args = {
        k: v
        for k, v in (arguments or {}).items()
        if str(k).lower() not in ("cutoff", "cutoff_ts", "cutoff_date", "as_of", "snapshot_dir")
    }

    sig = inspect.signature(fn)
    params = list(sig.parameters.values())
    param_names = {p.name for p in params}
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params)

    kwargs: Dict[str, Any] = {}
    pos: List[Any] = []

    if "tool_name" in param_names:
        kwargs["tool_name"] = tool_name
    elif "name" in param_names:
        kwargs["name"] = tool_name
    elif "fn_name" in param_names:
        kwargs["fn_name"] = tool_name
    else:
        pos.append(tool_name)

    if "arguments" in param_names:
        kwargs["arguments"] = safe_args
    elif "args" in param_names:
        kwargs["args"] = safe_args
    elif "params" in param_names:
        kwargs["params"] = safe_args
    elif "tool_args" in param_names:
        kwargs["tool_args"] = safe_args
    else:
        pos.append(safe_args)

    if "cutoff_ts" in param_names or has_var_kw:
        kwargs["cutoff_ts"] = cutoff_ts
    elif "cutoff" in param_names:
        kwargs["cutoff"] = cutoff_ts
    elif len(pos) == 2 and len(params) >= 3:
        pos.append(cutoff_ts)

    if snapshot_dir and ("snapshot_dir" in param_names or has_var_kw):
        kwargs["snapshot_dir"] = snapshot_dir

    raw = fn(*pos, **kwargs)

    refs: List[str] = []
    parsed_obj: Optional[Dict[str, Any]] = None
    if isinstance(raw, str):
        text = raw
        refs.extend(_extract_refs_from_text(text))
        try:
            cand = json.loads(raw)
            if isinstance(cand, dict):
                parsed_obj = cand
        except Exception:
            pass
    elif isinstance(raw, dict):
        parsed_obj = raw
        text = json.dumps(raw, ensure_ascii=False)
    else:
        text = str(raw)

    if isinstance(parsed_obj, dict):
        for rk in ("refs", "retrieved_refs", "nodes", "node", "node_name", "name", "path", "rel_path"):
            val = parsed_obj.get(rk)
            if isinstance(val, str) and val.strip():
                refs.append(val.strip())
            elif isinstance(val, list):
                for item in val[:10]:
                    if isinstance(item, str) and item.strip():
                        refs.append(item.strip())
                    elif isinstance(item, dict) and (item.get("name") or item.get("id")):
                        refs.append(str(item.get("name") or item.get("id")))

    # 若调用读节点工具，也把目标节点名记入 refs 便于看板溯源
    for nk in ("node_name", "node", "node_id", "name"):
        nv = safe_args.get(nk)
        if isinstance(nv, str) and nv.strip():
            refs.append(f"graph:{tool_name}:{nv.strip()}")
            break

    return text, _dedup_preserve_order(refs)


def _run_deepseek_route1_fallback(
    *,
    api_key: str,
    mode: str,
    event: Optional[Dict[str, Any]],
    original_prompt: str,
    dcfg: Dict[str, Any],
    timeout_sec: float,
    rag_retriever: Optional[Callable[..., Any]] = None,
    graph_compiler: Optional[Callable[..., Any]] = None,
    prior_pt: int = 0,
    prior_ct: int = 0,
    prior_tool_calls: int = 0,
    prior_refs: Sequence[str] = (),
) -> BackendResult:
    """仅对 DeepSeek 执行路线 1 注入兜底补跑，统一标记 `effort_override="chat_fc_fallback_r1"`。"""
    ev = dict(event or {})
    cutoff_ts = str(ev.get("detected_at") or schemas.now_bjt_iso())
    max_chars = int(dcfg.get("fallback_max_chars", 10000))
    ctx_text = ""
    fb_refs: List[str] = []
    ctx_err = ""

    try:
        if mode == "G2":
            q = _build_rag_query_from_event(ev, original_prompt)
            ctx_text, fb_refs = _invoke_rag_retrieve(
                exclude_source_id=ev.get("source_id"),
                query=q,
                cutoff_ts=cutoff_ts,
                top_k=8,
                max_chars=max_chars,
                rag_retriever=rag_retriever,
            )
        elif mode == "G3":
            ctx_text, fb_refs = _invoke_graph_compile(
                event=ev,
                cutoff_ts=cutoff_ts,
                max_chars=max_chars,
                graph_compiler=graph_compiler,
            )
    except Exception as exc:
        ctx_err = redact_secrets(f"route1 fallback context error: {exc}", [api_key])

    if ev.get("title") or ev.get("body"):
        injected_prompt = schemas.build_eval_prompt(ev, mode, context_block=ctx_text)
    else:
        injected_prompt = (
            f"{original_prompt}\n\n【路线 1 回退注入参考资料（严格早于 {cutoff_ts}）】\n"
            f"{ctx_text or '（无命中资料）'}\n"
        )

    messages = [
        {
            "role": "system",
            "content": "你是严谨的宏观与跨资产事件驱动研究员。仅依据输入信息研判，严格输出合法 JSON 代码块。",
        },
        {"role": "user", "content": injected_prompt},
    ]
    raw_text, pt, ct, api_err = _deepseek_post_chat(
        api_key=api_key,
        model=dcfg["chat_model"],
        messages=messages,
        timeout_sec=max(10.0, float(timeout_sec)),
        temperature=dcfg.get("temperature", 0.2),
        base_url=dcfg["base_url"],
        thinking=dcfg.get("thinking_non_g4", {"type": "disabled"}),
    )
    merged_refs = _dedup_preserve_order([*prior_refs, *fb_refs])
    final_err = redact_secrets(api_err or (ctx_err if not raw_text else ""), [api_key])
    return BackendResult(
        raw_text=raw_text,
        prompt_tokens=prior_pt + pt,
        completion_tokens=prior_ct + ct,
        tool_calls=prior_tool_calls,
        retrieved_refs=merged_refs,
        error_msg=final_err,
        effort_override="chat_fc_fallback_r1",
        context_chars=len(ctx_text),
    )


def _run_deepseek_agentic_fc(
    *,
    api_key: str,
    mode: str,
    prompt: str,
    event: Optional[Dict[str, Any]],
    dcfg: Dict[str, Any],
    budget: int,
    rag_retriever: Optional[Callable[..., Any]] = None,
    graph_tool_dispatcher: Optional[Callable[..., Any]] = None,
    graph_compiler: Optional[Callable[..., Any]] = None,
) -> BackendResult:
    """DeepSeek 路线 2（Multi-turn Function Calling，最多 5 轮）；
    若 FC 报错或超过最大轮次未产出有效 JSON，自动回退路线 1 兜底补跑一次。
    """
    ev = dict(event or {})
    cutoff_ts = str(ev.get("detected_at") or schemas.now_bjt_iso())
    snapshot_dir = str(ev.get("snapshot_dir") or "") or None
    max_rounds = max(1, int(dcfg.get("max_fc_rounds", 5)))
    round_timeout = float(dcfg.get("fc_round_timeout_sec", 45.0))
    max_tool_chars = int(dcfg.get("max_tool_output_chars", 8000))
    rag_top_k = int(dcfg.get("rag_top_k", 6))
    rag_max_chars = int(dcfg.get("rag_max_chars", 8000))

    tools = copy.deepcopy(DEEPSEEK_G2_TOOLS) if mode == "G2" else _load_g3_tool_schemas()

    deep = mode == "G5"
    err = ""
    if deep:
        tools.append(copy.deepcopy(WEB_TOOL))
        round_timeout = budget
        try:
            web_key = schemas.load_secret("Tavily API Key.txt", "TAVILY_API_KEY")
        except Exception:
            return BackendResult("", 0, 0, 0, [], "G5 Tavily unavailable")

    messages: List[Dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "你是严谨的宏观与跨资产事件驱动研究员。善用提供的只读工具多轮查证截点前历史预期与传导链，"
                "信息核实充分后直接输出合法 JSON 代码块。"
            ),
        },
    ]
    if mode in ("G3", "G5"):
        try:
            from graph_ctx.expert_primer import build_deepseek_g3_warmup_messages
            cutoff_date = cutoff_ts[:10] if len(cutoff_ts) >= 10 else None
            messages.extend(build_deepseek_g3_warmup_messages(cutoff_date=cutoff_date))
        except Exception:
            pass
    messages.append({"role": "user", "content": prompt})

    deadline = time.monotonic() + max(10, int(budget))
    total_pt = 0
    total_ct = 0
    total_tool_calls = 0
    tool_ctx_chars = 0
    collected_refs: List[str] = []
    fc_need_fallback = False

    for _round_idx in range(1, max_rounds + 1 + int(deep)):
        closing = _round_idx > max_rounds
        rem = deadline - time.monotonic()
        if rem <= (12.0 if closing else 5.0):
            err = "FC budget exhausted before final response"
            fc_need_fallback = True
            break

        if closing:
            messages.append({"role": "user", "content": "工具轮次已用尽，基于已有证据立即按原契约输出最终 JSON，证据不足可不交易。"})
        msg, pt, ct, err = _deepseek_post_chat_raw(
            api_key=api_key,
            model=dcfg["reasoner_model" if deep else "chat_model"],
            messages=messages,
            timeout_sec=min(round_timeout, rem),
            temperature=dcfg.get("temperature", 0.2),
            base_url=dcfg["base_url"],
            tools=None if closing else tools,
            tool_choice=None if closing else "auto",
            thinking=dcfg.get("thinking_g4", {"type": "enabled"}) if deep else dcfg.get("thinking_non_g4", {"type": "disabled"}),
        )
        total_pt += pt
        total_ct += ct

        if err:
            fc_need_fallback = True
            break

        tcalls = msg.get("tool_calls") or []
        content = str(msg.get("content") or "")

        if closing and tcalls:
            err = "G5 final response unexpectedly requested tools"
            break
        if tcalls and isinstance(tcalls, list):
            messages.append(
                {
                    "role": "assistant",
                    "content": content,
                    "tool_calls": tcalls,
                    **({"reasoning_content": msg["reasoning_content"]} if deep and "reasoning_content" in msg else {}),
                }
            )
            fatal_tool_failure = False
            for idx, tc in enumerate(tcalls):
                if not isinstance(tc, dict):
                    continue
                tc_id = str(tc.get("id") or f"call_{_round_idx}_{idx}")
                fn_obj = tc.get("function") if isinstance(tc.get("function"), dict) else {}
                fn_name = str(fn_obj.get("name") or "").strip()
                raw_args = fn_obj.get("arguments")
                if isinstance(raw_args, dict):
                    parsed_args = raw_args
                elif isinstance(raw_args, str) and raw_args.strip():
                    try:
                        tmp_args = json.loads(raw_args)
                        parsed_args = tmp_args if isinstance(tmp_args, dict) else {}
                    except Exception:
                        parsed_args = {}
                else:
                    parsed_args = {}

                total_tool_calls += 1
                try:
                    if mode == "G2" and fn_name == "search_rag":
                        q = str(parsed_args.get("query") or "").strip() or _build_rag_query_from_event(ev, prompt)
                        tk = parsed_args.get("top_k", rag_top_k)
                        try:
                            tk = max(1, min(10, int(tk)))
                        except (TypeError, ValueError):
                            tk = rag_top_k
                        # 严格硬传 cutoff_ts，忽略模型任何越权时间参数
                        ctx_chunk, refs = _invoke_rag_retrieve(
                            exclude_source_id=ev.get("source_id"),
                            query=q,
                            cutoff_ts=cutoff_ts,
                            top_k=tk,
                            max_chars=rag_max_chars,
                            rag_retriever=rag_retriever,
                        )
                        collected_refs.extend(refs)
                        out_str = ctx_chunk or "（截点前无命中历史语料片段）"
                    elif deep and fn_name == "search_web":
                        q = str(parsed_args.get("query") or "").strip()
                        remaining = deadline - time.monotonic()
                        if remaining <= 5 or not q:
                            raise ValueError("search budget exhausted or missing query")
                        result, search_error = _tavily_search(
                            web_key, q, min(remaining, 45), depth=dcfg.get("tavily_depth", "advanced"),
                            max_results=dcfg.get("tavily_max_results", 5),
                            tavily_url=dcfg.get("tavily_url", BACKEND_CONFIG["deepseek"]["tavily_url"]),
                        )
                        out_str, refs = _format_tavily_dossier([(q, result)], max_tool_chars)
                        collected_refs.extend(refs)
                        if search_error:
                            out_str = search_error
                    elif mode in ("G3", "G5") and fn_name in ("list_graph_nodes", "read_fast_node", "read_slow_node"):
                        out_str, refs = _invoke_graph_tool(
                            tool_name=fn_name,
                            arguments=parsed_args,
                            cutoff_ts=cutoff_ts,
                            snapshot_dir=snapshot_dir,
                            graph_tool_dispatcher=graph_tool_dispatcher,
                        )
                        collected_refs.extend(refs)
                    else:
                        out_str = json.dumps(
                            {"error": f"unknown or disallowed tool '{fn_name}' for mode {mode}"},
                            ensure_ascii=False,
                        )
                except (ImportError, ModuleNotFoundError, FileNotFoundError) as exc:
                    # 底层工具模块或索引不可用时，直接触发路线 1 兜底
                    fatal_tool_failure = True
                    out_str = redact_secrets(f"tool backend unavailable: {exc}", [api_key])
                    break
                except Exception as exc:
                    out_str = json.dumps(
                        {"error": redact_secrets(f"tool execution failed: {exc}", [api_key])},
                        ensure_ascii=False,
                    )

                if len(out_str) > max_tool_chars:
                    out_str = out_str[:max_tool_chars] + "\n...（已截断）"
                tool_ctx_chars += len(out_str)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc_id,
                        "content": out_str,
                    }
                )

            if fatal_tool_failure:
                err = out_str
                fc_need_fallback = True
                break
            # 进入下一轮
            continue

        # 模型未调用工具，检查是否产出合法 AgentPrediction JSON
        if schemas.extract_json_prediction(content) is not None:
            return BackendResult(
                raw_text=content,
                prompt_tokens=total_pt,
                completion_tokens=total_ct,
                tool_calls=total_tool_calls,
                retrieved_refs=_dedup_preserve_order(collected_refs),
                error_msg="",
                effort_override="reasoner" if deep else "chat_fc",
                context_chars=tool_ctx_chars,
            )

        if deep and _round_idx == max_rounds:
            continue
        err = "G5 FC exhausted: invalid final JSON" if closing else "invalid FC prediction"
        # 未产出合法 JSON，触发路线 1 兜底
        fc_need_fallback = True
        break

    else:
        # 跑满 max_rounds（默认 5 轮）仍未输出最终 JSON -> 自动回退路线 1
        fc_need_fallback = True

    if deep:
        return BackendResult("", total_pt, total_ct, total_tool_calls, _dedup_preserve_order(collected_refs),
                             redact_secrets(err or "G5 FC exhausted without prediction", [api_key, web_key]),
                             "reasoner", tool_ctx_chars)
    if fc_need_fallback:
        rem_fb = max(20.0, deadline - time.monotonic())
        return _run_deepseek_route1_fallback(
            api_key=api_key,
            mode=mode,
            event=ev,
            original_prompt=prompt,
            dcfg=dcfg,
            timeout_sec=rem_fb,
            rag_retriever=rag_retriever,
            graph_compiler=graph_compiler,
            prior_pt=total_pt,
            prior_ct=total_ct,
            prior_tool_calls=total_tool_calls,
            prior_refs=collected_refs,
        )

    return BackendResult("", total_pt, total_ct, total_tool_calls, _dedup_preserve_order(collected_refs), "unexpected FC exit", "chat_fc", tool_ctx_chars)


def _parse_search_queries(raw_text: str, event: Optional[Dict[str, Any]] = None, max_queries: int = 3) -> List[str]:
    """从 Round 1 模型输出解析 2–3 条检索词，失败时优雅回退到事件标题构造。"""
    queries: List[str] = []
    if raw_text:
        m = re.search(r"```(?:json)?\s*([\[{].*?[\]}])\s*```", raw_text, re.S)
        cand = m.group(1) if m else raw_text.strip()
        try:
            obj = json.loads(cand)
            if isinstance(obj, list):
                queries = [str(x).strip() for x in obj if str(x).strip()]
            elif isinstance(obj, dict):
                qlist = obj.get("queries") or obj.get("search_queries") or []
                if isinstance(qlist, list):
                    queries = [str(x).strip() for x in qlist if str(x).strip()]
        except Exception:
            for line in raw_text.splitlines():
                cleaned = re.sub(r"^\s*(?:[-*•]|\d+[.)、])\s*", "", line).strip().strip('"\'`')
                if 4 <= len(cleaned) <= 140 and not cleaned.startswith(("{", "}", "[", "]", "```")):
                    queries.append(cleaned)

    queries = _dedup_preserve_order(queries)[:max_queries]
    if not queries and event:
        title = str(event.get("title") or "").strip()
        nodes = [str(n).strip() for n in (event.get("candidate_nodes") or []) if str(n).strip()]
        if title:
            queries.append(f"{title} 预期 共识 市场影响")
            if nodes:
                queries.append(f"{' '.join(nodes[:3])} 传导 产业链 最新预期")
            else:
                queries.append(f"{title[:40]} market reaction consensus impact")
    return queries[:max_queries]


def _tavily_search(
    api_key: str,
    query: str,
    timeout_sec: float,
    depth: str = "advanced",
    max_results: int = 5,
    tavily_url: str = "https://api.tavily.com/search",
) -> Tuple[Dict[str, Any], str]:
    payload = {
        "api_key": api_key,
        "query": query,
        "search_depth": depth,
        "max_results": max_results,
        "include_answer": True,
    }
    try:
        resp = requests.post(
            tavily_url,
            json=payload,
            timeout=max(5.0, float(timeout_sec)),
        )
    except requests.Timeout:
        return {}, f"timeout calling tavily after {int(timeout_sec)}s"
    except requests.RequestException as exc:
        return {}, redact_secrets(f"tavily request error: {exc}", [api_key])

    if resp.status_code != 200:
        return {}, redact_secrets(f"tavily HTTP {resp.status_code}: {resp.text[:300]}", [api_key])

    try:
        return resp.json(), ""
    except Exception as exc:
        return {}, f"tavily invalid JSON response: {exc}"


def _format_tavily_dossier(
    query_results: List[Tuple[str, Dict[str, Any]]],
    max_chars: int = 14000,
) -> Tuple[str, List[str]]:
    lines: List[str] = []
    urls: List[str] = []
    for idx, (q, data) in enumerate(query_results, start=1):
        lines.append(f"### 检索 #{idx}：{q}")
        ans = str(data.get("answer") or "").strip()
        if ans:
            lines.append(f"- 综合摘要：{ans[:800]}")
        for r in (data.get("results") or [])[:5]:
            title = str(r.get("title") or "").strip()
            url = str(r.get("url") or "").strip()
            pub = str(r.get("published_date") or "").strip()
            content = re.sub(r"\s+", " ", str(r.get("content") or "")).strip()[:700]
            if url:
                urls.append(url)
            pub_tag = f" ({pub})" if pub else ""
            lines.append(f"- [{title}]{pub_tag} {url}\n  摘要：{content}")
        lines.append("")
    dossier = "\n".join(lines).strip()
    if len(dossier) > max_chars:
        dossier = dossier[:max_chars] + "\n...（已按上下文预算截断）"
    return dossier, _dedup_preserve_order(urls)


def run_deepseek(
    prompt: str,
    mode: str,
    timeout_sec: Optional[int] = None,
    event: Optional[Dict[str, Any]] = None,
    mock: bool = False,
    mock_behavior: Optional[Dict[str, Any]] = None,
    config: Optional[Dict[str, Any]] = None,
    ds_fallback_route1: bool = False,
    rag_retriever: Optional[Callable[..., Any]] = None,
    graph_tool_dispatcher: Optional[Callable[..., Any]] = None,
    graph_compiler: Optional[Callable[..., Any]] = None,
) -> BackendResult:
    """DeepSeek API 后端：
    - G1：单轮 deepseek-chat；
    - G2/G3：默认走路线 2 Multi-turn Function Calling（最多 5 轮）；显式 `--ds-fallback-route1`
      或 FC 报错/超轮次未出合法 JSON 时自动回退路线 1 注入补跑（标记 `effort="chat_fc_fallback_r1"`）；
    - G5：复用 G3 冻结图谱与专家底座，叠加 G4 深度推理和联网。
    - G4：2 轮 Tavily + deepseek-reasoner。
    """
    m = mode.upper()
    budget = int(timeout_sec if timeout_sec is not None else default_timeout_for_mode(m))
    if mock:
        return _run_mock_backend(
            "deepseek",
            m,
            prompt,
            event=event,
            timeout_sec=budget,
            mock_behavior=mock_behavior,
            ds_fallback_route1=ds_fallback_route1,
        )

    dcfg = (config or BACKEND_CONFIG).get("deepseek", BACKEND_CONFIG["deepseek"])
    try:
        ds_key = schemas.load_secret("Deepseek.txt", "DEEPSEEK_API_KEY")
    except Exception as exc:
        return BackendResult("", 0, 0, 0, [], redact_secrets(str(exc)))

    if m == "G1":
        messages = [
            {
                "role": "system",
                "content": "你是严谨的宏观与跨资产事件驱动研究员。仅依据输入信息研判，严格输出合法 JSON 代码块。",
            },
            {"role": "user", "content": prompt},
        ]
        raw_text, pt, ct, err = _deepseek_post_chat(
            api_key=ds_key,
            model=dcfg["chat_model"],
            messages=messages,
            timeout_sec=budget,
            temperature=dcfg.get("temperature", 0.2),
            base_url=dcfg["base_url"],
            thinking=dcfg.get("thinking_non_g4", {"type": "disabled"}),
        )
        return BackendResult(raw_text, pt, ct, 0, [], redact_secrets(err, [ds_key]), "chat", 0)

    if m in ("G2", "G3", "G5"):
        if ds_fallback_route1 and m != "G5":
            return _run_deepseek_route1_fallback(
                api_key=ds_key,
                mode=m,
                event=event,
                original_prompt=prompt,
                dcfg=dcfg,
                timeout_sec=budget,
                rag_retriever=rag_retriever,
                graph_compiler=graph_compiler,
            )
        return _run_deepseek_agentic_fc(
            api_key=ds_key,
            mode=m,
            prompt=prompt,
            event=event,
            dcfg=dcfg,
            budget=budget,
            rag_retriever=rag_retriever,
            graph_tool_dispatcher=graph_tool_dispatcher,
            graph_compiler=graph_compiler,
        )

    # G4: 轻量 2 轮 Tavily Search + DeepSeek-Reasoner 研究循环
    try:
        tavily_key = schemas.load_secret("Tavily API Key.txt", "TAVILY_API_KEY")
    except Exception as exc:
        return BackendResult("", 0, 0, 0, [], redact_secrets(str(exc), [ds_key]), "reasoner", 0)

    secrets_to_scrub = [ds_key, tavily_key]
    deadline = time.monotonic() + budget
    total_pt = 0
    total_ct = 0
    tool_calls = 0

    # Round 1: 生成 2–3 条精准中英文检索词
    ev_title = str((event or {}).get("title") or "")
    ev_body = str((event or {}).get("body") or "")
    ev_cutoff = str((event or {}).get("detected_at") or "")
    qgen_prompt = (
        "请为下面这条突发财经事件生成 2 到 3 条最精准的中英文混合网页搜索词（用于检索事前市场一致预期、"
        "最新预期修订、同类历史冲击与产业链二阶传导标的）。\n"
        f"截点时间：{ev_cutoff}\n"
        f"事件标题：{ev_title}\n"
        f"事件正文：{ev_body[:800]}\n"
        '仅输出一个 JSON 字符串数组，例如：["query 1", "query 2", "query 3"]。'
    )
    rem = deadline - time.monotonic()
    if rem <= 2:
        return BackendResult("", 0, 0, 0, [], f"timeout before round 1 ({budget}s)", "reasoner", 0)

    q_raw, pt1, ct1, err1 = _deepseek_post_chat(
        api_key=ds_key,
        model=dcfg["chat_model"],
        messages=[
            {"role": "system", "content": "你是金融信息检索专家，只输出 JSON 字符串数组。"},
            {"role": "user", "content": qgen_prompt},
        ],
        timeout_sec=min(45.0, rem),
        temperature=dcfg.get("temperature", 0.2),
        base_url=dcfg["base_url"],
        thinking=dcfg.get("thinking_non_g4", {"type": "disabled"}),
    )
    total_pt += pt1
    total_ct += ct1
    if err1 and "timeout" in err1.lower():
        return BackendResult("", total_pt, total_ct, 0, [], redact_secrets(err1, secrets_to_scrub), "reasoner", 0)

    queries = _parse_search_queries(q_raw, event=event, max_queries=int(dcfg.get("max_queries", 3)))
    if not queries:
        queries = [prompt[:120]]

    # Tavily 检索阶段
    query_results: List[Tuple[str, Dict[str, Any]]] = []
    tavily_errors: List[str] = []
    for q in queries:
        rem = deadline - time.monotonic()
        if rem <= 15:
            tavily_errors.append("stopped tavily loop to preserve reasoner budget")
            break
        tool_calls += 1
        data, terr = _tavily_search(
            api_key=tavily_key,
            query=q,
            timeout_sec=min(30.0, rem - 10),
            depth=dcfg.get("tavily_depth", "advanced"),
            max_results=int(dcfg.get("tavily_max_results", 5)),
            tavily_url=dcfg["tavily_url"],
        )
        if terr:
            tavily_errors.append(redact_secrets(terr, secrets_to_scrub))
        else:
            query_results.append((q, data))

    dossier, retrieved_refs = _format_tavily_dossier(
        query_results,
        max_chars=int(dcfg.get("max_research_chars", 14000)),
    )

    # Round 2: DeepSeek-Reasoner 深度综合思考并输出最终结构化 JSON
    rem = deadline - time.monotonic()
    if rem <= 5:
        return BackendResult(
            "",
            total_pt,
            total_ct,
            tool_calls,
            retrieved_refs,
            f"timeout before deepseek-reasoner synthesis ({budget}s)",
            "reasoner",
            len(dossier),
        )

    research_addon = (
        "\n\n【Tavily 实时联网调研资料】\n"
        f"{dossier or '（联网搜索未返回可用摘要，请基于先验审慎研判并说明信息不足处）'}\n\n"
        "请结合上述联网调研资料深度思考，最终严格按要求只输出一个合法 JSON 代码块。"
    )
    raw_text, pt2, ct2, err2 = _deepseek_post_chat(
        api_key=ds_key,
        model=dcfg["reasoner_model"],
        messages=[
            {"role": "user", "content": prompt + research_addon},
        ],
        timeout_sec=rem,
        temperature=None,
        base_url=dcfg["base_url"],
        thinking=dcfg.get("thinking_g4", {"type": "enabled"}),
    )
    total_pt += pt2
    total_ct += ct2

    final_err = redact_secrets(err2, secrets_to_scrub)
    if not final_err and not query_results and tavily_errors:
        if not raw_text:
            final_err = "; ".join(tavily_errors[:2])
    return BackendResult(raw_text, total_pt, total_ct, tool_calls, retrieved_refs, final_err, "reasoner", len(dossier))


# =============================================================================
# Backend 2 · Codex CLI (`codex exec`)
# =============================================================================

_CODEX_TOOL_ITEM_TYPES = frozenset(
    {
        "command_execution",
        "local_shell_call",
        "shell_call",
        "file_read",
        "read_file",
        "file_change",
        "mcp_tool_call",
        "tool_call",
        "function_call",
        "custom_tool_call",
    }
)


def parse_codex_jsonl(stdout_text: str) -> Tuple[str, int, int, int, List[str], List[str]]:
    """解析 `codex exec --json` 的 JSONL 事件流（统计真实读文件/执行命令/联网工具调用次数）。

    返回：(fallback_text, prompt_tokens, completion_tokens, tool_calls, retrieved_refs, fatal_errors)
    """
    fallback_texts: List[str] = []
    prompt_tokens = 0
    completion_tokens = 0
    tool_calls = 0
    refs: List[str] = []
    fatal_errors: List[str] = []

    for line in (stdout_text or "").splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            ev = json.loads(s)
        except Exception:
            continue
        if not isinstance(ev, dict):
            continue

        ev_type = str(ev.get("type") or "")
        # 1) Token usage（turn.completed.usage.{input_tokens, output_tokens}）
        if ev_type == "turn.completed" or "usage" in ev:
            usage = ev.get("usage")
            if isinstance(usage, dict):
                prompt_tokens += int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
                completion_tokens += int(usage.get("output_tokens") or usage.get("completion_tokens") or 0)

        # 2) Item events（仅统计 item.completed 避免与 item.started 重复计数）
        item = ev.get("item")
        if isinstance(item, dict) and ev_type == "item.completed":
            itype = str(item.get("type") or "")
            if itype == "web_search":
                tool_calls += 1
                action = item.get("action")
                if isinstance(action, dict):
                    act_url = str(action.get("url") or "").strip()
                    if act_url:
                        refs.append(act_url)
                results = item.get("results")
                if isinstance(results, list):
                    for r in results:
                        if isinstance(r, dict):
                            u = str(r.get("url") or "").strip()
                            if u:
                                refs.append(u)
            elif itype in _CODEX_TOOL_ITEM_TYPES:
                tool_calls += 1
                # 提取命令行/输出中涉及的 RAG 文档 ID 或图谱路径
                blob_parts = [
                    str(item.get("command") or ""),
                    str(item.get("path") or ""),
                    str(item.get("file_path") or ""),
                    str(item.get("aggregated_output") or ""),
                    str(item.get("output") or ""),
                ]
                refs.extend(_extract_refs_from_text("\n".join(blob_parts)))
            elif itype in ("agent_message", "assistant_message", "message"):
                txt = item.get("text") or item.get("content")
                if isinstance(txt, str) and txt.strip():
                    fallback_texts.append(txt)
                elif isinstance(txt, list):
                    parts = [str(p.get("text") or "") for p in txt if isinstance(p, dict)]
                    joined = "\n".join(p for p in parts if p).strip()
                    if joined:
                        fallback_texts.append(joined)
            elif itype == "error":
                msg = str(item.get("message") or "").strip()
                if msg and "deprecated" not in msg.lower() and "ignoring" not in msg.lower():
                    fatal_errors.append(msg)

        elif ev_type in ("error", "turn.failed"):
            msg = str(ev.get("message") or ev.get("error") or "").strip()
            if msg:
                fatal_errors.append(msg)

    fallback = fallback_texts[-1] if fallback_texts else ""
    return fallback, prompt_tokens, completion_tokens, tool_calls, _dedup_preserve_order(refs), fatal_errors


def _prepare_cli_workspace(
    *,
    cli_tag: str,
    mode: str,
    event: Optional[Dict[str, Any]],
    workspace_dir: Optional[Union[str, pathlib.Path]],
    graph_workspace_builder: Optional[Callable[..., Any]],
) -> Tuple[str, bool, str]:
    """按模式准备 CLI 工作目录，返回 (cwd_str, owned_temp_dir, error_msg)。"""
    m = mode.upper()
    if workspace_dir is not None:
        ws = pathlib.Path(workspace_dir).resolve()
        if not ws.exists() or not ws.is_dir():
            return "", False, f"provided workspace_dir does not exist: {ws}"
        return str(ws), False, ""

    ev = event or {}
    cutoff_ts = str(ev.get("detected_at") or schemas.now_bjt_iso())

    if m == "G2":
        ws_path = build_g2_rag_workspace(cutoff_ts=cutoff_ts, exclude_source_id=ev.get("source_id"))
        return str(ws_path), True, ""

    if m in ("G3", "G5"):
        try:
            ws_path, g3_meta = build_g3_graph_workspace(
                cutoff_ts=cutoff_ts,
                snapshot_dir=ev.get("snapshot_dir"),
                workspace_builder=graph_workspace_builder,
            )
            return str(ws_path), bool(g3_meta.get("owned", False)), ""
        except Exception as exc:
            return "", False, redact_secrets(f"G3 readonly graph workspace build failed: {exc}")

    # G1 / G4：完全空临时目录
    prefix = f"live_eval_{m.lower()}_{cli_tag}_"
    tmp_dir = tempfile.mkdtemp(prefix=prefix, dir=_default_tmp_root())
    return tmp_dir, True, ""


def run_codex(
    prompt: str,
    model_family: str,
    mode: str,
    timeout_sec: Optional[int] = None,
    event: Optional[Dict[str, Any]] = None,
    mock: bool = False,
    mock_behavior: Optional[Dict[str, Any]] = None,
    config: Optional[Dict[str, Any]] = None,
    workspace_dir: Optional[Union[str, pathlib.Path]] = None,
    graph_workspace_builder: Optional[Callable[..., Any]] = None,
) -> BackendResult:
    """Codex CLI 后端：
    - G1：空临时目录 + `web_search="disabled"` + `G1_ISOLATION_GUARD`；
    - G2：`/tmp/live_eval_g2_ws_<id>/`（含写死 `cutoff_ts` 的 `rag_query.py`，绝对不含 `graph/`）+ 禁联网；
    - G3：冻结只读图谱目录 `-C <g3_ws>` + 禁联网；
    - G5：复用 G3 冻结图谱与专家底座，叠加 G4 深度推理和联网。
    - G4：空临时目录 + `web_search="live"` + `effort="xhigh"/"max"`。
    """
    m = mode.upper()
    budget = int(timeout_sec if timeout_sec is not None else default_timeout_for_mode(m))
    if mock:
        return _run_mock_backend(model_family, m, prompt, event=event, timeout_sec=budget, mock_behavior=mock_behavior)

    try:
        codex_bin = find_codex_bin()
    except Exception as exc:
        return BackendResult("", 0, 0, 0, [], str(exc))

    tmp_cwd, owned_cwd, ws_err = _prepare_cli_workspace(
        cli_tag="codex",
        mode=m,
        event=event,
        workspace_dir=workspace_dir,
        graph_workspace_builder=graph_workspace_builder,
    )
    if ws_err:
        return BackendResult("", 0, 0, 0, [], ws_err)

    tmp_out_fd, tmp_out = tempfile.mkstemp(prefix="live_eval_codex_out_", suffix=".md", dir=_default_tmp_root())
    os.close(tmp_out_fd)

    cutoff_ts_str = str((event or {}).get("detected_at") or "").strip()
    cutoff_date = cutoff_ts_str[:10] if len(cutoff_ts_str) >= 10 else None
    fork_session_id: Optional[str] = None
    g3_brief = ""
    if m in ("G3", "G5"):
        try:
            from graph_ctx.expert_primer import build_graph_expert_brief, ensure_codex_g3_expert_session
            ccfg = (config or BACKEND_CONFIG).get("codex", BACKEND_CONFIG["codex"])
            models_map = ccfg.get("models", BACKEND_CONFIG["codex"]["models"])
            model_name = models_map.get(model_family, model_family)
            effort_val = str(ccfg.get("effort_non_g4", "low"))
            fork_session_id = ensure_codex_g3_expert_session(
                codex_bin=codex_bin,
                model_name=model_name,
                effort=effort_val,
                cutoff_date=cutoff_date,
            )
            if not fork_session_id:
                g3_brief = build_graph_expert_brief(cutoff_date=cutoff_date)
        except Exception:
            fork_session_id = None

    if m == "G1":
        final_prompt = G1_ISOLATION_GUARD + prompt
    elif m in ("G3", "G5") and not fork_session_id and g3_brief:
        final_prompt = f"{g3_brief}\n\n---\n{prompt}"
    else:
        final_prompt = prompt

    cmd = build_codex_command(
        model_family=model_family,
        mode=m,
        tmp_cwd=tmp_cwd,
        tmp_out=tmp_out,
        codex_bin=codex_bin,
        config=config,
        fork_session_id=fork_session_id,
    )

    raw_text = ""
    stdout_str = ""
    stderr_str = ""
    returncode = 0
    try:
        try:
            proc = subprocess.run(
                cmd,
                input=final_prompt.encode("utf-8"),
                cwd=tmp_cwd,
                capture_output=True,
                timeout=budget,
            )
        except subprocess.TimeoutExpired:
            return BackendResult("", 0, 0, 0, [], f"timeout running codex exec after {budget}s")
        except Exception as exc:
            return BackendResult("", 0, 0, 0, [], redact_secrets(f"codex exec error: {exc}"))

        returncode = proc.returncode
        stdout_str = proc.stdout.decode("utf-8", errors="replace")
        stderr_str = proc.stderr.decode("utf-8", errors="replace")
        # 若 fork 会话失效或异常退出，自动回退一次全新 codex exec + 预载文档，确保线上不中断
        if returncode != 0 and fork_session_id and m in ("G3", "G5"):
            try:
                from graph_ctx.expert_primer import build_graph_expert_brief
                fb_brief = g3_brief or build_graph_expert_brief(cutoff_date=cutoff_date)
            except Exception:
                fb_brief = ""
            fb_prompt = f"{fb_brief}\n\n---\n{prompt}" if fb_brief else prompt
            fb_cmd = build_codex_command(
                model_family=model_family,
                mode=m,
                tmp_cwd=tmp_cwd,
                tmp_out=tmp_out,
                codex_bin=codex_bin,
                config=config,
                fork_session_id=None,
            )
            try:
                proc2 = subprocess.run(
                    fb_cmd,
                    input=fb_prompt.encode("utf-8"),
                    cwd=tmp_cwd,
                    capture_output=True,
                    timeout=budget,
                )
                returncode = proc2.returncode
                stdout_str = proc2.stdout.decode("utf-8", errors="replace")
                stderr_str = proc2.stderr.decode("utf-8", errors="replace")
            except Exception:
                pass
        if os.path.exists(tmp_out):
            raw_text = pathlib.Path(tmp_out).read_text(encoding="utf-8", errors="replace").strip()
    finally:
        if owned_cwd:
            if m in ("G3", "G5"):
                cleanup_g3_graph_workspace(tmp_cwd)
            else:
                _safe_rmtree(tmp_cwd)
        try:
            os.remove(tmp_out)
        except OSError:
            pass

    fallback_text, pt, ct, tool_calls, refs, fatal_errors = parse_codex_jsonl(stdout_str)
    if not raw_text and fallback_text:
        raw_text = fallback_text

    error_msg = ""
    if returncode != 0:
        err_bits = [f"codex exit code {returncode}"]
        if fatal_errors:
            err_bits.append(fatal_errors[-1][:400])
        elif stderr_str.strip():
            err_bits.append(stderr_str.strip()[-600:])
        error_msg = redact_secrets("; ".join(err_bits))
    elif not raw_text and fatal_errors:
        error_msg = redact_secrets(fatal_errors[-1][:400])

    return BackendResult(raw_text, pt, ct, tool_calls, refs, error_msg)


# =============================================================================
# Backend 3 · Hydrogen CLI (`agy -p`)
# =============================================================================

def _extract_usage_from_dict(d: Dict[str, Any]) -> Tuple[int, int]:
    pt = int(
        d.get("prompt_tokens")
        or d.get("input_tokens")
        or d.get("inputTokens")
        or d.get("promptTokenCount")
        or 0
    )
    ct = int(
        d.get("completion_tokens")
        or d.get("output_tokens")
        or d.get("outputTokens")
        or d.get("candidatesTokenCount")
        or 0
    )
    return pt, ct


def _extract_text_from_agy_obj(obj: Dict[str, Any]) -> str:
    for key in ("response", "result", "text", "output", "content", "final_response", "answer"):
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, dict):
            nested = _extract_text_from_agy_obj(val)
            if nested:
                return nested
        if isinstance(val, list):
            text_parts = [
                str(b.get("text") or "")
                for b in val
                if isinstance(b, dict) and b.get("type") in ("text", "output_text", None) and b.get("text")
            ]
            joined = "\n".join(p for p in text_parts if p).strip()
            if joined:
                return joined
    msg = obj.get("message")
    if isinstance(msg, dict):
        nested = _extract_text_from_agy_obj(msg)
        if nested:
            return nested
    msgs = obj.get("messages")
    if isinstance(msgs, list):
        for item in reversed(msgs):
            if isinstance(item, dict) and item.get("role") in ("assistant", "model", None):
                nested = _extract_text_from_agy_obj(item)
                if nested:
                    return nested
    return ""


def parse_agy_json_output(stdout_text: str) -> Tuple[str, int, int, int, List[str]]:
    """稳健解析 `agy -p --output-format json` 输出（兼容单对象、数组与 NDJSON，
    准确统计读文件、终端命令与搜索等真实 `tool_calls` 次数）。
    """
    s = (stdout_text or "").strip()
    if not s:
        return "", 0, 0, 0, []

    objs: List[Dict[str, Any]] = []
    try:
        parsed = json.loads(s)
        if isinstance(parsed, dict):
            objs = [parsed]
        elif isinstance(parsed, list):
            objs = [x for x in parsed if isinstance(x, dict)]
    except json.JSONDecodeError:
        for line in s.splitlines():
            ls = line.strip()
            if not ls.startswith("{"):
                continue
            try:
                item = json.loads(ls)
                if isinstance(item, dict):
                    objs.append(item)
            except Exception:
                continue

    if not objs:
        return s, 0, 0, 0, []

    texts: List[str] = []
    prompt_tokens = 0
    completion_tokens = 0
    stream_step_pt = 0
    stream_step_ct = 0
    stream_result_usage: Optional[Tuple[int, int]] = None
    tool_calls = 0
    refs: List[str] = []

    for obj in objs:
        stream_ev = str(obj.get("event") or "").lower()
        # agy --output-format stream-json 原生事件流（init / step_update / result）
        if stream_ev == "init":
            continue
        if stream_ev == "step_update" and isinstance(obj.get("step_update"), dict):
            su = obj["step_update"]
            stype = str(su.get("step_type") or "").lower()
            state = str(su.get("state") or "").upper()
            if stype == "tool" and state == "DONE":
                tool_calls += 1
                tool_info = su.get("tool_info")
                if tool_info is not None:
                    refs.extend(_extract_refs_from_obj(tool_info))
            elif stype == "agent_response" and state == "DONE":
                u = su.get("usage")
                if isinstance(u, dict):
                    spt, sct = _extract_usage_from_dict(u)
                    stream_step_pt += spt
                    stream_step_ct += sct
            continue
        if stream_ev == "result" and isinstance(obj.get("result"), dict):
            res_obj = obj["result"]
            rtxt = _extract_text_from_agy_obj(res_obj)
            if rtxt:
                texts.append(rtxt)
            u = res_obj.get("usage")
            if isinstance(u, dict):
                rpt, rct = _extract_usage_from_dict(u)
                if rpt or rct:
                    stream_result_usage = (rpt, rct)
            nt = res_obj.get("num_turns")
            if tool_calls == 0 and isinstance(nt, int) and nt > 1:
                tool_calls = nt - 1
            continue

        txt = _extract_text_from_agy_obj(obj)
        if txt:
            texts.append(txt)

        # usage / stats 嵌套统计
        for ukey in ("usage", "token_usage", "tokenUsage", "stats", "metrics"):
            u = obj.get(ukey)
            if isinstance(u, dict):
                pt, ct = _extract_usage_from_dict(u)
                prompt_tokens += pt
                completion_tokens += ct
                for subk in ("usage", "tokens", "total"):
                    su = u.get(subk)
                    if isinstance(su, dict):
                        spt, sct = _extract_usage_from_dict(su)
                        prompt_tokens += spt
                        completion_tokens += sct
                # stats.tool_calls / metrics.tool_calls
                for st_tk in ("tool_calls", "toolCalls", "total_tool_calls"):
                    stc = u.get(st_tk)
                    if isinstance(stc, int) and stc > 0:
                        tool_calls = max(tool_calls, stc)

        pt0, ct0 = _extract_usage_from_dict(obj)
        if pt0 or ct0:
            prompt_tokens = max(prompt_tokens, pt0)
            completion_tokens = max(completion_tokens, ct0)

        # 显式 tool_calls / toolCalls / tools / actions / tool_uses 列表或计数
        for tkey in ("tool_calls", "toolCalls", "tools", "actions", "tool_uses", "toolUses"):
            tc = obj.get(tkey)
            if isinstance(tc, int):
                tool_calls += tc
            elif isinstance(tc, list):
                tool_calls += len(tc)
                for call in tc:
                    refs.extend(_extract_refs_from_obj(call))

        # content 数组里的 tool_use / function_call 块
        content_val = obj.get("content")
        if isinstance(content_val, list):
            for blk in content_val:
                if isinstance(blk, dict) and str(blk.get("type") or "") in ("tool_use", "function_call"):
                    tool_calls += 1
                    refs.extend(_extract_refs_from_obj(blk))

        # NDJSON 流事件（跳过 started / delta，避免重复计数）
        ev_type = str(obj.get("type") or "").lower()
        if any(k in ev_type for k in ("tool", "search", "command", "exec", "read_file", "file_read")):
            if not any(skip in ev_type for skip in ("started", "start", "delta", "progress")):
                if ev_type.endswith(("completed", "result", "call", "use", "done")) or ev_type in ("tool_use", "tool_call", "command_execution", "read_file"):
                    tool_calls += 1
            refs.extend(_extract_refs_from_obj(obj))

        # agy --output-format json 紧凑返回 num_turns（多轮工具调用时 num_turns >= 2）
        nt = obj.get("num_turns")
        if tool_calls == 0 and isinstance(nt, int) and nt > 1:
            tool_calls = nt - 1

        for rkey in ("citations", "sources", "retrieved_refs", "urls", "search_results"):
            rv = obj.get(rkey)
            if isinstance(rv, list):
                for item in rv:
                    if isinstance(item, str) and item.strip():
                        refs.append(item.strip())
                    elif isinstance(item, dict) and item.get("url"):
                        refs.append(str(item["url"]))

    if stream_result_usage is not None:
        prompt_tokens, completion_tokens = stream_result_usage
    elif prompt_tokens == 0 and completion_tokens == 0 and (stream_step_pt or stream_step_ct):
        prompt_tokens, completion_tokens = stream_step_pt, stream_step_ct

    raw_text = texts[-1] if texts else s
    return raw_text, prompt_tokens, completion_tokens, tool_calls, _dedup_preserve_order(refs)


def run_hydrogen(
    prompt: str,
    mode: str,
    timeout_sec: Optional[int] = None,
    event: Optional[Dict[str, Any]] = None,
    mock: bool = False,
    mock_behavior: Optional[Dict[str, Any]] = None,
    config: Optional[Dict[str, Any]] = None,
    workspace_dir: Optional[Union[str, pathlib.Path]] = None,
    graph_workspace_builder: Optional[Callable[..., Any]] = None,
) -> BackendResult:
    """Hydrogen CLI 后端：
    - G1：空临时目录 + `--effort low --sandbox` + `G1_ISOLATION_GUARD`；
    - G2：`/tmp/live_eval_g2_ws_<id>/`（含写死 `cutoff_ts` 的 `rag_query.py`，绝对不含 `graph/`）+ `--sandbox`；
    - G3：冻结只读图谱目录 `cwd=<g3_ws>` + `--sandbox`；
    - G5：复用 G3 冻结图谱与专家底座，叠加 G4 深度推理和联网。
    - G4：空临时目录 + `--effort xhigh`（放开联网）。
    """
    m = mode.upper()
    budget = int(timeout_sec if timeout_sec is not None else default_timeout_for_mode(m))
    if mock:
        return _run_mock_backend("hydrogen", m, prompt, event=event, timeout_sec=budget, mock_behavior=mock_behavior)

    try:
        agy_bin = find_agy_bin()
    except Exception as exc:
        return BackendResult("", 0, 0, 0, [], str(exc))

    rag_srv: Optional[_LocalRagServer] = None
    if m == "G2" and not workspace_dir:
        cutoff_ts = str((event or {}).get("detected_at") or "").strip() or schemas.now_bjt_iso()
        rag_srv = _LocalRagServer(cutoff_ts, (event or {}).get("source_id"))
        tmp_cwd = str(build_g2_rag_workspace(cutoff_ts, server_url=rag_srv.url, exclude_source_id=rag_srv.exclude_source_id))
        owned_cwd = True
        ws_err = ""
    else:
        tmp_cwd, owned_cwd, ws_err = _prepare_cli_workspace(
            cli_tag="agy",
            mode=m,
            event=event,
            workspace_dir=workspace_dir,
            graph_workspace_builder=graph_workspace_builder,
        )
    if ws_err:
        if rag_srv is not None:
            rag_srv.close()
        return BackendResult("", 0, 0, 0, [], ws_err)

    if m == "G1":
        final_prompt = G1_ISOLATION_GUARD + prompt
    elif m in ("G3", "G5"):
        try:
            from graph_ctx.expert_primer import build_graph_expert_brief
            cutoff_ts_str = str((event or {}).get("detected_at") or "").strip()
            cutoff_date = cutoff_ts_str[:10] if len(cutoff_ts_str) >= 10 else None
            g3_brief = build_graph_expert_brief(cutoff_date=cutoff_date)
            final_prompt = f"{g3_brief}\n\n---\n{prompt}" if g3_brief else prompt
        except Exception:
            final_prompt = prompt
    else:
        final_prompt = prompt
    cmd = build_hydrogen_command(
        mode=m,
        timeout_sec=budget,
        agy_bin=agy_bin,
        config=config,
        prompt_text=final_prompt,
    )

    try:
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            cwd=tmp_cwd,
            capture_output=True,
            timeout=budget + 15,
        )
    except subprocess.TimeoutExpired:
        return BackendResult("", 0, 0, 0, [], f"timeout running agy -p after {budget}s")
    except Exception as exc:
        return BackendResult("", 0, 0, 0, [], redact_secrets(f"agy -p error: {exc}"))
    finally:
        if rag_srv is not None:
            rag_srv.close()
        if owned_cwd:
            if m in ("G3", "G5"):
                cleanup_g3_graph_workspace(tmp_cwd)
            else:
                _safe_rmtree(tmp_cwd)

    stdout_str = proc.stdout.decode("utf-8", errors="replace")
    stderr_str = proc.stderr.decode("utf-8", errors="replace")

    raw_text, pt, ct, tool_calls, refs = parse_agy_json_output(stdout_str)
    if rag_srv is not None:
        if rag_srv.call_count > 0:
            tool_calls = max(tool_calls, rag_srv.call_count)
        if rag_srv.refs:
            refs = _dedup_preserve_order(list(refs) + list(rag_srv.refs))

    error_msg = ""
    if proc.returncode != 0:
        combined = (stderr_str + " " + stdout_str).lower()
        if "timeout" in combined or "deadline exceeded" in combined:
            error_msg = f"timeout running agy -p ({budget}s)"
        else:
            detail = stderr_str.strip()[-500:] or stdout_str.strip()[-400:]
            error_msg = redact_secrets(f"agy exit code {proc.returncode}: {detail}")

    return BackendResult(raw_text, pt, ct, tool_calls, refs, error_msg)


# =============================================================================
# 统一调度入口与零成本 Mock 后端（已统一为 G1 / G2 / G3 / G4 / G5）
# =============================================================================

_MOCK_ASSET_CATALOG: List[Tuple[str, str, List[str]]] = [
    ("甲骨文", "ORCL", ["甲骨文", "orcl", "oracle", "云", "算力", "cds"]),
    ("CoreWeave", "CRWV", ["甲骨文", "coreweave", "算力", "gpu", "ai", "英伟达"]),
    ("英伟达", "NVDA", ["英伟达", "nvda", "gpu", "算力", "ai", "华为", "昇腾"]),
    ("戴尔", "DELL", ["甲骨文", "戴尔", "dell", "服务器", "算力", "ai"]),
    ("美光科技", "MU", ["美光", "mu", "hbm", "存储", "dram", "英伟达"]),
    ("博通", "AVGO", ["博通", "avgo", "asic", "ai", "算力", "数据中心"]),
    ("黄金", "GC=F", ["黄金", "金价", "降息", "加息", "美联储", "通胀", "cpi", "避险", "预算"]),
    ("铜", "HG=F", ["铜", "通胀", "pmi", "财政", "电力", "数据中心", "工业"]),
    ("美元指数", "DX-Y.NYB", ["美元", "美联储", "非农", "cpi", "通胀", "欧元", "法国", "日元"]),
    ("10Y美债收益率", "^TNX", ["美债", "美联储", "cpi", "通胀", "加息", "降息", "预算"]),
    ("比特币", "BTC-USD", ["比特币", "btc", "流动性", "降息", "风险偏好"]),
]


def _pick_mock_assets(prompt: str, mode: str, seed_int: int) -> List[Dict[str, Any]]:
    pl = prompt.lower()
    bearish_cues = any(k in pl for k in ["低于预期", "不及预期", "下调", "违约", "承压", "暴跌", "跳水", "推迟", "裁员", "衰退"])
    bullish_cues = any(k in pl for k in ["超预期", "高于预期", "大增", "上调", "突破", "创新高", "强劲", "加速"])

    base_dir = "bearish" if (bearish_cues and not bullish_cues) else "bullish"
    matched = []
    for name, ticker, kws in _MOCK_ASSET_CATALOG:
        if any(kw in pl for kw in kws):
            matched.append((name, ticker))
    if len(matched) < 4:
        for item in _MOCK_ASSET_CATALOG:
            if item[:2] not in matched:
                matched.append(item[:2])
            if len(matched) >= 5:
                break

    limit = 3 if mode == "G1" else (4 if mode == "G2" else 5)
    chosen = matched[:limit]
    calls: List[Dict[str, Any]] = []
    for idx, (name, ticker) in enumerate(chosen):
        if ticker in ("GC=F", "^TNX") and base_dir == "bearish":
            direction = "bullish" if ticker == "GC=F" else "bearish"
        elif ticker == "DX-Y.NYB":
            direction = "bullish" if base_dir == "bearish" else "bearish"
        else:
            direction = base_dir
        conf = round(
            min(
                0.95,
                0.58 + (0.08 if mode in ("G3", "G5") else 0.05 if mode == "G4" else 0.03 if mode == "G2" else 0.0)
                + ((seed_int + idx) % 15) * 0.01,
            ),
            2,
        )
        calls.append(
            {
                "asset": name,
                "ticker": ticker,
                "direction": direction,
                "confidence": conf,
                "horizon": "2h" if idx % 2 == 0 else "1d",
                "rationale": f"[{mode} Mock] {name}({ticker}) 受事件一/二阶预期差传导，方向偏 {direction}。",
            }
        )
    return calls


def _run_mock_backend(
    model_family: str,
    mode: str,
    prompt: str,
    event: Optional[Dict[str, Any]] = None,
    timeout_sec: int = 180,
    mock_behavior: Optional[Dict[str, Any]] = None,
    ds_fallback_route1: bool = False,
) -> BackendResult:
    """零成本离线 Mock 适配器，支持延迟模拟、路线 2 工具轮数模拟与故障注入。"""
    behavior = mock_behavior or {}
    run_id = f"{model_family}__{mode}"
    per_run = behavior.get(run_id) if isinstance(behavior.get(run_id), dict) else {}
    effective = {**{k: v for k, v in behavior.items() if not isinstance(v, dict)}, **per_run}

    sleep_sec = float(effective.get("sleep_sec", 0.02))
    if sleep_sec > 0:
        if sleep_sec > timeout_sec:
            time.sleep(min(timeout_sec, 0.05))
            return BackendResult("", 0, 0, 0, [], f"timeout in mock backend after {timeout_sec}s")
        time.sleep(sleep_sec)

    if effective.get("force_timeout"):
        return BackendResult("", 0, 0, 0, [], f"timeout simulated for {run_id} ({timeout_sec}s)")
    if effective.get("force_error"):
        return BackendResult("", 0, 0, 0, [], str(effective["force_error"]))
    if effective.get("force_exception"):
        raise RuntimeError(str(effective["force_exception"]))
    if effective.get("force_bad_json"):
        return BackendResult("这里不是合法的JSON格式，仅返回自由文本用于测试容错。", 200, 40, 0, [], "")

    digest = hashlib.sha256(f"{run_id}:{prompt[:200]}".encode("utf-8")).hexdigest()
    seed_int = int(digest[:8], 16)
    pl = prompt.lower()
    if any(k in pl for k in ["低于预期", "不及预期", "下调", "违约", "跳水"]):
        verdict = "低于预期"
    elif any(k in pl for k in ["高于预期", "超预期", "大增", "上调"]):
        verdict = "高于预期"
    else:
        verdict = "方向性偏离"

    title = str((event or {}).get("title") or "实时突发事件")
    cutoff = str((event or {}).get("detected_at") or "cutoff")
    is_ds_r1 = (model_family == "deepseek" and mode in ("G2", "G3") and (ds_fallback_route1 or bool(effective.get("force_fallback_r1"))))

    pred_obj = {
        "surprise_verdict": verdict,
        "prior_expectation_anchor": f"[{model_family}/{mode}] 截点 {cutoff} 前市场一致预期基准（Mock 模拟锚点）",
        "core_transmission": (
            f"事件「{title[:48]}」触发{verdict}冲击；一阶直接冲击核心定价标的，"
            f"二阶沿供应链与跨资产风险溢价扩散（{mode} {'路线1回退' if is_ds_r1 else '路线2自主查库'}）。"
        ),
        "affected_assets": _pick_mock_assets(prompt, mode, seed_int),
        "watch_next": "观察未来 30m–2h 盘口量价确认及管理层/央行后续表态。",
    }
    raw_text = "```json\n" + json.dumps(pred_obj, ensure_ascii=False, indent=2) + "\n```"

    prompt_tokens = max(120, len(prompt) // 2)
    completion_tokens = max(180, len(raw_text) // 2)

    if mode == "G1":
        tool_calls = 0
        refs: List[str] = []
        ctx_chars = 0
    elif mode == "G2":
        tool_calls = 0 if is_ds_r1 else int(effective.get("mock_tool_calls", 2))
        refs = ["wscn-vip-3786006", "wscn-free-3786412"]
        ctx_chars = 3600
    elif mode in ("G3", "G5"):
        tool_calls = 0 if is_ds_r1 else int(effective.get("mock_tool_calls", 3))
        refs = ["00_start/catalog_index.json", "50_recent/views/甲骨文.md", "20_mechanisms/AI算力资本开支传导.md"]
        if mode == "G5":
            refs.append("https://mock.research.local/graph-web")
            tool_calls += 1
        ctx_chars = 4200
    else:  # G4
        tool_calls = int(effective.get("mock_tool_calls", 3))
        refs = [
            f"https://mock.research.local/{model_family}/consensus/{digest[:6]}",
            f"https://mock.research.local/{model_family}/supply-chain/{digest[6:12]}",
        ]
        ctx_chars = 6500

    effort_override = "chat_fc_fallback_r1" if is_ds_r1 else ""
    return BackendResult(raw_text, prompt_tokens, completion_tokens, tool_calls, refs, "", effort_override, ctx_chars)


def invoke_backend(
    model_family: str,
    mode: str,
    prompt: str,
    timeout_sec: Optional[int] = None,
    event: Optional[Dict[str, Any]] = None,
    mock: bool = False,
    mock_behavior: Optional[Dict[str, Any]] = None,
    config: Optional[Dict[str, Any]] = None,
    ds_fallback_route1: bool = False,
    workspace_dir: Optional[Union[str, pathlib.Path]] = None,
    rag_retriever: Optional[Callable[..., Any]] = None,
    graph_tool_dispatcher: Optional[Callable[..., Any]] = None,
    graph_compiler: Optional[Callable[..., Any]] = None,
    graph_workspace_builder: Optional[Callable[..., Any]] = None,
) -> BackendResult:
    """按 `model_family` 分发至对应后端适配器，统一返回 `BackendResult`。"""
    cfg = copy.deepcopy(config) if config is not None else BACKEND_CONFIG
    m = mode.upper()
    if model_family == "deepseek":
        return run_deepseek(
            prompt=prompt,
            mode=m,
            timeout_sec=timeout_sec,
            event=event,
            mock=mock,
            mock_behavior=mock_behavior,
            config=cfg,
            ds_fallback_route1=ds_fallback_route1,
            rag_retriever=rag_retriever,
            graph_tool_dispatcher=graph_tool_dispatcher,
            graph_compiler=graph_compiler,
        )
    if model_family == "hydrogen":
        return run_hydrogen(
            prompt=prompt,
            mode=m,
            timeout_sec=timeout_sec,
            event=event,
            mock=mock,
            mock_behavior=mock_behavior,
            config=cfg,
            workspace_dir=workspace_dir,
            graph_workspace_builder=graph_workspace_builder,
        )
    if model_family.startswith("codex"):
        return run_codex(
            prompt=prompt,
            model_family=model_family,
            mode=m,
            timeout_sec=timeout_sec,
            event=event,
            mock=mock,
            mock_behavior=mock_behavior,
            config=cfg,
            workspace_dir=workspace_dir,
            graph_workspace_builder=graph_workspace_builder,
        )
    return BackendResult("", 0, 0, 0, [], f"unknown model_family: {model_family}")
