"""Part 1: 24/7 华尔街见闻实时事件监听守护进程（7 频道快讯 + 宏观日历 + VIP 研报探测）。

用法示例（在 wt-recent 根目录）：
  # 单次只读连通与触发测试（不写 store/）
  python3 workspaces/live_eval_20261214/watcher/live_watcher.py --once --dry-run

  # 单次生产轮询（写入 store/corpus_stream.jsonl、store/events/、store/watcher_state.json）
  python3 workspaces/live_eval_20261214/watcher/live_watcher.py --once

  # 7×24 守护进程模式并挂接赛跑回调
  python3 workspaces/live_eval_20261214/watcher/live_watcher.py --daemon --interval 60 \
      --on-trigger-cmd "python3 workspaces/live_eval_20261214/runners/live_race.py --event {event_path}"
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import unicodedata
import html
import json
import logging
import os
import pathlib
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

# ---- 路径注入（只读引用 schemas.py 与 fetch_wscn.py，不修改外部目录） ----
_WATCHER_DIR = pathlib.Path(__file__).resolve().parent
_LIVE_EVAL_ROOT = _WATCHER_DIR.parent
_WT_RECENT_ROOT = _LIVE_EVAL_ROOT.parents[1]
_FETCH_WSCN_DIR = _WT_RECENT_ROOT / "workspaces" / "recent_expectations_20261202" / "tools"

for _p in (str(_LIVE_EVAL_ROOT), str(_FETCH_WSCN_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import schemas  # type: ignore  # noqa: E402
from rag.releases import release, same_print, WINDOW_SECONDS
import fetch_wscn  # type: ignore  # noqa: E402

try:
    from .trigger_rules import (  # type: ignore
        NodeCatalog,
        TriggerDecision,
        evaluate_flash_trigger,
        evaluate_macro_trigger,
        is_noise_flash,
        is_valid_macro_value,
    )
except ImportError:
    from trigger_rules import (  # type: ignore  # noqa: E402
        NodeCatalog,
        TriggerDecision,
        evaluate_flash_trigger,
        evaluate_macro_trigger,
        is_noise_flash,
        is_valid_macro_value,
    )

logger = logging.getLogger("live_watcher")

LIVE_CHANNELS: Tuple[str, ...] = tuple(fetch_wscn.LIVE_CHANNELS)
MAX_LIVE_STATE_IDS = 20000
MAX_MACRO_STATE_IDS = 5000
MAX_VIP_STATE_IDS = 5000


# ---- 通用文本/时间/网络/原子写工具 ----

def clean_html_text(raw: str, preserve_paragraphs: bool = False) -> str:
    """安全剥离 HTML 标签并反转义实体，不丢失正文。"""
    if not raw:
        return ""
    if preserve_paragraphs:
        txt = re.sub(r"</(?:p|div|h[1-6]|li|tr|blockquote)>", "\n", raw, flags=re.I)
        txt = re.sub(r"<br\s*/?>", "\n", txt, flags=re.I)
        txt = re.sub(r"<[^>]+>", "", txt)
        txt = html.unescape(txt)
        lines = [re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in txt.splitlines()]
        txt = "\n".join(ln for ln in lines if ln)
        txt = re.sub(r"\n{3,}", "\n\n", txt).strip()
        return txt
    txt = re.sub(r"<[^>]+>", " ", raw)
    txt = html.unescape(txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def derive_short_title(title: str, body: str, max_len: int = 48) -> str:
    """快讯缺标题时从正文首句生成简洁可读标题。"""
    t = (title or "").strip()
    if t:
        return t
    b = (body or "").strip()
    if not b:
        return "(无标题)"
    first = re.split(r"[。！？!?；;\n]", b, maxsplit=1)[0].strip()
    cand = first or b
    if len(cand) > max_len:
        return cand[: max_len - 1] + "…"
    return cand


def normalized_flash(body: str) -> str:
    text = unicodedata.normalize("NFKC", body).strip().lower()
    prefix = r"^(?:【[^】]+】|(?:财联社|新华社|中新社|央视新闻|华尔街见闻)?(?:\d{4}年)?\d{1,2}月\d{1,2}日(?:讯|电)?|(?:财联社|新华社|央视新闻|华尔街见闻)[讯:])[\s,:。]*"
    for _ in range(3):
        text = re.sub(prefix, "", text)
    return re.sub(r"[\W_]", "", text)


def duplicate_flash(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a[:40] == b[:40] and set(re.findall(r"\d+", a)) == set(re.findall(r"\d+", b)):
        return True
    left, right = ({x[i:i+3] for i in range(len(x)-2)} for x in (a, b))
    return bool(left and right and len(left & right) >= .85 * len(left | right))


def ts_to_bjt_iso(ts: Any) -> str:
    """将 Unix 秒级时间戳安全转为标准 ISO-8601 BJT 字符串。"""
    if ts is None or ts == "":
        return schemas.now_bjt_iso()
    try:
        return datetime.datetime.fromtimestamp(float(ts), schemas.BJT).isoformat(timespec="seconds")
    except Exception:
        return schemas.now_bjt_iso()


def parse_iso_dt(iso_str: str) -> Optional[datetime.datetime]:
    if not iso_str:
        return None
    try:
        dt = datetime.datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=schemas.BJT)
        return dt
    except Exception:
        return None


def http_get_json(
    url: str,
    headers: Dict[str, str],
    timeout: int = 15,
    retries: int = 2,
    retry_backoff: float = 1.5,
) -> Dict[str, Any]:
    """带超时与退避重试的 JSON 拉取工具（日志绝不暴露 Cookie/Token）。"""
    last_exc: Optional[Exception] = None
    for attempt in range(1, max(1, retries) + 1):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
            raise ValueError(f"非预期 JSON 顶层结构：{type(data).__name__}")
        except Exception as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(retry_backoff * attempt)
    assert last_exc is not None
    raise last_exc


def atomic_write_json(path: pathlib.Path, payload: Dict[str, Any]) -> None:
    """同目录临时文件 + os.replace 原子落盘，避免守护进程崩溃损坏 JSON。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def append_jsonl(path: pathlib.Path, records: Sequence[Dict[str, Any]]) -> int:
    """标准 UTF-8 JSONL 追加写入。"""
    if not records:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        fh.flush()
    return len(records)


def find_latest_snapshot_dir(snapshots_root: Optional[pathlib.Path] = None) -> str:
    """自动查找 graph/50_recent/snapshots/ 下按修改时间/名称最新的冻结快照目录。"""
    root = snapshots_root or (schemas.RECENT_GRAPH_ROOT / "snapshots")
    if not root.exists():
        return ""
    dirs = [p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")]
    if not dirs:
        return ""
    dirs.sort(key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
    return str(dirs[0].resolve())


# ---- 三路华尔街见闻实时采集器 ----

def _fetch_single_live_channel(
    ch: str,
    headers: Dict[str, str],
    max_pages_per_channel: int,
    limit_per_page: int,
    timeout: int,
) -> Tuple[str, List[Dict[str, Any]], List[str]]:
    raw_items: List[Dict[str, Any]] = []
    errors: List[str] = []
    cursor = ""
    for _ in range(max(1, max_pages_per_channel)):
        url = (
            f"https://api-one-wscn.awtmt.com/apiv1/content/lives"
            f"?channel={urllib.parse.quote(ch)}&client=pc&limit={limit_per_page}"
        )
        if cursor:
            url += f"&cursor={urllib.parse.quote(cursor)}"
        try:
            d = http_get_json(url, headers, timeout=timeout, retries=2).get("data") or {}
        except Exception as exc:
            errors.append(f"live[{ch}]: {exc}")
            break
        items = d.get("items") or []
        if not items:
            break
        raw_items.extend(items)
        cursor = d.get("next_cursor") or ""
        if not cursor:
            break
    return ch, raw_items, errors


def fetch_live_flashes(
    headers: Dict[str, str],
    channels: Sequence[str] = LIVE_CHANNELS,
    max_pages_per_channel: int = 1,
    limit_per_page: int = 50,
    timeout: int = 15,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """并发拉取 7 频道实时快讯并按 id 合并去重，保留完整正文与频道列表。"""
    seen: Dict[str, Dict[str, Any]] = {}
    errors: List[str] = []
    channel_list = list(channels)
    if not channel_list:
        return [], []

    per_channel_results: Dict[str, Tuple[List[Dict[str, Any]], List[str]]] = {}
    if len(channel_list) == 1:
        ch, items, errs = _fetch_single_live_channel(
            channel_list[0], headers, max_pages_per_channel, limit_per_page, timeout
        )
        per_channel_results[ch] = (items, errs)
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(channel_list), 7)) as pool:
            futs = [
                pool.submit(
                    _fetch_single_live_channel,
                    ch,
                    headers,
                    max_pages_per_channel,
                    limit_per_page,
                    timeout,
                )
                for ch in channel_list
            ]
            for fut in futs:
                ch, items, errs = fut.result()
                per_channel_results[ch] = (items, errs)

    for ch in channel_list:
        items, ch_errs = per_channel_results.get(ch, ([], []))
        errors.extend(ch_errs)
        for it in items:
            lid = it.get("id")
            if lid is None:
                continue
            sid = str(lid)
            if sid in seen:
                if ch not in seen[sid]["channels"]:
                    seen[sid]["channels"].append(ch)
                seen[sid]["score"] = max(seen[sid]["score"], int(it.get("score") or 0))
                continue

            raw_text = it.get("content_text") or it.get("content") or ""
            body = clean_html_text(raw_text, preserve_paragraphs=False)
            raw_title = clean_html_text(it.get("title") or "", preserve_paragraphs=False)
            if not body and not raw_title:
                continue
            author_obj = it.get("author") or {}
            author_name = (
                author_obj.get("display_name") if isinstance(author_obj, dict) else ""
            ) or "华尔街见闻"
            ch_list = list(it.get("channels") or [])
            if ch not in ch_list:
                ch_list.insert(0, ch)
            seen[sid] = {
                "id": sid,
                "title": derive_short_title(raw_title, body),
                "raw_title": raw_title,
                "body": body or raw_title,
                "score": int(it.get("score") or 0),
                "channels": ch_list,
                "channel": ch_list[0] if ch_list else ch,
                "published_at": ts_to_bjt_iso(it.get("display_time")),
                "author": str(author_name).strip(),
                "url": str(it.get("uri") or f"https://wallstreetcn.com/livenews/{sid}"),
            }

    out = list(seen.values())
    # 按发布时间从旧到新排序，确保事件与语料流按时间顺序追加
    out.sort(key=lambda r: (r["published_at"], r["id"]))
    return out, errors


def fetch_macro_calendar(
    headers: Dict[str, str],
    now_bjt: Optional[datetime.datetime] = None,
    timeout: int = 15,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """拉取当日 + 次日（BJT，跨午夜前2小时自动回溯）全球宏观日历，完整保留 actual/forecast/previous/star/country。"""
    now_dt = now_bjt or datetime.datetime.now(schemas.BJT)
    today_start = now_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    start_ts = int(min(today_start, now_dt - datetime.timedelta(hours=2)).timestamp())
    end_ts = int((today_start + datetime.timedelta(days=2) - datetime.timedelta(seconds=1)).timestamp())
    url = f"https://api-one-wscn.awtmt.com/apiv1/finance/macrodatas?start={start_ts}&end={end_ts}"

    errors: List[str] = []
    try:
        items = (http_get_json(url, headers, timeout=timeout, retries=2).get("data") or {}).get("items") or []
    except Exception as exc:
        return [], [f"macro: {exc}"]

    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for x in items:
        mid = x.get("id")
        if mid is None:
            continue
        sid = str(mid)
        if sid in seen:
            continue
        seen.add(sid)
        out.append(
            {
                "id": sid,
                "title": str(x.get("title") or "").strip(),
                "country": str(x.get("country") or "").strip(),
                "star": int(x.get("importance") or 0),
                "actual": str(x.get("actual") or "").strip(),
                "forecast": str(x.get("forecast") or "").strip(),
                "previous": str(x.get("previous") or "").strip(),
                "revised": str(x.get("revised") or "").strip(),
                "unit": str(x.get("unit") or "").strip(),
                "published_at": ts_to_bjt_iso(x.get("public_date")),
                "url": "https://wallstreetcn.com/calendar",
            }
        )
    out.sort(key=lambda r: (r["published_at"], r["country"], r["id"]))
    return out, errors


def fetch_vip_feed(
    headers: Dict[str, str],
    max_pages: int = 2,
    timeout: int = 15,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """探测最新 VIP 深度研报/会员早报元数据流（主路 articles?is_priced=1 + 备路 vip-channel）。"""
    seen: Dict[str, Dict[str, Any]] = {}
    errors: List[str] = []

    cursor = ""
    for _ in range(max(1, max_pages)):
        url = "https://api-one-wscn.awtmt.com/apiv1/content/articles?is_priced=1&limit=20"
        if cursor:
            url += f"&cursor={urllib.parse.quote(cursor)}"
        try:
            d = http_get_json(url, headers, timeout=timeout, retries=2).get("data")
        except Exception as exc:
            errors.append(f"vip[articles]: {exc}")
            break
        if not isinstance(d, dict):
            break
        items = d.get("items") or []
        if not items:
            break
        for r in items:
            aid = r.get("id")
            if aid is None:
                continue
            sid = str(aid)
            if sid in seen:
                continue
            author_obj = r.get("author") or {}
            author_name = (
                author_obj.get("display_name") if isinstance(author_obj, dict) else ""
            ) or "华尔街见闻VIP"
            seen[sid] = {
                "id": sid,
                "title": clean_html_text(r.get("title") or ""),
                "summary": clean_html_text(r.get("content_short") or ""),
                "author": str(author_name).strip(),
                "published_at": ts_to_bjt_iso(r.get("display_time")),
                "url": str(r.get("uri") or f"https://wallstreetcn.com/articles/{sid}"),
                "vip_type": str(r.get("vip_type") or ""),
                "is_in_vip_privilege": bool(r.get("is_in_vip_privilege")),
                "body": "",
                "full_readable": False,
            }
        cursor = d.get("next_cursor") or ""
        if not cursor:
            break

    # 若主路因抖动返回空，自动降级拉取 vip-channel 信息流中的付费文章
    if not seen:
        fb_url = "https://api-one-wscn.awtmt.com/apiv1/content/information-flow?channel=vip-channel&accept=article&limit=20"
        try:
            items = (http_get_json(fb_url, headers, timeout=timeout, retries=2).get("data") or {}).get("items") or []
            for it in items:
                r = it.get("resource") or it
                if not r.get("is_priced"):
                    continue
                aid = r.get("id")
                if aid is None:
                    continue
                sid = str(aid)
                if sid in seen:
                    continue
                author_obj = r.get("author") or {}
                author_name = (
                    author_obj.get("display_name") if isinstance(author_obj, dict) else ""
                ) or "华尔街见闻VIP"
                seen[sid] = {
                    "id": sid,
                    "title": clean_html_text(r.get("title") or ""),
                    "summary": clean_html_text(r.get("content_short") or ""),
                    "author": str(author_name).strip(),
                    "published_at": ts_to_bjt_iso(r.get("display_time")),
                    "url": str(r.get("uri") or f"https://wallstreetcn.com/articles/{sid}"),
                    "vip_type": str(r.get("vip_type") or ""),
                    "is_in_vip_privilege": bool(r.get("is_in_vip_privilege")),
                    "body": "",
                    "full_readable": False,
                }
        except Exception as exc:
            errors.append(f"vip[fallback]: {exc}")

    out = list(seen.values())
    out.sort(key=lambda r: (r["published_at"], r["id"]))
    return out, errors


def fetch_vip_article_body(
    article_id: str,
    headers: Dict[str, str],
    timeout: int = 15,
) -> Tuple[str, bool]:
    """仅对新发现 VIP 文章按需拉取全文，避免重复请求。"""
    url = f"https://api-one-wscn.awtmt.com/apiv1/content/articles/{article_id}?extract=0"
    ad = http_get_json(url, headers, timeout=timeout, retries=2).get("data") or {}
    body = clean_html_text(ad.get("content") or "", preserve_paragraphs=True)
    full_readable = bool(body) and not bool(ad.get("is_need_pay"))
    return body, full_readable


# ---- 状态管理 ----

def _trim_ordered(ids: List[str], max_len: int) -> List[str]:
    if len(ids) <= max_len:
        return ids
    return ids[-max_len:]


@dataclass
class WatcherState:
    live_ids: List[str] = field(default_factory=list)
    recent_triggers: List[Dict[str, Any]] = field(default_factory=list)
    macro_ids: List[str] = field(default_factory=list)
    macro_pending_ids: List[str] = field(default_factory=list)
    vip_ids: List[str] = field(default_factory=list)
    updated_at: str = ""
    stats: Dict[str, int] = field(
        default_factory=lambda: {
            "polls": 0,
            "corpus_written": 0,
            "events_triggered": 0,
            "vip_queued": 0,
        }
    )

    @classmethod
    def load(cls, path: pathlib.Path) -> "WatcherState":
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            st = cls(
                live_ids=[str(x) for x in raw.get("live_ids", [])],
                recent_triggers=raw.get("recent_triggers", []),
                macro_ids=[str(x) for x in raw.get("macro_ids", [])],
                macro_pending_ids=[str(x) for x in raw.get("macro_pending_ids", [])],
                vip_ids=[str(x) for x in raw.get("vip_ids", [])],
                updated_at=str(raw.get("updated_at") or ""),
                stats=dict(raw.get("stats") or {}),
            )
            for k in ("polls", "corpus_written", "events_triggered", "vip_queued"):
                st.stats.setdefault(k, 0)
            return st
        except Exception as exc:
            logger.warning("读取状态文件失败，将使用空状态重建：%s", exc)
            return cls()

    def save(self, path: pathlib.Path) -> None:
        self.live_ids = _trim_ordered(self.live_ids, MAX_LIVE_STATE_IDS)
        self.macro_ids = _trim_ordered(self.macro_ids, MAX_MACRO_STATE_IDS)
        self.macro_pending_ids = _trim_ordered(self.macro_pending_ids, MAX_MACRO_STATE_IDS)
        self.vip_ids = _trim_ordered(self.vip_ids, MAX_VIP_STATE_IDS)
        self.updated_at = schemas.now_bjt_iso()
        payload = {
            "version": 1,
            "updated_at": self.updated_at,
            "live_ids": self.live_ids,
            "recent_triggers": self.recent_triggers,
            "macro_ids": self.macro_ids,
            "macro_pending_ids": self.macro_pending_ids,
            "vip_ids": self.vip_ids,
            "stats": self.stats,
        }
        atomic_write_json(path, payload)


# ---- 核心监听引擎 ----

@dataclass
class WatcherConfig:
    store_dir: pathlib.Path = field(default_factory=lambda: schemas.STORE_DIR)
    snapshots_root: pathlib.Path = field(default_factory=lambda: schemas.RECENT_GRAPH_ROOT / "snapshots")
    live_pages: int = 1
    vip_pages: int = 2
    skip_vip: bool = False
    dry_run: bool = False
    max_age_minutes: int = 0  # 0 表示不按年龄拦截（适合 --once 与测试）；daemon 模式默认 60
    on_trigger_cmd: str = ""
    callback_timeout: int = 300
    callback_async: bool = False
    http_timeout: int = 15
    use_agent_gate: bool = False  # True 时对通过初筛的候选快讯追加 deepseek-flash (~0.9s) 智能把关

    @property
    def state_path(self) -> pathlib.Path:
        return self.store_dir / "watcher_state.json"

    @property
    def events_dir(self) -> pathlib.Path:
        return self.store_dir / "events"

    @property
    def corpus_stream_path(self) -> pathlib.Path:
        return self.store_dir / "corpus_stream.jsonl"

    @property
    def evolution_queue_path(self) -> pathlib.Path:
        return self.store_dir / "evolution_queue.jsonl"


def format_macro_body(item: Dict[str, Any]) -> str:
    """将宏观日历条目格式化为客观事实正文（不含事后行情复盘）。"""
    country = item.get("country") or ""
    title = item.get("title") or ""
    unit = item.get("unit") or ""
    actual = item.get("actual") or ""
    forecast = item.get("forecast") or "未披露"
    previous = item.get("previous") or "未披露"
    revised = item.get("revised") or ""
    star = item.get("star") or 0

    def _u(v: str) -> str:
        if not v or v == "未披露":
            return v
        if unit and not v.endswith(unit):
            return f"{v}{unit}"
        return v

    parts = [
        f"{country}{title}".strip(),
        f"今值={_u(actual)}",
        f"市场预期={_u(forecast)}",
        f"前值={_u(previous)}",
    ]
    if is_valid_macro_value(revised):
        parts.append(f"修正值={_u(revised)}")
    parts.append(f"重要性={star}星")
    return "｜".join(parts)


class LiveWatcher:
    """华尔街见闻 24/7 实时监听与高冲击触发引擎（支持依赖注入用于隔离单测）。"""

    def __init__(
        self,
        config: Optional[WatcherConfig] = None,
        catalog: Optional[NodeCatalog] = None,
        headers_provider: Optional[Callable[[], Tuple[Dict[str, str], bool]]] = None,
        fetch_lives_fn: Optional[Callable[..., Tuple[List[Dict[str, Any]], List[str]]]] = None,
        fetch_macro_fn: Optional[Callable[..., Tuple[List[Dict[str, Any]], List[str]]]] = None,
        fetch_vip_fn: Optional[Callable[..., Tuple[List[Dict[str, Any]], List[str]]]] = None,
        fetch_vip_body_fn: Optional[Callable[..., Tuple[str, bool]]] = None,
        now_fn: Optional[Callable[[], datetime.datetime]] = None,
    ) -> None:
        self.config = config or WatcherConfig()
        self.catalog = catalog or NodeCatalog()
        self._headers_provider = headers_provider or fetch_wscn.build_headers
        self._fetch_lives_fn = fetch_lives_fn or fetch_live_flashes
        self._fetch_macro_fn = fetch_macro_fn or fetch_macro_calendar
        self._fetch_vip_fn = fetch_vip_fn or fetch_vip_feed
        self._fetch_vip_body_fn = fetch_vip_body_fn or fetch_vip_article_body
        self._now_fn = now_fn or (lambda: datetime.datetime.now(schemas.BJT))
        self.state = WatcherState.load(self.config.state_path)

    def _is_too_old_for_race(self, published_at: str, now_dt: datetime.datetime) -> bool:
        if self.config.max_age_minutes <= 0:
            return False
        pub_dt = parse_iso_dt(published_at)
        if pub_dt is None:
            return False
        age_sec = (now_dt - pub_dt).total_seconds()
        return age_sec > self.config.max_age_minutes * 60

    def _make_event_id(self, prefix: str, source_id: str, now_dt: datetime.datetime) -> str:
        safe_sid = re.sub(r"[^A-Za-z0-9_-]", "", str(source_id)) or "unknown"
        return f"{prefix}-{now_dt.strftime('%Y%m%d-%H%M%S')}-wscn-{safe_sid}"

    def _run_trigger_callback(self, event: schemas.LiveEvent, event_path: pathlib.Path) -> Dict[str, Any]:
        cmd_tpl = (self.config.on_trigger_cmd or "").strip()
        if not cmd_tpl:
            return {"invoked": False}
        tokens = shlex.split(cmd_tpl)
        has_placeholder = any(("{event_path}" in tok or "{event_id}" in tok) for tok in tokens)
        cmd = [
            tok.replace("{event_path}", str(event_path)).replace("{event_id}", event.event_id)
            for tok in tokens
        ]
        if not has_placeholder:
            cmd.append(str(event_path))

        env = os.environ.copy()
        env["LIVE_EVENT_PATH"] = str(event_path)
        env["LIVE_EVENT_ID"] = event.event_id
        try:
            if self.config.callback_async:
                proc = subprocess.Popen(cmd, env=env)
                return {"invoked": True, "async": True, "pid": proc.pid, "cmd": cmd}
            res = subprocess.run(
                cmd,
                env=env,
                timeout=self.config.callback_timeout,
                capture_output=True,
                text=True,
            )
            return {
                "invoked": True,
                "async": False,
                "returncode": res.returncode,
                "stderr_tail": (res.stderr or "")[-200:],
            }
        except Exception as exc:
            logger.error("触发回调执行异常（不影响守护进程运行）：%s", exc)
            return {"invoked": True, "error": str(exc)}

    def poll_once(self) -> Dict[str, Any]:
        """执行单次三路并发采集、去重、水文过滤、语料写入、触发闸门评估与落盘。"""
        t_start = time.monotonic()
        self.catalog.reload_if_changed()
        fetch_now_dt = self._now_fn()
        headers, has_cookie = self._headers_provider()
        snapshot_dir = find_latest_snapshot_dir(self.config.snapshots_root)

        live_seen: Set[str] = set(self.state.live_ids)
        macro_landed: Set[str] = set(self.state.macro_ids)
        macro_pending: Set[str] = set(self.state.macro_pending_ids)
        vip_seen: Set[str] = set(self.state.vip_ids)

        corpus_batch: List[Dict[str, Any]] = []
        evo_batch: List[Dict[str, Any]] = []
        triggered_events: List[schemas.LiveEvent] = []
        triggered_paths: List[str] = []
        callback_results: List[Dict[str, Any]] = []
        errors: List[str] = []

        # ---- 并发拉取三路数据源（7 频道快讯 + 宏观日历 + VIP 研报流） ----
        lives_raw: List[Dict[str, Any]] = []
        macro_raw: List[Dict[str, Any]] = []
        vip_raw: List[Dict[str, Any]] = []

        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            fut_lives = pool.submit(
                self._fetch_lives_fn,
                headers,
                channels=LIVE_CHANNELS,
                max_pages_per_channel=self.config.live_pages,
                timeout=self.config.http_timeout,
            )
            fut_macro = pool.submit(
                self._fetch_macro_fn,
                headers,
                now_bjt=fetch_now_dt,
                timeout=self.config.http_timeout,
            )
            fut_vip = (
                None
                if self.config.skip_vip
                else pool.submit(
                    self._fetch_vip_fn,
                    headers,
                    max_pages=self.config.vip_pages,
                    timeout=self.config.http_timeout,
                )
            )

            try:
                lives_raw, live_errs = fut_lives.result()
                errors.extend(live_errs)
            except Exception as exc:
                errors.append(f"lives_fatal: {exc}")

            try:
                macro_raw, macro_errs = fut_macro.result()
                errors.extend(macro_errs)
            except Exception as exc:
                errors.append(f"macro_fatal: {exc}")

            if fut_vip is not None:
                try:
                    vip_raw, vip_errs = fut_vip.result()
                    errors.extend(vip_errs)
                except Exception as exc:
                    errors.append(f"vip_fatal: {exc}")

        # 采集返回后锁定捕获时刻，确保本轮所有新事件的 published_at <= detected_at（防截点倒挂）
        now_dt = self._now_fn()
        detected_iso = now_dt.isoformat(timespec="seconds")

        # ---- 1. 7 频道实时快讯 ----
        live_new_count = 0
        live_noise_count = gate_errors = duplicates = 0
        now_ts = now_dt.timestamp()
        recent = self.state.recent_triggers = [
            x for x in self.state.recent_triggers if 0 <= now_ts - x["ts"] <= WINDOW_SECONDS
        ]
        live_digest_skipped = 0
        live_valid_count = 0
        live_stale_skipped = 0
        live_triggered_count = 0

        for item in lives_raw:
            sid = str(item["id"])
            if sid in live_seen:
                continue
            live_seen.add(sid)
            self.state.live_ids.append(sid)
            live_new_count += 1

            title = str(item.get("title") or "")
            body = str(item.get("body") or "")
            score = int(item.get("score") or 0)
            published_at = str(item.get("published_at") or detected_iso)

            decision: TriggerDecision = evaluate_flash_trigger(title, body, score, self.catalog)
            if decision.is_noise:
                live_noise_count += 1
            if decision.rule == "digest_or_preview":
                live_digest_skipped += 1

            body_text = (body or title).strip()
            if not body_text:
                live_noise_count += 1
                continue

            live_valid_count += 1
            corpus_batch.append(
                {
                    "doc_id": f"wscn-live-{sid}",
                    "source_kind": "live_flash",
                    "title": derive_short_title(title, body_text),
                    "author": str(item.get("author") or "华尔街见闻"),
                    "published_at": published_at,
                    "url": str(item.get("url") or f"https://wallstreetcn.com/livenews/{sid}"),
                    "body_text": body_text,
                }
            )

            # Code 初筛放行后，若开启 use_agent_gate，由 deepseek-flash (~0.9s) 做最终一手突发把关
            should_trigger = decision.triggered and not decision.is_noise
            normalized = normalized_flash(body_text)
            key = release(body_text)
            dt = parse_iso_dt(published_at)
            published = dt.timestamp() if dt else None
            if should_trigger and (same_print(key, published, recent) or any(
                duplicate_flash(normalized, x["body"]) for x in recent
                if x.get("body") and not (key and x.get("release"))
            )):
                duplicates += 1
                continue
            trigger_reason = decision.trigger_reason
            if should_trigger and self.config.use_agent_gate and not self._is_too_old_for_race(published_at, now_dt):
                try:
                    from watcher import agent_gate as _ag
                    verdict = _ag.judge_flash_with_agent(
                        title=derive_short_title(title, body_text),
                        body=body_text,
                        score=score,
                        rule_hint=trigger_reason,
                        candidate_nodes=decision.candidate_nodes,
                    )
                    if not verdict.get("ok") or not isinstance(verdict.get("trigger"), bool):
                        gate_errors += 1
                        should_trigger = False
                        logger.warning("gate_error sid=%s reason=%s", sid, verdict.get("reason", "invalid"))
                    else:
                        if not verdict.get("trigger"):
                            should_trigger = False
                            logger.info(
                                "[AGENT GATE REJECT] sid=%s (%.2fs) %s | %s",
                                sid, verdict.get("latency_sec", 0.0), verdict.get("reason", ""),
                                derive_short_title(title, body_text)[:40],
                            )
                        else:
                            trigger_reason = f"{trigger_reason}+agent:{verdict.get('category','ok')}"
                except Exception as exc:
                    gate_errors += 1
                    should_trigger = False
                    logger.warning("gate_error sid=%s type=%s", sid, type(exc).__name__)

            if should_trigger:
                if self._is_too_old_for_race(published_at, now_dt):
                    live_stale_skipped += 1
                    continue
                ev = schemas.LiveEvent(
                    event_id=self._make_event_id("live", sid, now_dt),
                    source_kind="live_flash",
                    source_id=sid,
                    title=derive_short_title(title, body_text),
                    body=body_text,
                    published_at=published_at,
                    detected_at=detected_iso,
                    trigger_reason=trigger_reason,
                    channel=str(item.get("channel") or ""),
                    url=str(item.get("url") or f"https://wallstreetcn.com/livenews/{sid}"),
                    calendar_meta={},
                    candidate_nodes=decision.candidate_nodes,
                    snapshot_dir=snapshot_dir,
                )
                triggered_events.append(ev)
                recent.append({"ts": now_ts, "body": normalized, "release": key, "published": published})
                live_triggered_count += 1

        # ---- 2. 全球宏观日历（当日 + 次日，捕获 actual 由空变非空落地瞬间） ----
        macro_pending_count = 0
        macro_newly_landed_count = 0
        macro_transitioned_count = 0
        macro_stale_skipped = 0
        macro_triggered_count = macro_duplicates = 0

        for item in macro_raw:
            mid = str(item["id"])
            if mid in macro_landed:
                continue

            actual = item.get("actual")
            if not is_valid_macro_value(actual):
                macro_pending_count += 1
                if mid not in macro_pending:
                    macro_pending.add(mid)
                    self.state.macro_pending_ids.append(mid)
                continue

            # actual 已非空且未在已落地集合中 -> 捕获到新落地宏观数据！
            was_pending = mid in macro_pending
            if was_pending:
                macro_pending.discard(mid)
                self.state.macro_pending_ids = [x for x in self.state.macro_pending_ids if x != mid]
                macro_transitioned_count += 1

            macro_landed.add(mid)
            self.state.macro_ids.append(mid)
            macro_newly_landed_count += 1

            country = str(item.get("country") or "")
            raw_title = str(item.get("title") or "")
            full_title = f"{country} {raw_title}".strip() if country and not raw_title.startswith(country) else raw_title
            body_text = format_macro_body(item)
            published_at = str(item.get("published_at") or detected_iso)

            corpus_batch.append(
                {
                    "doc_id": f"wscn-macro-{mid}",
                    "source_kind": "macro_calendar",
                    "title": full_title,
                    "author": "华尔街见闻宏观日历",
                    "published_at": published_at,
                    "url": str(item.get("url") or "https://wallstreetcn.com/calendar"),
                    "body_text": body_text,
                }
            )

            decision = evaluate_macro_trigger(item, self.catalog)
            if decision.triggered:
                # 若是实时观察到 actual 由空跳变非空（was_pending=True），即使官方延迟发布也绝不误判过期
                if not was_pending and self._is_too_old_for_race(published_at, now_dt):
                    macro_stale_skipped += 1
                    continue
                key = release(body_text)
                dt = parse_iso_dt(published_at)
                published = dt.timestamp() if dt else None
                if same_print(key, published, recent):
                    macro_duplicates += 1
                    continue
                if key:
                    recent.append({"ts": now_ts, "release": key, "published": published})
                ev = schemas.LiveEvent(
                    event_id=self._make_event_id("macro", mid, now_dt),
                    source_kind="macro_calendar",
                    source_id=mid,
                    title=full_title,
                    body=body_text,
                    published_at=published_at,
                    detected_at=detected_iso,
                    trigger_reason=decision.trigger_reason,
                    channel="macrodatas",
                    url=str(item.get("url") or "https://wallstreetcn.com/calendar"),
                    calendar_meta={
                        "actual": str(item.get("actual") or ""),
                        "forecast": str(item.get("forecast") or ""),
                        "previous": str(item.get("previous") or ""),
                        "revised": str(item.get("revised") or ""),
                        "unit": str(item.get("unit") or ""),
                        "country": country,
                        "star": int(item.get("star") or 0),
                        "transitioned_from_pending": was_pending,
                    },
                    candidate_nodes=decision.candidate_nodes,
                    snapshot_dir=snapshot_dir,
                )
                triggered_events.append(ev)
                macro_triggered_count += 1

        # ---- 3. 新 VIP 深度研报/会员早报探测（绝不触发 G1–G4 赛跑，仅入语料流与管线 B 演化队列） ----
        vip_new_count = 0
        vip_full_unlocked = 0

        if not self.config.skip_vip:
            for art in vip_raw:
                aid = str(art["id"])
                if aid in vip_seen:
                    continue
                vip_seen.add(aid)
                self.state.vip_ids.append(aid)
                vip_new_count += 1

                body = str(art.get("body") or "")
                full_readable = bool(art.get("full_readable"))
                if not body and has_cookie and not self.config.dry_run:
                    try:
                        body, full_readable = self._fetch_vip_body_fn(
                            aid, headers, timeout=self.config.http_timeout
                        )
                    except Exception as exc:
                        errors.append(f"vip_body[{aid}]: {exc}")
                if full_readable:
                    vip_full_unlocked += 1

                final_body = (body or str(art.get("summary") or art.get("title") or "")).strip()
                title = str(art.get("title") or derive_short_title("", final_body))
                published_at = str(art.get("published_at") or detected_iso)
                url = str(art.get("url") or f"https://wallstreetcn.com/articles/{aid}")
                cand_nodes, _ = self.catalog.match(f"{title}\n{final_body[:1200]}")

                if final_body:
                    corpus_batch.append(
                        {
                            "doc_id": f"wscn-vip-{aid}",
                            "source_kind": "vip_article",
                            "title": title,
                            "author": str(art.get("author") or "华尔街见闻VIP"),
                            "published_at": published_at,
                            "url": url,
                            "body_text": final_body,
                        }
                    )

                evo_id = f"evo-vip-{aid}"
                evo_batch.append(
                    {
                        "queue_id": evo_id,
                        "event_id": evo_id,
                        "route": "pipeline_b",
                        "pipeline": "B",
                        "source_kind": "vip_article",
                        "doc_id": f"wscn-vip-{aid}",
                        "source_id": aid,
                        "title": title,
                        "author": str(art.get("author") or "华尔街见闻VIP"),
                        "published_at": published_at,
                        "detected_at": detected_iso,
                        "trigger_reason": "vip_article_pipeline_b",
                        "channel": "vip",
                        "url": url,
                        "vip_type": str(art.get("vip_type") or ""),
                        "full_readable": full_readable,
                        "body_chars": len(final_body),
                        "candidate_nodes": cand_nodes,
                        "status": "pending",
                        "enqueued_at": detected_iso,
                        "consumed_at": "",
                        "consumer_note": "",
                        "race_file": "",
                        "event_file": "",
                    }
                )

        # ---- 4. 持久化落盘（dry-run 模式下绝对不写任何 store/ 文件） ----
        if not self.config.dry_run:
            self.config.store_dir.mkdir(parents=True, exist_ok=True)
            self.config.events_dir.mkdir(parents=True, exist_ok=True)
            append_jsonl(self.config.corpus_stream_path, corpus_batch)
            append_jsonl(self.config.evolution_queue_path, evo_batch)

            for ev in triggered_events:
                ev_path = self.config.events_dir / f"{ev.event_id}.json"
                atomic_write_json(ev_path, ev.to_dict())
                triggered_paths.append(str(ev_path))
                if self.config.on_trigger_cmd:
                    cb = self._run_trigger_callback(ev, ev_path)
                    callback_results.append(cb)

            self.state.stats["polls"] = self.state.stats.get("polls", 0) + 1
            self.state.stats["corpus_written"] = self.state.stats.get("corpus_written", 0) + len(corpus_batch)
            self.state.stats["events_triggered"] = self.state.stats.get("events_triggered", 0) + len(triggered_events)
            self.state.stats["vip_queued"] = self.state.stats.get("vip_queued", 0) + len(evo_batch)
            self.state.save(self.config.state_path)

        elapsed_sec = round(time.monotonic() - t_start, 2)
        return {
            "detected_at": detected_iso,
            "elapsed_sec": elapsed_sec,
            "dry_run": self.config.dry_run,
            "vip_cookie_loaded": has_cookie,
            "snapshot_dir": snapshot_dir,
            "catalog_nodes": len(self.catalog.all_nodes),
            "active_expectation_nodes": len(self.catalog.active_expectation_nodes),
            "lives": {
                "fetched": len(lives_raw),
                "new": live_new_count,
                "noise_filtered": live_noise_count,
                "gate_error": gate_errors,
                "duplicate_skipped": duplicates,
                "digest_skipped": live_digest_skipped,
                "valid_for_corpus": live_valid_count,
                "stale_skipped": live_stale_skipped,
                "triggered": live_triggered_count,
            },
            "macro": {
                "fetched": len(macro_raw),
                "pending_empty_actual": macro_pending_count,
                "newly_landed": macro_newly_landed_count,
                "transitioned_from_pending": macro_transitioned_count,
                "stale_skipped": macro_stale_skipped,
                "duplicate_skipped": macro_duplicates,
                "triggered": macro_triggered_count,
            },
            "vip": {
                "fetched": len(vip_raw),
                "new": vip_new_count,
                "full_unlocked": vip_full_unlocked,
                "queued_pipeline_b": len(evo_batch),
            },
            "corpus_records_prepared": len(corpus_batch),
            "triggered_events": [ev.to_dict() for ev in triggered_events],
            "triggered_paths": triggered_paths,
            "callbacks": callback_results,
            "errors": errors,
        }


# ---- CLI 展示与 7×24 守护循环 ----

def _print_report(report: Dict[str, Any]) -> None:
    mode = "DRY-RUN" if report["dry_run"] else "LIVE"
    l = report["lives"]
    m = report["macro"]
    v = report["vip"]
    print(
        f"[{report['detected_at']}] [{mode}] 耗时={report.get('elapsed_sec', 0):.2f}s | "
        f"VIP凭证={'已加载' if report['vip_cookie_loaded'] else '未配置'} | "
        f"快照={pathlib.Path(report['snapshot_dir']).name if report['snapshot_dir'] else '(空)'} | "
        f"慢层节点={report['catalog_nodes']} (活跃预期={report['active_expectation_nodes']})"
    )
    print(
        f"  • 7频道快讯：拉取={l['fetched']}，新增={l['new']}，滤除水文={l['noise_filtered']}，"
        + (f"拦截摘要/提醒={l['digest_skipped']}，" if l.get("digest_skipped") else "")
        + f"入语料流={l['valid_for_corpus']}，高冲击触发={l['triggered']}"
        + (f"（过期跳过={l['stale_skipped']}）" if l["stale_skipped"] else "")
    )
    print(
        f"  • 宏观日历 ：拉取={m['fetched']}，待公布={m['pending_empty_actual']}，"
        f"新落地={m['newly_landed']}（空→实跳变={m['transitioned_from_pending']}），高冲击触发={m['triggered']}"
        + (f"（过期跳过={m['stale_skipped']}）" if m["stale_skipped"] else "")
    )
    print(
        f"  • VIP 研报 ：探测={v['fetched']}，新篇={v['new']}，入管线B演化队列={v['queued_pipeline_b']}"
        + (f"，全文解锁={v['full_unlocked']}" if not report["dry_run"] else "（dry-run跳过正文拉取）")
    )
    print(f"  • 同源语料 ：本轮准备写入 corpus_stream.jsonl = {report['corpus_records_prepared']} 条")

    evs = report["triggered_events"]
    if evs:
        print(f"  • 命中高冲击事件（{len(evs)} 条）：")
        for idx, ev in enumerate(evs, 1):
            nodes = ",".join(ev.get("candidate_nodes") or []) or "(无)"
            print(
                f"    [{idx}] {ev['event_id']} | {ev['source_kind']} | {ev['trigger_reason']} | "
                f"节点=[{nodes}] | {ev['published_at']} | {ev['title']}"
            )
    else:
        print("  • 命中高冲击事件：0 条")

    if report["errors"]:
        print(f"  • 采集告警（{len(report['errors'])} 条）：{'; '.join(report['errors'][:5])}")


def run_daemon(watcher: LiveWatcher, interval: int) -> None:
    """7×24 守护进程循环，带指数退避重试与优雅信号退出。"""
    stop_flag = False

    def _handle_signal(signum: int, _frame: Any) -> None:
        nonlocal stop_flag
        stop_flag = True
        logger.info("收到退出信号 %s，将在本轮结束后优雅停止。", signum)

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    consecutive_errors = 0
    logger.info("启动 24/7 华尔街见闻实时监听守护进程，轮询间隔=%ds，dry_run=%s", interval, watcher.config.dry_run)

    while not stop_flag:
        t0 = time.monotonic()
        try:
            report = watcher.poll_once()
            _print_report(report)
            consecutive_errors = 0
            sleep_sec = max(1.0, interval - (time.monotonic() - t0))
        except KeyboardInterrupt:
            break
        except Exception as exc:
            consecutive_errors += 1
            sleep_sec = min(float(interval) * (2 ** min(consecutive_errors, 4)), 600.0)
            logger.exception("本轮轮询异常（连续第 %d 次），%.1fs 后退避重试：%s", consecutive_errors, sleep_sec, exc)

        # 分段睡眠以快速响应 SIGTERM/SIGINT
        deadline = time.monotonic() + sleep_sec
        while not stop_flag and time.monotonic() < deadline:
            time.sleep(min(1.0, max(0.1, deadline - time.monotonic())))


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Part 1: 24/7 华尔街见闻实时事件监听与高冲击触发闸门")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="单次扫描后退出（默认模式）")
    mode.add_argument("--daemon", action="store_true", help="7×24 守护进程循环模式")
    ap.add_argument("--interval", type=int, default=60, help="守护进程轮询周期（秒，默认 60）")
    ap.add_argument("--dry-run", action="store_true", help="只读演练模式：绝不写 store/，只打印命中结果")
    ap.add_argument("--on-trigger-cmd", default="", help="高冲击事件触发时的回调命令模板（支持 {event_path} / {event_id}）")
    ap.add_argument("--callback-timeout", type=int, default=300, help="同步回调超时时间（秒）")
    ap.add_argument("--callback-async", action="store_true", help="异步 Popen 拉起回调，不阻塞轮询")
    ap.add_argument("--live-pages", type=int, default=1, help="每个快讯频道拉取页数（每页 50 条，默认 1）")
    ap.add_argument("--vip-pages", type=int, default=2, help="VIP 研报流拉取页数（默认 2）")
    ap.add_argument("--skip-vip", action="store_true", help="跳过 VIP 研报流探测")
    ap.add_argument(
        "--max-age-minutes",
        type=int,
        default=None,
        help="超过该分钟数的历史条目只入语料流不触发赛跑（--once 默认 0 不限，--daemon 默认 60）",
    )
    ap.add_argument("--store-dir", default="", help="覆盖默认 store/ 目录（用于演练或沙盒）")
    ap.add_argument("--http-timeout", type=int, default=15, help="单次 HTTP 请求超时（秒）")
    ap.add_argument("--json-summary", action="store_true", help="在 --once 结尾额外输出 JSON 统计")
    return ap


def main(argv: Optional[Sequence[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    args = build_arg_parser().parse_args(argv)

    is_daemon = bool(args.daemon)
    max_age = args.max_age_minutes
    if max_age is None:
        max_age = 60 if is_daemon else 0

    cfg = WatcherConfig(
        store_dir=pathlib.Path(args.store_dir).resolve() if args.store_dir else schemas.STORE_DIR,
        live_pages=max(1, args.live_pages),
        vip_pages=max(1, args.vip_pages),
        skip_vip=bool(args.skip_vip),
        dry_run=bool(args.dry_run),
        max_age_minutes=max(0, max_age),
        on_trigger_cmd=args.on_trigger_cmd,
        callback_timeout=max(5, args.callback_timeout),
        callback_async=bool(args.callback_async),
        http_timeout=max(5, args.http_timeout),
    )

    watcher = LiveWatcher(config=cfg)
    if is_daemon:
        run_daemon(watcher, interval=max(5, args.interval))
        return 0

    report = watcher.poll_once()
    _print_report(report)
    if args.json_summary:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
