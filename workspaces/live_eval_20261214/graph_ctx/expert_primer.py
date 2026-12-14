"""G3 双层图谱专家预热模块（基于现有项目文档与全图节点目录，零示范例、零未来信息）。

核心思想：
- 不另起炉灶写手把手示范手册，而是直接复用仓库中沉淀设计哲学与数据结构的现有文档：
  1. `graph/00_start/README.md`（慢层概念与机制的组织思想）
  2. `graph/50_recent/README.md`（快层预期、主线与变化时间线的组织思想）
  3. `graph/50_recent/SCHEMA.md`（快层字段语义、活跃/失效修订规则）
  4. 精简全图节点目录（按板块分组列出 `cutoff_date` 前可用的全部慢层概念与机制中文名，约 4 KB）
- 三家模型分别走各自原生最契合的复用机制：
  - Codex (`codex_6luna`)：原生 `codex exec fork <session_id>`（首次预热一次冻结会话，后续每次事件直接 fork）；
  - DeepSeek (`v4-pro`)：固化多轮预热对话前缀（原生命中 Prefix Cache，数学上等价于 fork）；
  - Hydrogen (`agy`)：将上述现成文档与精简节点目录直接作为专家预载背景注入初始上下文。
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import pathlib
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .compiler import DEFAULT_GRAPH_ROOT, get_default_compiler

_LIVE_EVAL_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXPERT_SESSION_FILE = _LIVE_EVAL_ROOT / "store" / "g3_codex_expert_sessions.json"

_CODEX_WARMUP_LOCK = threading.Lock()
_PRIMER_CACHE: Dict[Tuple[str, str], str] = {}

_DOC_REL_PATHS: Tuple[Tuple[str, str], ...] = (
    ("慢层图谱设计说明（00_start/README.md）", "00_start/README.md"),
    ("快层图谱设计说明（50_recent/README.md）", "50_recent/README.md"),
    ("快层数据结构与修订规则（50_recent/SCHEMA.md）", "50_recent/SCHEMA.md"),
)


def _read_text_safe(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def build_compact_node_directory(
    cutoff_date: Optional[str] = None,
    *,
    graph_root: Path = DEFAULT_GRAPH_ROOT,
) -> str:
    """将 catalog_index.json 精简为按板块分组的纯中文节点目录（~4 KB），严格按 cutoff_date 过滤。"""
    gr = Path(graph_root).resolve()
    cat_path = gr / "00_start" / "catalog_index.json"
    if not cat_path.is_file():
        return ""

    try:
        raw = json.loads(cat_path.read_text(encoding="utf-8"))
    except Exception:
        return ""

    avail_ids: Optional[set] = None
    if cutoff_date:
        compiler = get_default_compiler(graph_root=gr)
        avail_ids = {
            nid for nid, node in compiler.nodes.items() if node.is_available_at(cutoff_date)
        }

    lines: List[str] = ["# 全图慢层节点目录（按板块分组）"]
    for sec_key, sec_title in (("concepts", "## 概念节点（10_concepts/）"), ("mechanisms", "## 传导机制（20_mechanisms/）")):
        lines.append(sec_title)
        total = 0
        for grp in raw.get(sec_key, []):
            gname = str(grp.get("group") or grp.get("name") or "其他").strip()
            names: List[str] = []
            for it in grp.get("items", []):
                iid = str(it.get("id") or "")
                if avail_ids is not None and iid and iid not in avail_ids:
                    continue
                nm = str(it.get("name") or "").strip()
                if nm:
                    names.append(nm)
            if names:
                total += len(names)
                lines.append(f"- **{gname}**（{len(names)}）：" + "、".join(names))
        lines.append(f"（小计：{total} 个）\n")
    return "\n".join(lines).strip()


def build_graph_expert_brief(
    cutoff_date: Optional[str] = None,
    *,
    graph_root: Path = DEFAULT_GRAPH_ROOT,
) -> str:
    """拼接现成项目方法论文档 + 精简全图节点目录（不含任何快层实时数字与未来信息）。"""
    gr = Path(graph_root).resolve()
    cache_key = (str(gr), str(cutoff_date or ""))
    cached = _PRIMER_CACHE.get(cache_key)
    if cached is not None:
        return cached

    parts: List[str] = [
        "【双层金融图谱背景资料（项目原有设计文档与全图节点目录）】",
        "以下为本图谱的原始设计说明、快层数据结构以及全部慢层节点目录，帮助你理解图谱的组织方式与内容范围；"
        "具体每个节点在事件截点前的最新活跃预期与主线，仍需在收到事件后实时查阅对应快层与慢层文件。",
    ]
    for title, rel in _DOC_REL_PATHS:
        txt = _read_text_safe(gr / rel)
        if txt:
            parts.append(f"\n---\n### {title}\n{txt}")

    directory = build_compact_node_directory(cutoff_date=cutoff_date, graph_root=gr)
    if directory:
        parts.append(f"\n---\n### 全图慢层节点目录\n{directory}")

    out = "\n".join(parts).strip()
    _PRIMER_CACHE[cache_key] = out
    return out


def primer_fingerprint(
    cutoff_date: Optional[str] = None,
    *,
    graph_root: Path = DEFAULT_GRAPH_ROOT,
) -> str:
    brief = build_graph_expert_brief(cutoff_date=cutoff_date, graph_root=graph_root)
    return hashlib.sha256(brief.encode("utf-8")).hexdigest()[:16]


def build_deepseek_g3_warmup_messages(
    cutoff_date: Optional[str] = None,
    *,
    graph_root: Path = DEFAULT_GRAPH_ROOT,
) -> List[Dict[str, str]]:
    """为 DeepSeek G3 构造固定多轮预热前缀（自然命中官方 Prefix Cache，等价于 fork 预热专家）。"""
    brief = build_graph_expert_brief(cutoff_date=cutoff_date, graph_root=graph_root)
    return [
        {
            "role": "user",
            "content": (
                "在正式处理实时财经事件之前，请先完整阅读本双层金融图谱的原始设计文档与全图节点目录，"
                "理解慢层（概念与传导机制）和快层（活跃预期、主导主线、修订失效规则）的组织方式：\n\n"
                f"{brief}\n\n"
                "请简短确认你已了解图谱的组织方式，准备就绪后我将发来实时突发事件，届时请按需调用只读工具查阅相关快慢层节点并给出研判。"
            ),
        },
        {
            "role": "assistant",
            "content": (
                "已完整阅读双层金融图谱的设计文档与全图节点目录。"
                "我已清楚慢层概念/传导机制与快层活跃预期、失效修订及主导主线的组织结构。"
                "请发来突发事件，我将按需调用 `list_graph_nodes`、`read_fast_node`、`read_slow_node` 查证截点前状态与传导关系后输出标准 JSON 研判。"
            ),
        },
    ]


def _load_session_store(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_session_store(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".json.tmp.{os.getpid()}.{threading.get_ident()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _extract_codex_thread_id(stdout_text: str) -> str:
    for raw_line in (stdout_text or "").splitlines():
        line = raw_line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if isinstance(obj, dict):
            tid = obj.get("thread_id") or obj.get("session_id")
            if tid:
                return str(tid).strip()
    return ""


def ensure_codex_g3_expert_session(
    *,
    codex_bin: str,
    model_name: str,
    effort: str = "low",
    cutoff_date: Optional[str] = None,
    graph_root: Path = DEFAULT_GRAPH_ROOT,
    session_store_path: Path = DEFAULT_EXPERT_SESSION_FILE,
    timeout_sec: int = 120,
) -> Optional[str]:
    """获取或创建冻结的 Codex G3 图谱专家预热会话（用于 `codex exec fork`）。

    安全边界：
    - 仅当 `cutoff_date` 为空或 `>= warmup_date`（实时/当前日期评测）时复用该会话；
      历史离线回放（`cutoff_date < warmup_date`）返回 None，自动回退到按 `cutoff_date` 严格过滤的预载模式，绝不泄漏未来慢层节点。
    - 预热会话只看现成文档 + 慢层骨架目录（不看任何具体实时事件，也不死记快层数字）。
    """
    today_str = datetime.datetime.now(
        datetime.timezone(datetime.timedelta(hours=8))
    ).strftime("%Y-%m-%d")
    if cutoff_date and cutoff_date < today_str:
        return None

    gr = Path(graph_root).resolve()
    fp = primer_fingerprint(cutoff_date=None, graph_root=gr)
    cache_key = f"{model_name}__{effort}__{fp}"

    with _CODEX_WARMUP_LOCK:
        store = _load_session_store(session_store_path)
        entry = store.get(cache_key)
        if isinstance(entry, dict) and entry.get("session_id"):
            return str(entry["session_id"])

        # 构建仅包含慢层文档 + 目录 + 慢层骨架的干净只读目录用于一次预热
        warmup_dir = Path(tempfile.mkdtemp(prefix="codex_g3_expert_warmup_"))
        try:
            (warmup_dir / "00_start").mkdir(parents=True, exist_ok=True)
            (warmup_dir / "50_recent").mkdir(parents=True, exist_ok=True)
            for _, rel in _DOC_REL_PATHS:
                src = gr / rel
                if src.is_file():
                    dst = warmup_dir / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
            dir_text = build_compact_node_directory(cutoff_date=None, graph_root=gr)
            (warmup_dir / "00_start" / "node_directory.md").write_text(dir_text + "\n", encoding="utf-8")
            # 只读软链慢层目录供专家熟悉文件组织（不包含 50_recent 实时数据与未来事件）
            for sub in ("10_concepts", "20_mechanisms"):
                src_sub = gr / sub
                if src_sub.is_dir():
                    os.symlink(src_sub, warmup_dir / sub)

            warmup_prompt = (
                "你即将担任本双层金融图谱的常驻研究专家。在接收具体突发事件之前，请先熟悉图谱的设计思想和目录结构：\n"
                "1. 阅读 `00_start/README.md`、`50_recent/README.md`、`50_recent/SCHEMA.md`；\n"
                "2. 浏览 `00_start/node_directory.md` 了解全图有哪些慢层概念与传导机制；\n"
                "3. 可按需抽看 1–2 个 `10_concepts/` 和 `20_mechanisms/` 文件以熟悉链接与格式。\n"
                "注意：后续每次收到具体事件时，你会被分叉到该事件截点冻结的只读图谱目录中，届时请以当前工作目录内的最新快层视图（`50_recent/views/`）和慢层文件为准进行自主查阅与研判。\n"
                "现在请完成上述预热阅读，并用 3 句话以内简洁确认你已熟悉图谱结构。"
            )
            cmd = [
                codex_bin,
                "exec",
                "--skip-git-repo-check",
                "--json",
                "-s",
                "read-only",
                "-C",
                str(warmup_dir),
                "-c",
                'web_search="disabled"',
                "-c",
                f'model_reasoning_effort="{effort}"',
                "-m",
                model_name,
                "-",
            ]
            proc = subprocess.run(
                cmd,
                input=warmup_prompt.encode("utf-8"),
                cwd=str(warmup_dir),
                capture_output=True,
                timeout=timeout_sec,
            )
            stdout_str = proc.stdout.decode("utf-8", errors="replace")
            sid = _extract_codex_thread_id(stdout_str)
            if proc.returncode == 0 and sid:
                store[cache_key] = {
                    "session_id": sid,
                    "model_name": model_name,
                    "effort": effort,
                    "primer_hash": fp,
                    "created_date": today_str,
                    "created_at": datetime.datetime.now(
                        datetime.timezone(datetime.timedelta(hours=8))
                    ).isoformat(timespec="seconds"),
                }
                _save_session_store(session_store_path, store)
                return sid
            return None
        except Exception:
            return None
        finally:
            try:
                for p in list(warmup_dir.rglob("*")):
                    if p.is_symlink():
                        p.unlink()
                import shutil
                shutil.rmtree(warmup_dir, ignore_errors=True)
            except Exception:
                pass
