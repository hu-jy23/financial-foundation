"""Yahoo Finance 分钟级（1m）与日级（1d）行情抓取、入场成本价锁定及多窗口收益率回填模块。

核心收益衡量逻辑：
1. 入场成本价 entry_price：给定选手完成研判时刻 t_done（BJT ISO），严格取
   `ts_utc >= floor_minute(t_done) + 60` 的第一根有效 `1m` K 线的 `open` 价格
   （即“出结果后下一分钟的 Open”）。
   - 若 t_done 落在休市/隔夜/周末时段，entry_ts 自动顺延至下一交易时段首根开盘 Open，
     并将 `session_type` 标记为 `"overnight_next_open"`，以便与 `"continuous_intraday"` 分开统计。
2. 多窗口收益率：计算从 `entry_price` 到 `+30m`、`+2h`、`+1d`（24h 或次一交易日收盘）的
   原始涨跌幅 `raw_ret` 及按方向折算的策略收益率 `signed_ret`：
   - `bullish` 取 `+raw_ret`，`bearish` 取 `-raw_ret`，`neutral` 为 `None`；
   - 对 `^TNX` 等收益率代码（`invert_yield=True`）及单体货币（如“日元”→`JPY=X`, `invert_fx=True`）
     自动反向折算，避免方向算反；
   - 未到期或尚未开盘的窗口返回 `None` 并标记 `status="pending"`，支持后续定时 `backfill` 自动补齐。

CLI 用法：
  python3 workspaces/live_eval_20261214/market/quote_tracker.py fetch --ticker NVDA --range 1d
  python3 workspaces/live_eval_20261214/market/quote_tracker.py backfill
"""
from __future__ import annotations

import argparse
import bisect
import concurrent.futures
import datetime
import hashlib
import json
import math
import os
import pathlib
import random
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

# 兼容包导入与直接脚本运行
_MARKET_DIR = pathlib.Path(__file__).resolve().parent
_LIVE_EVAL_ROOT = _MARKET_DIR.parent
if str(_LIVE_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_LIVE_EVAL_ROOT))

from schemas import BJT, QUOTES_DIR, RACES_DIR, UTC, now_bjt_iso, now_utc_ts  # noqa: E402

try:
    from .ticker_map import resolve_ticker
except ImportError:
    from ticker_map import resolve_ticker  # type: ignore

YAHOO_HOSTS = (
    "https://query1.finance.yahoo.com",
    "https://query2.finance.yahoo.com",
)
YAHOO_USER_AGENT = "Mozilla/5.0"

# 默认评估窗口（秒）：覆盖 30m / 1h / 2h / 4h / 6h / 12h / 1d / 2d / 3d / 4d / 1w 十一档
WINDOWS_SEC: Dict[str, int] = {
    "30m": 30 * 60,
    "1h": 1 * 3600,
    "2h": 2 * 3600,
    "4h": 4 * 3600,
    "6h": 6 * 3600,
    "12h": 12 * 3600,
    "1d": 24 * 3600,
    "2d": 2 * 24 * 3600,
    "3d": 3 * 24 * 3600,
    "4d": 4 * 24 * 3600,
    "1w": 7 * 24 * 3600,
}

# 缓存配置（默认短缓存，避免频繁并发请求触发 Yahoo 限流）
DEFAULT_1M_CACHE_TTL_SEC = 45
DEFAULT_1D_CACHE_TTL_SEC = 1800
_MEM_CACHE: Dict[Tuple[str, str, str, Optional[int], Optional[int]], Tuple[float, List[Dict[str, Any]]]] = {}
_MEM_CACHE_LOCK = threading.Lock()


def _default_cache_dir() -> pathlib.Path:
    env_dir = os.environ.get("LIVE_EVAL_QUOTE_CACHE_DIR", "").strip()
    if env_dir:
        return pathlib.Path(env_dir)
    return pathlib.Path(tempfile.gettempdir()) / "live_eval_20261214_quote_cache"


def clear_quote_cache(clear_disk: bool = False, cache_dir: Optional[pathlib.Path] = None) -> None:
    """清空内存缓存（可选同时清理磁盘短缓存）。"""
    with _MEM_CACHE_LOCK:
        _MEM_CACHE.clear()
    if clear_disk:
        cdir = cache_dir or _default_cache_dir()
        if cdir.exists():
            for p in cdir.glob("*.json"):
                try:
                    p.unlink()
                except OSError:
                    pass


# ---- 时间工具 ----
def parse_iso_to_utc(iso_str: str) -> float:
    """解析 ISO-8601 时间字符串为 UTC 时间戳（秒）；无时区时默认按 BJT(+08:00) 解析。"""
    s = (iso_str or "").strip()
    if not s:
        raise ValueError("空的 ISO 时间字符串")
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=BJT)
    return dt.astimezone(UTC).timestamp()


def ts_to_bjt_iso(ts_utc: float) -> str:
    return datetime.datetime.fromtimestamp(ts_utc, tz=BJT).isoformat(timespec="seconds")


def floor_minute_ts(ts_utc: float) -> int:
    """向下取整到整分钟 UTC 时间戳（秒）。"""
    return int(math.floor(ts_utc / 60.0)) * 60


def normalize_direction(direction: str) -> str:
    d = (direction or "").strip().lower()
    if d in {"bullish", "long", "buy", "up", "positive", "看多", "利好", "偏多", "做多"}:
        return "bullish"
    if d in {"bearish", "short", "sell", "down", "negative", "看空", "利空", "偏空", "做空"}:
        return "bearish"
    return "neutral"


# ---- Yahoo Finance 抓取层 ----
def _cache_file_path(cache_dir: pathlib.Path, cache_key: Tuple[Any, ...]) -> pathlib.Path:
    raw = "|".join(str(x) for x in cache_key)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    safe_ticker = "".join(ch if ch.isalnum() else "_" for ch in str(cache_key[0]))[:20]
    return cache_dir / f"{safe_ticker}_{cache_key[1]}_{digest}.json"


def _read_disk_cache(path: pathlib.Path, ttl_sec: int) -> Optional[List[Dict[str, Any]]]:
    if not path.exists():
        return None
    try:
        age = time.time() - path.stat().st_mtime
        if age > ttl_sec:
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(payload, dict) and isinstance(payload.get("bars"), list):
            return payload["bars"]
    except Exception:
        return None
    return None


def _write_disk_cache(path: pathlib.Path, bars: List[Dict[str, Any]]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".tmp.{os.getpid()}.{threading.get_ident()}")
        tmp.write_text(
            json.dumps({"cached_at": now_bjt_iso(), "bars": bars}, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(tmp, path)
    except Exception:
        pass


def _parse_yahoo_chart_payload(payload: Dict[str, Any], include_date: bool = False) -> List[Dict[str, Any]]:
    chart = payload.get("chart") or {}
    err = chart.get("error")
    if err:
        raise ValueError(f"Yahoo Finance 返回错误: {err}")
    results = chart.get("result") or []
    if not results:
        return []
    res = results[0] or {}
    timestamps = res.get("timestamp") or []
    indicators = (res.get("indicators") or {}).get("quote") or []
    if not timestamps or not indicators:
        return []

    quote = indicators[0] or {}
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    volumes = quote.get("volume") or []

    dedup: Dict[int, Dict[str, Any]] = {}
    n = len(timestamps)
    for i in range(n):
        ts = timestamps[i]
        if ts is None:
            continue
        o = opens[i] if i < len(opens) else None
        c = closes[i] if i < len(closes) else None
        if o is None or c is None:
            continue
        try:
            o_f = float(o)
            c_f = float(c)
        except (TypeError, ValueError):
            continue
        if math.isnan(o_f) or math.isnan(c_f):
            continue

        h_raw = highs[i] if i < len(highs) else None
        l_raw = lows[i] if i < len(lows) else None
        v_raw = volumes[i] if i < len(volumes) else None

        h_f = float(h_raw) if (h_raw is not None and not math.isnan(float(h_raw))) else max(o_f, c_f)
        l_f = float(l_raw) if (l_raw is not None and not math.isnan(float(l_raw))) else min(o_f, c_f)
        try:
            v_i = int(v_raw) if v_raw is not None else 0
        except (TypeError, ValueError):
            v_i = 0

        ts_i = int(ts)
        bar: Dict[str, Any] = {
            "ts_utc": ts_i,
            "iso_bjt": ts_to_bjt_iso(ts_i),
            "open": round(o_f, 6),
            "high": round(h_f, 6),
            "low": round(l_f, 6),
            "close": round(c_f, 6),
            "volume": v_i,
        }
        if include_date:
            gmtoff = int((res.get("meta") or {}).get("gmtoffset") or 0)
            bar["date"] = datetime.datetime.fromtimestamp(ts_i + gmtoff, tz=UTC).strftime("%Y-%m-%d")
        dedup[ts_i] = bar

    return [dedup[k] for k in sorted(dedup.keys())]


def fetch_bars(
    ticker: str,
    interval: str = "1m",
    range_str: str = "5d",
    *,
    include_pre_post: bool = True,
    use_cache: bool = True,
    cache_ttl_sec: Optional[int] = None,
    timeout: float = 15.0,
    max_retries: int = 3,
    period1: Optional[int] = None,
    period2: Optional[int] = None,
    cache_dir: Optional[pathlib.Path] = None,
) -> List[Dict[str, Any]]:
    """通过 Yahoo Finance v8 chart API 拉取指定周期 K 线，带重试、多节点切换与短缓存。"""
    t = (ticker or "").strip()
    if not t:
        raise ValueError("ticker 不能为空")

    ttl = cache_ttl_sec if cache_ttl_sec is not None else (
        DEFAULT_1M_CACHE_TTL_SEC if interval.endswith("m") else DEFAULT_1D_CACHE_TTL_SEC
    )
    cache_key = (t, interval, range_str, period1, period2)
    now = time.time()

    if use_cache:
        with _MEM_CACHE_LOCK:
            mem_hit = _MEM_CACHE.get(cache_key)
        if mem_hit and (now - mem_hit[0]) <= ttl:
            return [dict(b) for b in mem_hit[1]]
        cdir = cache_dir or _default_cache_dir()
        cfile = _cache_file_path(cdir, cache_key)
        disk_hit = _read_disk_cache(cfile, ttl)
        if disk_hit is not None:
            with _MEM_CACHE_LOCK:
                _MEM_CACHE[cache_key] = (now, disk_hit)
            return [dict(b) for b in disk_hit]
    else:
        cfile = None

    params: Dict[str, str] = {
        "interval": interval,
        "includePrePost": "true" if include_pre_post else "false",
    }
    if period1 is not None and period2 is not None:
        params["period1"] = str(int(period1))
        params["period2"] = str(int(period2))
    else:
        params["range"] = range_str

    q_ticker = urllib.parse.quote(t, safe="")
    qs = urllib.parse.urlencode(params)

    last_err: Optional[Exception] = None
    for attempt in range(max(1, max_retries)):
        host = YAHOO_HOSTS[attempt % len(YAHOO_HOSTS)]
        url = f"{host}/v8/finance/chart/{q_ticker}?{qs}"
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": YAHOO_USER_AGENT,
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            payload = json.loads(raw)
            bars = _parse_yahoo_chart_payload(payload, include_date=(interval == "1d"))
            if use_cache:
                with _MEM_CACHE_LOCK:
                    _MEM_CACHE[cache_key] = (time.time(), bars)
                if cfile is not None:
                    _write_disk_cache(cfile, bars)
            return [dict(b) for b in bars]
        except urllib.error.HTTPError as e:
            last_err = e
            # 404 说明代码无效，无需反复重试
            if e.code == 404:
                break
            if attempt + 1 < max_retries:
                backoff = (0.8 * (2 ** attempt)) + random.uniform(0.05, 0.25)
                time.sleep(backoff)
        except Exception as e:
            last_err = e
            if attempt + 1 < max_retries:
                backoff = (0.8 * (2 ** attempt)) + random.uniform(0.05, 0.25)
                time.sleep(backoff)

    raise RuntimeError(f"拉取 Yahoo Finance K 线失败 ({t}, interval={interval}, range={range_str}): {last_err}")


def fetch_1m_bars(
    ticker: str,
    range_str: str = "5d",
    *,
    use_cache: bool = True,
    auto_expand_on_empty: bool = True,
    timeout: float = 15.0,
    max_retries: int = 3,
    cache_dir: Optional[pathlib.Path] = None,
) -> List[Dict[str, Any]]:
    """抓取 Yahoo Finance 1 分钟级 K 线（含盘前盘后），返回按时间升序排列的 K 线列表。

    每根 K 线包含字段：ts_utc, iso_bjt, open, high, low, close, volume。
    若周末/休市请求 range="1d" 返回空序列且 auto_expand_on_empty=True，自动扩展至 "5d" 以拿到最近交易日分钟线。
    """
    bars = fetch_bars(
        ticker,
        interval="1m",
        range_str=range_str,
        include_pre_post=True,
        use_cache=use_cache,
        timeout=timeout,
        max_retries=max_retries,
        cache_dir=cache_dir,
    )
    if not bars and auto_expand_on_empty and range_str == "1d":
        bars = fetch_bars(
            ticker,
            interval="1m",
            range_str="5d",
            include_pre_post=True,
            use_cache=use_cache,
            timeout=timeout,
            max_retries=max_retries,
            cache_dir=cache_dir,
        )
    return bars


def fetch_daily_bars(
    ticker: str,
    range_str: str = "1mo",
    *,
    use_cache: bool = True,
    timeout: float = 15.0,
    max_retries: int = 3,
    cache_dir: Optional[pathlib.Path] = None,
) -> List[Dict[str, Any]]:
    """抓取 Yahoo Finance 日线 K 线（用于 +1d 次一交易日收盘或超过 7 天后的回填兜底）。"""
    return fetch_bars(
        ticker,
        interval="1d",
        range_str=range_str,
        include_pre_post=False,
        use_cache=use_cache,
        timeout=timeout,
        max_retries=max_retries,
        cache_dir=cache_dir,
    )


# ---- 核心入场价与多窗口收益率计算 ----
def _normalize_bars(bars: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """过滤无效价格并按 ts_utc 升序排列。"""
    valid: List[Dict[str, Any]] = []
    for b in bars or []:
        ts = b.get("ts_utc")
        o = b.get("open")
        c = b.get("close")
        if ts is None or o is None or c is None:
            continue
        o_f, c_f = float(o), float(c)
        if o_f <= 0 or math.isnan(o_f) or math.isnan(c_f):
            continue
        valid.append({
            "ts_utc": int(ts),
            "iso_bjt": b.get("iso_bjt") or ts_to_bjt_iso(int(ts)),
            "open": o_f,
            "high": float(b["high"]) if b.get("high") is not None else max(o_f, c_f),
            "low": float(b["low"]) if b.get("low") is not None else min(o_f, c_f),
            "close": c_f,
            "volume": int(b.get("volume") or 0),
        })
    valid.sort(key=lambda x: x["ts_utc"])
    return valid


def find_entry_bar(bars_1m: List[Dict[str, Any]], t_done_utc: float) -> Dict[str, Any]:
    """根据 `ts_utc >= floor_minute(t_done) + 60` 严格定位入场 K 线与 session_type。"""
    bars = _normalize_bars(bars_1m)
    min_entry_ts = floor_minute_ts(t_done_utc) + 60
    ts_list = [b["ts_utc"] for b in bars]
    idx = bisect.bisect_left(ts_list, min_entry_ts)

    if idx >= len(bars):
        return {
            "status": "pending",
            "entry_price": None,
            "entry_ts_utc": None,
            "entry_ts_iso": None,
            "entry_delay_sec": None,
            "session_type": "pending",
            "entry_index": None,
            "min_entry_ts_utc": min_entry_ts,
        }

    entry_bar = bars[idx]
    entry_ts = int(entry_bar["ts_utc"])
    entry_delay = round(entry_ts - t_done_utc, 3)

    # 判断是否属于休市/隔夜/周末跳空后的下一交易时段首根开盘
    is_overnight = False
    if entry_delay > 900:  # 等待超过 15 分钟才出现首根有效分钟线
        is_overnight = True
    elif idx > 0:
        prev_ts = int(bars[idx - 1]["ts_utc"])
        gap_before_entry = entry_ts - prev_ts
        t_done_after_prev = t_done_utc - prev_ts
        # 若前一交易时段与当前入场 K 线间隔 >= 30 分钟，且 t_done 落在休市空窗内（上一根 K 线结束之后）
        if gap_before_entry >= 1800 and t_done_after_prev >= 60:
            is_overnight = True

    session_type = "overnight_next_open" if is_overnight else "continuous_intraday"
    return {
        "status": "filled",
        "entry_price": round(float(entry_bar["open"]), 6),
        "entry_ts_utc": entry_ts,
        "entry_ts_iso": entry_bar["iso_bjt"],
        "entry_delay_sec": entry_delay,
        "session_type": session_type,
        "entry_index": idx,
        "min_entry_ts_utc": min_entry_ts,
    }


def compute_signed_return(
    raw_ret: Optional[float],
    direction: str,
    *,
    invert_yield: bool = False,
    invert_fx: bool = False,
) -> Optional[float]:
    """按多空方向与收益率/外汇反向标注计算策略收益率 signed_ret。"""
    if raw_ret is None:
        return None
    norm_dir = normalize_direction(direction)
    if norm_dir == "neutral":
        return None
    sign = 1.0 if norm_dir == "bullish" else -1.0
    if invert_yield:
        sign *= -1.0
    if invert_fx:
        sign *= -1.0
    return round(sign * raw_ret, 6)


def _find_session_end_index(bars: List[Dict[str, Any]], start_idx: int, gap_sec: int = 3600) -> int:
    """从 start_idx 沿连续交易时段向后扫描，找到本交易时段最后一根 K 线索引。"""
    i = start_idx
    while i + 1 < len(bars):
        if bars[i + 1]["ts_utc"] - bars[i]["ts_utc"] >= gap_sec:
            return i
        i += 1
    return i


def _resolve_window_exit(
    window_name: str,
    delta_sec: int,
    entry_ts_utc: int,
    bars_1m: List[Dict[str, Any]],
    ts_list: List[int],
    *,
    is_24h: bool,
    as_of_utc: float,
    daily_bars: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """定位单个窗口（+30m / +2h / +1d）的出场 K 线价格与状态。"""
    target_ts = entry_ts_utc + delta_sec
    base_pending = {
        "status": "pending",
        "target_ts_utc": target_ts,
        "target_ts_iso": ts_to_bjt_iso(target_ts),
        "exit_price": None,
        "exit_ts_utc": None,
        "exit_ts_iso": None,
        "exit_basis": "pending",
    }

    # 目标时刻尚未到达 → pending
    if as_of_utc < target_ts:
        return base_pending

    idx = bisect.bisect_left(ts_list, target_ts)
    if idx < len(ts_list) and ts_list[idx] > as_of_utc:
        return base_pending

    if delta_sec < 86400:
        if idx >= len(bars_1m):
            return base_pending
        exit_bar = bars_1m[idx]
        basis = "1m_exact" if exit_bar["ts_utc"] == target_ts else "1m_next_bar"
        return {
            "status": "filled",
            "target_ts_utc": target_ts,
            "target_ts_iso": ts_to_bjt_iso(target_ts),
            "exit_price": round(float(exit_bar["close"]), 6),
            "exit_ts_utc": int(exit_bar["ts_utc"]),
            "exit_ts_iso": exit_bar["iso_bjt"],
            "exit_basis": basis,
        }

    # ---- >=1d 多日窗口（+1d / +2d / +3d / +4d / +1w）：精确 1m、次一交易日收盘或日线兜底 ----
    if idx < len(bars_1m):
        bar_at = bars_1m[idx]
        delay_after_target = bar_at["ts_utc"] - target_ts
        # 若在 +24h 附近 1 小时内有有效 1m 交易（含 24h 品种及常规工作日连续行情），直接取 24h 处收盘
        if delay_after_target <= 3600:
            basis = "1m_24h" if delay_after_target <= 60 else "1m_24h_next_bar"
            return {
                "status": "filled",
                "target_ts_utc": target_ts,
                "target_ts_iso": ts_to_bjt_iso(target_ts),
                "exit_price": round(float(bar_at["close"]), 6),
                "exit_ts_utc": int(bar_at["ts_utc"]),
                "exit_ts_iso": bar_at["iso_bjt"],
                "exit_basis": basis,
            }

        # 跨越周末/节假日跳空（delay_after_target > 1h）
        if is_24h:
            return {
                "status": "filled",
                "target_ts_utc": target_ts,
                "target_ts_iso": ts_to_bjt_iso(target_ts),
                "exit_price": round(float(bar_at["close"]), 6),
                "exit_ts_utc": int(bar_at["ts_utc"]),
                "exit_ts_iso": bar_at["iso_bjt"],
                "exit_basis": "1m_next_session_after_gap",
            }

        # 非 24h 标的跨休市：取次一交易日收盘
        end_idx = _find_session_end_index(bars_1m, idx, gap_sec=3600)
        end_bar = bars_1m[end_idx]
        session_closed = as_of_utc - end_bar["ts_utc"] >= 3600
        if session_closed:
            return {
                "status": "filled",
                "target_ts_utc": target_ts,
                "target_ts_iso": ts_to_bjt_iso(target_ts),
                "exit_price": round(float(end_bar["close"]), 6),
                "exit_ts_utc": int(end_bar["ts_utc"]),
                "exit_ts_iso": end_bar["iso_bjt"],
                "exit_basis": "next_trading_day_close",
            }
        # 次一交易日仍在盘中，等待收盘（若日线已确认有完整收盘则用日线）

    # 兜底：若 1m 尚未覆盖（如历史事件超过 7 天 Yahoo 1m 过期），尝试用日线次一交易日收盘补齐
    if daily_bars:
        norm_daily = _normalize_bars(daily_bars)
        for db in norm_daily:
            # Daily timestamps are session starts. Allow a full day to settle.
            if target_ts <= db["ts_utc"] <= as_of_utc - 86400:
                return {
                    "status": "filled",
                    "target_ts_utc": target_ts,
                    "target_ts_iso": ts_to_bjt_iso(target_ts),
                    "exit_price": round(float(db["close"]), 6),
                    "exit_ts_utc": int(db["ts_utc"]),
                    "exit_ts_iso": db["iso_bjt"],
                    "exit_basis": "daily_fallback",
                }
    return base_pending


def evaluate_signal_on_bars(
    t_done_iso: str,
    direction: str,
    bars_1m: List[Dict[str, Any]],
    *,
    ticker: str = "",
    asset_name: str = "",
    asset_class: str = "equity",
    is_24h: bool = False,
    invert_yield: bool = False,
    invert_fx: bool = False,
    daily_bars: Optional[List[Dict[str, Any]]] = None,
    as_of_utc: Optional[float] = None,
    prior_eval: Optional[Dict[str, Any]] = None,
    windows: Optional[Dict[str, int]] = None,
) -> Dict[str, Any]:
    """在给定的 1m（及可选 1d）K 线序列上，计算入场成本价与多窗口收益率。

    完全离线可测；传入 `prior_eval` 时自动保留先前已锁定的入场价与已补齐窗口，防止 1m 历史滚动过期丢失。
    """
    t_done_utc = parse_iso_to_utc(t_done_iso)
    now_ref = float(as_of_utc) if as_of_utc is not None else now_utc_ts()
    norm_dir = normalize_direction(direction)
    win_spec = windows or WINDOWS_SEC
    bars = [b for b in _normalize_bars(bars_1m) if b["ts_utc"] <= now_ref]
    ts_list = [b["ts_utc"] for b in bars]

    # 1) 锁定或复用入场成本价
    entry_info: Dict[str, Any]
    if (prior_eval and prior_eval.get("entry_status") == "filled"
            and prior_eval.get("entry_price") is not None
            and prior_eval["entry_ts_utc"] <= now_ref):
        entry_info = {
            "status": "filled",
            "entry_price": float(prior_eval["entry_price"]),
            "entry_ts_utc": int(prior_eval["entry_ts_utc"]),
            "entry_ts_iso": prior_eval["entry_ts_iso"],
            "entry_delay_sec": float(prior_eval["entry_delay_sec"]),
            "session_type": prior_eval.get("session_type") or "continuous_intraday",
        }
    else:
        entry_info = find_entry_bar(bars, t_done_utc)

    win_results: Dict[str, Dict[str, Any]] = {}
    prior_windows = (prior_eval or {}).get("windows") or {}
    if prior_eval and prior_eval.get("entry_ts_utc") != entry_info["entry_ts_utc"]:
        prior_windows = {}

    if entry_info["status"] != "filled":
        for wname in win_spec:
            win_results[wname] = {
                "status": "pending",
                "target_ts_utc": None,
                "target_ts_iso": None,
                "exit_price": None,
                "exit_ts_utc": None,
                "exit_ts_iso": None,
                "exit_basis": "pending_entry",
                "raw_ret": None,
                "signed_ret": None,
                "raw_diff": None,
                "hit": None,
            }
    else:
        entry_price = float(entry_info["entry_price"])
        entry_ts_utc = int(entry_info["entry_ts_utc"])
        for wname, delta_sec in win_spec.items():
            prev_w = prior_windows.get(wname) or {}
            # 回放较早截点时，缓存的跨市收盘和日线也须满足原有确认等待期。
            delay = {"next_trading_day_close": 3600, "daily_fallback": 86400}.get(
                prev_w.get("exit_basis"), 0)
            if (prev_w.get("status") == "filled" and prev_w.get("exit_price") is not None
                    and prev_w.get("exit_ts_utc") is not None
                    and prev_w["exit_ts_utc"] + delay <= now_ref):
                # 保留已锁定出场价，但按最新方向参数重算 signed_ret 以防映射修正
                exit_p = float(prev_w["exit_price"])
                raw_ret = round((exit_p - entry_price) / entry_price, 6)
                signed_ret = compute_signed_return(
                    raw_ret, norm_dir, invert_yield=invert_yield, invert_fx=invert_fx
                )
                hit = None if signed_ret is None or raw_ret == 0 else (signed_ret > 0)
                w_out = dict(prev_w)
                w_out.update({
                    "raw_ret": raw_ret,
                    "signed_ret": signed_ret,
                    "raw_diff": round(exit_p - entry_price, 6),
                    "hit": hit,
                })
                if asset_class == "yield":
                    w_out["bps_change"] = round((exit_p - entry_price) * 100.0, 2)
                win_results[wname] = w_out
                continue

            exit_info = _resolve_window_exit(
                wname,
                delta_sec,
                entry_ts_utc,
                bars,
                ts_list,
                is_24h=is_24h,
                as_of_utc=now_ref,
                daily_bars=daily_bars,
            )
            if exit_info["status"] == "filled" and exit_info["exit_price"] is not None:
                exit_p = float(exit_info["exit_price"])
                raw_ret = round((exit_p - entry_price) / entry_price, 6)
                signed_ret = compute_signed_return(
                    raw_ret, norm_dir, invert_yield=invert_yield, invert_fx=invert_fx
                )
                raw_diff = round(exit_p - entry_price, 6)
                hit = None if signed_ret is None or raw_ret == 0 else (signed_ret > 0)
                w_out = {
                    **exit_info,
                    "raw_ret": raw_ret,
                    "signed_ret": signed_ret,
                    "raw_diff": raw_diff,
                    "hit": hit,
                }
                if asset_class == "yield":
                    w_out["bps_change"] = round((exit_p - entry_price) * 100.0, 2)
                win_results[wname] = w_out
            else:
                win_results[wname] = {
                    **exit_info,
                    "raw_ret": None,
                    "signed_ret": None,
                    "raw_diff": None,
                    "hit": None,
                }

    return {
        "asset": asset_name,
        "ticker": ticker,
        "asset_class": asset_class,
        "is_24h": is_24h,
        "invert_yield": invert_yield,
        "invert_fx": invert_fx,
        "direction": norm_dir,
        "t_done_iso": t_done_iso,
        "t_done_utc": round(t_done_utc, 3),
        "entry_status": entry_info["status"],
        "entry_price": entry_info["entry_price"],
        "entry_ts_utc": entry_info["entry_ts_utc"],
        "entry_ts_iso": entry_info["entry_ts_iso"],
        "entry_delay_sec": entry_info["entry_delay_sec"],
        "session_type": entry_info["session_type"],
        "windows": win_results,
    }


def _need_daily(bars, done, now, prior=None):
    prior = prior or {}
    entry = prior.get("entry_ts_utc")
    if entry is None:
        entry = find_entry_bar(_normalize_bars(bars), done).get("entry_ts_utc")
    if entry is None:
        return False
    last = max((b["ts_utc"] for b in bars if b["ts_utc"] <= now), default=0)
    return any(delta >= 86400 and last < entry + delta <= now
               and (prior.get("windows", {}).get(key) or {}).get("status") != "filled"
               for key, delta in WINDOWS_SEC.items())


def evaluate_signal(
    t_done_iso: str,
    asset_name: str,
    direction: str,
    *,
    hint_ticker: str = "",
    range_str: str = "5d",
    as_of_utc: Optional[float] = None,
    use_cache: bool = True,
    fetcher: Optional[Callable[[str, str], List[Dict[str, Any]]]] = None,
    daily_fetcher: Optional[Callable[[str], List[Dict[str, Any]]]] = None,
) -> Dict[str, Any]:
    """端到端评估单个资产判断：解析 Ticker → 拉取 1m K 线 → 计算入场价与多窗口收益率。"""
    resolved = resolve_ticker(asset_name, hint_ticker)
    ticker = resolved["ticker"]
    if not ticker:
        return {
            "asset": asset_name,
            "hint_ticker": hint_ticker,
            "ticker": "",
            "asset_class": "unknown",
            "is_24h": False,
            "invert_yield": False,
            "invert_fx": False,
            "direction": normalize_direction(direction),
            "t_done_iso": t_done_iso,
            "entry_status": "unresolved",
            "entry_price": None,
            "entry_ts_utc": None,
            "entry_ts_iso": None,
            "entry_delay_sec": None,
            "session_type": "unresolved",
            "windows": {
                w: {"status": "unresolved", "raw_ret": None, "signed_ret": None}
                for w in WINDOWS_SEC
            },
            "error": f"无法解析标的: {asset_name} (hint={hint_ticker})",
        }

    bars_fn = fetcher or (lambda tk, rg: fetch_1m_bars(tk, range_str=rg, use_cache=use_cache))
    bars_1m = bars_fn(ticker, range_str)

    # 若存在已到期的 >=1d 窗口且 1m K 线未覆盖，按需拉取日线兜底
    daily_bars: Optional[List[Dict[str, Any]]] = None
    now_ref = float(as_of_utc) if as_of_utc is not None else now_utc_ts()
    t_done_utc = parse_iso_to_utc(t_done_iso)
    if _need_daily(bars_1m, t_done_utc, now_ref):
        try:
            d_fn = daily_fetcher or (lambda tk: fetch_daily_bars(tk, range_str="1mo", use_cache=use_cache))
            daily_bars = d_fn(ticker)
        except Exception:
            daily_bars = None

    out = evaluate_signal_on_bars(
        t_done_iso,
        direction,
        bars_1m,
        ticker=ticker,
        asset_name=asset_name,
        asset_class=resolved["asset_class"],
        is_24h=resolved["is_24h"],
        invert_yield=resolved["invert_yield"],
        invert_fx=resolved["invert_fx"],
        daily_bars=daily_bars,
        as_of_utc=as_of_utc,
    )
    out["hint_ticker"] = hint_ticker
    out["canonical_name"] = resolved["canonical_name"]
    out["matched_by"] = resolved["matched_by"]
    out["error"] = ""
    return out


# ---- 赛跑记录读取与批量行情评估 / Backfill ----
def _extract_records_from_obj(obj: Any) -> List[Dict[str, Any]]:
    if isinstance(obj, list):
        return [x for x in obj if isinstance(x, dict)]
    if isinstance(obj, dict):
        for key in ("runs", "records", "results"):
            val = obj.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
            if isinstance(val, dict):
                return [v for v in val.values() if isinstance(v, dict)]
        if "run_id" in obj and ("finished_at" in obj or "prediction" in obj):
            return [obj]
    return []


def _load_race_records(event_id: str, races_dir: pathlib.Path) -> List[Dict[str, Any]]:
    """兼容读取 store/races/<event_id>.json、.jsonl 以及 <event_id>/*.json 三种存储形态。"""
    records: List[Dict[str, Any]] = []

    p_json = races_dir / f"{event_id}.json"
    if p_json.exists() and p_json.is_file():
        records.extend(_extract_records_from_obj(json.loads(p_json.read_text(encoding="utf-8"))))

    p_jsonl = races_dir / f"{event_id}.jsonl"
    if p_jsonl.exists() and p_jsonl.is_file():
        for line in p_jsonl.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s:
                records.extend(_extract_records_from_obj(json.loads(s)))

    p_dir = races_dir / event_id
    if p_dir.exists() and p_dir.is_dir():
        for fp in sorted(p_dir.iterdir()):
            if fp.name.startswith("_") or fp.name.startswith("."):
                continue
            if fp.suffix == ".json":
                records.extend(_extract_records_from_obj(json.loads(fp.read_text(encoding="utf-8"))))
            elif fp.suffix == ".jsonl":
                for line in fp.read_text(encoding="utf-8").splitlines():
                    s = line.strip()
                    if s:
                        records.extend(_extract_records_from_obj(json.loads(s)))

    # 按 run_id 去重（保留最新 finished_at）
    dedup: Dict[str, Dict[str, Any]] = {}
    for idx, rec in enumerate(records):
        rid = str(rec.get("run_id") or f"run_{idx}")
        prev = dedup.get(rid)
        if prev is None or str(rec.get("finished_at") or "") >= str(prev.get("finished_at") or ""):
            dedup[rid] = rec
    return list(dedup.values())


def _discover_race_event_ids(races_dir: pathlib.Path) -> List[str]:
    if not races_dir.exists():
        return []
    event_ids = set()
    for p in sorted(races_dir.iterdir()):
        if p.name.startswith("_") or p.name.startswith("."):
            continue
        if p.is_file() and p.suffix in {".json", ".jsonl"}:
            event_ids.add(p.stem)
        elif p.is_dir():
            has_data = any(
                (not f.name.startswith("_") and f.suffix in {".json", ".jsonl"})
                for f in p.iterdir()
            )
            if has_data:
                event_ids.add(p.name)
    return sorted(event_ids)


def _mean_or_none(vals: List[float]) -> Optional[float]:
    return round(sum(vals) / len(vals), 6) if vals else None


def _summarize_run_assets(assets: List[Dict[str, Any]]) -> Dict[str, Any]:
    """汇总单个选手在各窗口的平均策略收益率、置信度加权收益率、胜率及一阶/二阶与盘中/隔夜分层统计。"""
    by_window: Dict[str, Dict[str, Any]] = {}
    for wname in WINDOWS_SEC:
        filled_rets: List[float] = []
        weighted_num = 0.0
        weighted_den = 0.0
        hits: List[bool] = []
        intraday_rets: List[float] = []
        overnight_rets: List[float] = []
        filled_cnt = 0
        pending_cnt = 0

        for a in assets:
            w = (a.get("windows") or {}).get(wname) or {}
            st = w.get("status")
            if st == "filled":
                filled_cnt += 1
                sret = w.get("signed_ret")
                if sret is not None:
                    sret_f = float(sret)
                    filled_rets.append(sret_f)
                    conf = float(a.get("confidence") if a.get("confidence") is not None else 0.5)
                    conf = max(0.0, min(1.0, conf))
                    weighted_num += sret_f * conf
                    weighted_den += conf
                    if w.get("hit") is not None:
                        hits.append(bool(w["hit"]))
                    stype = a.get("session_type")
                    if stype == "continuous_intraday":
                        intraday_rets.append(sret_f)
                    elif stype == "overnight_next_open":
                        overnight_rets.append(sret_f)
            elif st == "pending":
                pending_cnt += 1

        by_window[wname] = {
            "filled": filled_cnt,
            "pending": pending_cnt,
            "directional_count": len(filled_rets),
            "mean_signed_ret": _mean_or_none(filled_rets),
            "confidence_weighted_signed_ret": round(weighted_num / weighted_den, 6) if weighted_den > 0 else None,
            "hit_rate": round(sum(1 for h in hits if h) / len(hits), 4) if hits else None,
            "continuous_intraday_mean_signed_ret": _mean_or_none(intraday_rets),
            "overnight_next_open_mean_signed_ret": _mean_or_none(overnight_rets),
        }

    return {
        "evaluated_assets": sum(1 for a in assets if a.get("entry_status") != "unresolved"),
        "unresolved_assets": sum(1 for a in assets if a.get("entry_status") == "unresolved"),
        "by_window": by_window,
    }


def _atomic_write_json(path: pathlib.Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".json.tmp.{os.getpid()}.{threading.get_ident()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def evaluate_race_quotes(
    event_id: str,
    *,
    races_dir: Optional[pathlib.Path] = None,
    quotes_dir: Optional[pathlib.Path] = None,
    range_str: str = "5d",
    use_cache: bool = True,
    as_of_utc: Optional[float] = None,
    save: bool = True,
    fetcher: Optional[Callable[[str, str], List[Dict[str, Any]]]] = None,
    daily_fetcher: Optional[Callable[[str], List[Dict[str, Any]]]] = None,
    bars_1m_cache: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    bars_1d_cache: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    fetch_errors: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """评估指定事件全部赛跑选手的入场成本价与多窗口收益率，并落盘 store/quotes/<event_id>.json。"""
    r_dir = races_dir or RACES_DIR
    q_dir = quotes_dir or QUOTES_DIR
    records = _load_race_records(event_id, r_dir)

    # 读取历史报价结果，保留已锁定入场价和已补齐窗口
    quote_path = q_dir / f"{event_id}.json"
    prior_map: Dict[Tuple[str, int], Dict[str, Any]] = {}
    if quote_path.exists():
        try:
            old = json.loads(quote_path.read_text(encoding="utf-8"))
            for old_run in old.get("runs") or []:
                rid = str(old_run.get("run_id") or "")
                for a_idx, old_a in enumerate(old_run.get("assets") or []):
                    prior_map[(rid, a_idx)] = old_a
        except Exception:
            prior_map = {}

    if bars_1m_cache is None:
        bars_1m_cache = {}
    if bars_1d_cache is None:
        bars_1d_cache = {}
    if fetch_errors is None:
        fetch_errors = {}

    bars_fn = fetcher or (lambda tk, rg: fetch_1m_bars(tk, range_str=rg, use_cache=use_cache))
    d_fn = daily_fetcher or (lambda tk: fetch_daily_bars(tk, range_str="1mo", use_cache=use_cache))

    now_ref = float(as_of_utc) if as_of_utc is not None else now_utc_ts()

    evaluated_runs: List[Dict[str, Any]] = []
    total_windows = 0
    completed_windows = 0
    pending_count = 0

    for rec in records:
        rid = str(rec.get("run_id") or "")
        pred = rec.get("prediction") if isinstance(rec.get("prediction"), dict) else None
        raw_assets = (pred.get("affected_assets") or []) if pred else []
        t_done_iso = str(rec.get("finished_at") or rec.get("cutoff_ts") or "")

        eval_assets: List[Dict[str, Any]] = []
        for a_idx, call in enumerate(raw_assets):
            if not isinstance(call, dict):
                continue
            asset_name = str(call.get("asset") or "").strip()
            hint_ticker = str(call.get("ticker") or "").strip()
            direction = str(call.get("direction") or "neutral")
            confidence = call.get("confidence", 0.5)
            horizon = str(call.get("horizon") or "1d")
            rationale = str(call.get("rationale") or "")

            resolved = resolve_ticker(asset_name, hint_ticker)
            ticker = resolved["ticker"]
            prior_a = prior_map.get((rid, a_idx))
            # 只有同 ticker 才复用 prior_eval
            if prior_a and prior_a.get("ticker") != ticker:
                prior_a = None

            if not ticker or not t_done_iso:
                item = {
                    "asset": asset_name,
                    "hint_ticker": hint_ticker,
                    "ticker": ticker,
                    "asset_class": resolved["asset_class"],
                    "is_24h": resolved["is_24h"],
                    "invert_yield": resolved["invert_yield"],
                    "invert_fx": resolved["invert_fx"],
                    "canonical_name": resolved["canonical_name"],
                    "matched_by": resolved["matched_by"],
                    "direction": normalize_direction(direction),
                    "confidence": confidence,
                    "horizon": horizon,
                    "rationale": rationale,
                    "t_done_iso": t_done_iso,
                    "entry_status": "unresolved",
                    "entry_price": None,
                    "entry_ts_utc": None,
                    "entry_ts_iso": None,
                    "entry_delay_sec": None,
                    "session_type": "unresolved",
                    "windows": {
                        w: {"status": "unresolved", "raw_ret": None, "signed_ret": None}
                        for w in WINDOWS_SEC
                    },
                    "error": "缺少有效 Ticker 或 finished_at 时间戳",
                }
                eval_assets.append(item)
                continue

            if prior_a and prior_a.get("entry_status") == "no_intraday_coverage":
                eval_assets.append(prior_a)
                total_windows += len(WINDOWS_SEC)
                continue

            # 检查是否所有窗口都已在 prior_a 中完成（若已完成则无需再请求 Yahoo！）
            all_prior_done = bool(
                prior_a
                and prior_a.get("entry_status") == "filled"
                and all(
                    ((prior_a.get("windows") or {}).get(w) or {}).get("status") == "filled"
                    for w in WINDOWS_SEC
                )
            )

            bars_1m: List[Dict[str, Any]] = []
            daily_bars: Optional[List[Dict[str, Any]]] = None
            err_msg = ""

            if not all_prior_done:
                if ticker not in bars_1m_cache and ticker not in fetch_errors:
                    try:
                        bars_1m_cache[ticker] = bars_fn(ticker, range_str)
                    except Exception as e:
                        fetch_errors[ticker] = str(e)
                        bars_1m_cache[ticker] = []
                bars_1m = bars_1m_cache.get(ticker, [])
                err_msg = fetch_errors.get(ticker, "")

                # 若存在已到期的 >=1d 窗口且 1m 未覆盖，尝试日线兜底
                t_done_utc = parse_iso_to_utc(t_done_iso)
                need_daily = _need_daily(bars_1m, t_done_utc, now_ref, prior_a)
                if need_daily:
                    if ticker not in bars_1d_cache:
                        try:
                            bars_1d_cache[ticker] = d_fn(ticker)
                        except Exception:
                            bars_1d_cache[ticker] = []
                    daily_bars = bars_1d_cache.get(ticker)

            ev = evaluate_signal_on_bars(
                t_done_iso,
                direction,
                bars_1m,
                ticker=ticker,
                asset_name=asset_name,
                asset_class=resolved["asset_class"],
                is_24h=resolved["is_24h"],
                invert_yield=resolved["invert_yield"],
                invert_fx=resolved["invert_fx"],
                daily_bars=daily_bars,
                as_of_utc=now_ref,
                prior_eval=prior_a,
            )
            ev.update({
                "hint_ticker": hint_ticker,
                "canonical_name": resolved["canonical_name"],
                "matched_by": resolved["matched_by"],
                "confidence": confidence,
                "horizon": horizon,
                "rationale": rationale,
                "error": err_msg,
            })
            # A successful empty feed is distinct from HTTP errors and closed sessions.
            if not bars_1m and not err_msg and ev["entry_status"] == "pending":
                since = (prior_a or {}).get("empty_since_utc", now_ref)
                ev["empty_since_utc"] = since
                if now_ref - since >= 3 * 86400:
                    ev["entry_status"] = "no_intraday_coverage"
                    ev["session_type"] = "no_intraday_coverage"
                    for w in ev["windows"].values():
                        w.update(status="unavailable", exit_basis="no_intraday_coverage")
            eval_assets.append(ev)

            for wname in WINDOWS_SEC:
                total_windows += 1
                wst = ((ev.get("windows") or {}).get(wname) or {}).get("status")
                if wst == "filled":
                    completed_windows += 1
                elif wst == "pending":
                    pending_count += 1

        evaluated_runs.append({
            "run_id": rid,
            "model_family": rec.get("model_family", ""),
            "mode": rec.get("mode", ""),
            "effort": rec.get("effort", ""),
            "cutoff_ts": rec.get("cutoff_ts", ""),
            "started_at": rec.get("started_at", ""),
            "finished_at": rec.get("finished_at", ""),
            "latency_sec": rec.get("latency_sec"),
            "run_status": rec.get("status", ""),
            "assets": eval_assets,
            "summary": _summarize_run_assets(eval_assets),
        })

    if total_windows == 0:
        overall_status = "empty" if not records else "complete"
    elif pending_count == 0:
        overall_status = "complete"
    elif completed_windows > 0:
        overall_status = "partial"
    else:
        overall_status = "pending"

    result = {
        "event_id": event_id,
        "updated_at": now_bjt_iso(),
        "status": overall_status,
        "run_count": len(evaluated_runs),
        "pending_count": pending_count,
        "completed_windows": completed_windows,
        "total_windows": total_windows,
        "runs": evaluated_runs,
    }
    if save:
        _atomic_write_json(quote_path, result)
    return result


def _collect_pending_tickers_for_event(
    event_id: str,
    r_dir: pathlib.Path,
    q_dir: pathlib.Path,
) -> List[str]:
    """收集单个事件在本次 backfill 中仍需拉取 1m 行情的唯一 Ticker 列表。"""
    records = _load_race_records(event_id, r_dir)
    quote_path = q_dir / f"{event_id}.json"
    prior_map: Dict[Tuple[str, int], Dict[str, Any]] = {}
    if quote_path.exists():
        try:
            old = json.loads(quote_path.read_text(encoding="utf-8"))
            for old_run in old.get("runs") or []:
                rid = str(old_run.get("run_id") or "")
                for a_idx, old_a in enumerate(old_run.get("assets") or []):
                    prior_map[(rid, a_idx)] = old_a
        except Exception:
            prior_map = {}

    tickers: List[str] = []
    seen: set = set()
    for rec in records:
        rid = str(rec.get("run_id") or "")
        pred = rec.get("prediction") if isinstance(rec.get("prediction"), dict) else None
        raw_assets = (pred.get("affected_assets") or []) if pred else []
        t_done_iso = str(rec.get("finished_at") or rec.get("cutoff_ts") or "")
        if not t_done_iso:
            continue
        for a_idx, call in enumerate(raw_assets):
            if not isinstance(call, dict):
                continue
            resolved = resolve_ticker(str(call.get("asset") or "").strip(), str(call.get("ticker") or "").strip())
            ticker = resolved["ticker"]
            if not ticker:
                continue
            prior_a = prior_map.get((rid, a_idx))
            if prior_a and prior_a.get("ticker") != ticker:
                prior_a = None
            all_prior_done = bool(
                prior_a
                and prior_a.get("entry_status") == "filled"
                and all(
                    ((prior_a.get("windows") or {}).get(w) or {}).get("status") == "filled"
                    for w in WINDOWS_SEC
                )
            )
            if prior_a and prior_a.get("entry_status") == "no_intraday_coverage":
                continue
            if not all_prior_done and ticker not in seen:
                seen.add(ticker)
                tickers.append(ticker)
    return tickers


def backfill_all_races(
    *,
    races_dir: Optional[pathlib.Path] = None,
    quotes_dir: Optional[pathlib.Path] = None,
    force: bool = False,
    range_str: str = "5d",
    use_cache: bool = True,
    as_of_utc: Optional[float] = None,
    fetcher: Optional[Callable[[str, str], List[Dict[str, Any]]]] = None,
    daily_fetcher: Optional[Callable[[str], List[Dict[str, Any]]]] = None,
    max_fetch_workers: int = 6,
) -> Dict[str, Any]:
    """扫描 store/races/ 下所有事件，自动回填尚未补齐的入场价与多窗口收益率。"""
    r_dir = races_dir or RACES_DIR
    q_dir = quotes_dir or QUOTES_DIR
    event_ids = _discover_race_event_ids(r_dir)

    summary_events: List[Dict[str, Any]] = []
    updated = 0
    skipped = 0
    still_pending = 0
    errors = 0

    pending_eids: List[str] = []
    for eid in event_ids:
        q_path = q_dir / f"{eid}.json"
        if not force and q_path.exists():
            try:
                old = json.loads(q_path.read_text(encoding="utf-8"))
                current_records = _load_race_records(eid, r_dir)
                if (
                    old.get("status") == "complete"
                    and int(old.get("pending_count", 0)) == 0
                    and int(old.get("run_count", -1)) == len(current_records)
                ):
                    skipped += 1
                    summary_events.append({
                        "event_id": eid,
                        "action": "skipped_complete",
                        "pending_count": 0,
                        "completed_windows": old.get("completed_windows", 0),
                        "total_windows": old.get("total_windows", 0),
                    })
                    continue
            except Exception:
                pass
        pending_eids.append(eid)

    # 共享本轮 pass 级 1m/1d 缓存与错误记录，避免跨事件重复拉取与 45s TTL 中途失效
    shared_1m_cache: Dict[str, List[Dict[str, Any]]] = {}
    shared_1d_cache: Dict[str, List[Dict[str, Any]]] = {}
    shared_errors: Dict[str, str] = {}

    if pending_eids and fetcher is None:
        unique_tickers: List[str] = []
        seen_tk: set = set()
        for eid in pending_eids:
            for tk in _collect_pending_tickers_for_event(eid, r_dir, q_dir):
                if tk not in seen_tk:
                    seen_tk.add(tk)
                    unique_tickers.append(tk)
        if unique_tickers:
            workers = max(1, min(int(max_fetch_workers), len(unique_tickers)))
            def _prefetch(tk: str) -> Tuple[str, Optional[List[Dict[str, Any]]], str]:
                try:
                    return tk, fetch_1m_bars(tk, range_str=range_str, use_cache=use_cache), ""
                except Exception as exc:
                    return tk, None, str(exc)

            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                for tk, bars, err in pool.map(_prefetch, unique_tickers):
                    if err:
                        shared_errors[tk] = err
                        shared_1m_cache[tk] = []
                    else:
                        shared_1m_cache[tk] = bars or []

    for eid in pending_eids:
        try:
            res = evaluate_race_quotes(
                eid,
                races_dir=r_dir,
                quotes_dir=q_dir,
                range_str=range_str,
                use_cache=use_cache,
                as_of_utc=as_of_utc,
                save=True,
                fetcher=fetcher,
                daily_fetcher=daily_fetcher,
                bars_1m_cache=shared_1m_cache,
                bars_1d_cache=shared_1d_cache,
                fetch_errors=shared_errors,
            )
            updated += 1
            if res["pending_count"] > 0:
                still_pending += 1
            summary_events.append({
                "event_id": eid,
                "action": "updated",
                "status": res["status"],
                "pending_count": res["pending_count"],
                "completed_windows": res["completed_windows"],
                "total_windows": res["total_windows"],
            })
        except Exception as e:
            errors += 1
            summary_events.append({
                "event_id": eid,
                "action": "error",
                "error": str(e),
            })

    return {
        "updated_at": now_bjt_iso(),
        "scanned": len(event_ids),
        "updated": updated,
        "skipped_complete": skipped,
        "still_pending": still_pending,
        "errors": errors,
        "events": summary_events,
    }


# ---- CLI 入口 ----
def _cli_fetch(args: argparse.Namespace) -> int:
    raw_ticker = args.ticker.strip()
    resolved = resolve_ticker(raw_ticker, raw_ticker)
    ticker = resolved["ticker"] or raw_ticker

    if args.interval == "1d":
        bars = fetch_daily_bars(ticker, range_str=args.range, use_cache=not args.no_cache)
    else:
        bars = fetch_1m_bars(ticker, range_str=args.range, use_cache=not args.no_cache)

    tail = bars[-args.tail :] if args.tail > 0 else bars
    if args.json:
        print(json.dumps({
            "ticker": ticker,
            "interval": args.interval,
            "range": args.range,
            "total_bars": len(bars),
            "bars": tail,
        }, ensure_ascii=False, indent=2))
        return 0

    print(f"[{ticker}] interval={args.interval} range={args.range} total_bars={len(bars)}")
    for b in tail:
        print(
            f"  {b['iso_bjt']}  O={b['open']:.4f}  H={b['high']:.4f}  "
            f"L={b['low']:.4f}  C={b['close']:.4f}  V={b['volume']}"
        )
    return 0


def _cli_eval(args: argparse.Namespace) -> int:
    res = evaluate_race_quotes(
        args.event_id,
        races_dir=pathlib.Path(args.races_dir) if args.races_dir else None,
        quotes_dir=pathlib.Path(args.quotes_dir) if args.quotes_dir else None,
        range_str=args.range,
        use_cache=not args.no_cache,
    )
    print(json.dumps({
        "event_id": res["event_id"],
        "status": res["status"],
        "run_count": res["run_count"],
        "completed_windows": res["completed_windows"],
        "total_windows": res["total_windows"],
        "pending_count": res["pending_count"],
    }, ensure_ascii=False, indent=2))
    return 0


def _cli_backfill(args: argparse.Namespace) -> int:
    res = backfill_all_races(
        races_dir=pathlib.Path(args.races_dir) if args.races_dir else None,
        quotes_dir=pathlib.Path(args.quotes_dir) if args.quotes_dir else None,
        force=args.force,
        range_str=args.range,
        use_cache=not args.no_cache,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def _cli_resolve(args: argparse.Namespace) -> int:
    res = resolve_ticker(args.asset, args.hint or "")
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="分钟级行情追踪与入场成本价收益率评测工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_fetch = sub.add_parser("fetch", help="拉取 Yahoo Finance 1m/1d K 线")
    p_fetch.add_argument("--ticker", required=True, help="Yahoo Ticker 或中文资产名（如 NVDA / GC=F / 黄金）")
    p_fetch.add_argument("--range", default="5d", help="时间跨度（如 1d / 5d / 1mo）")
    p_fetch.add_argument("--interval", default="1m", choices=["1m", "1d"], help="K 线周期")
    p_fetch.add_argument("--tail", type=int, default=5, help="打印最近 N 根 K 线（0 表示全部）")
    p_fetch.add_argument("--no-cache", action="store_true", help="跳过本地缓存强制联网拉取")
    p_fetch.add_argument("--json", action="store_true", help="以 JSON 格式输出")
    p_fetch.set_defaults(func=_cli_fetch)

    p_eval = sub.add_parser("eval", help="评估单个事件的全部赛跑记录并落盘 store/quotes/<event_id>.json")
    p_eval.add_argument("--event-id", required=True, help="事件 ID")
    p_eval.add_argument("--range", default="5d", help="1m K 线拉取范围")
    p_eval.add_argument("--races-dir", default=None, help="自定义 races 目录")
    p_eval.add_argument("--quotes-dir", default=None, help="自定义 quotes 输出目录")
    p_eval.add_argument("--no-cache", action="store_true", help="跳过本地缓存")
    p_eval.set_defaults(func=_cli_eval)

    p_bf = sub.add_parser("backfill", help="扫描 store/races/ 并自动回填未完成的入场价与多窗口收益率")
    p_bf.add_argument("--force", action="store_true", help="即使已 complete 也强制重新评估")
    p_bf.add_argument("--range", default="5d", help="1m K 线拉取范围")
    p_bf.add_argument("--races-dir", default=None, help="自定义 races 目录")
    p_bf.add_argument("--quotes-dir", default=None, help="自定义 quotes 输出目录")
    p_bf.add_argument("--no-cache", action="store_true", help="跳过本地缓存")
    p_bf.set_defaults(func=_cli_backfill)

    p_res = sub.add_parser("resolve", help="调试中文资产名 → Yahoo Ticker 解析")
    p_res.add_argument("--asset", required=True, help="标的中文名或英文名")
    p_res.add_argument("--hint", default="", help="可选建议代码")
    p_res.set_defaults(func=_cli_resolve)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
