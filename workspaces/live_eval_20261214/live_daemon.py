"""24/7 实时监听、同源 RAG 增量同步、G1–G5 并发赛跑与分钟级收益回填总控守护进程。

完整串联三段式架构：
  Part 1 (watcher)   -> 60s 轮询华尔街见闻 7 频道快讯 + 宏观日历 + 新 VIP 流
  Part 2 (rag/race)  -> corpus_stream 增量同步至同源 RAG；高冲击一手事件非阻塞并发拉起 G1–G5 赛跑
                        （VIP 长研报绝不触发赛跑，仅入语料流与管线 B 演化队列）
  Part 2B (market)   -> 每 5 分钟自动按 t_done + 1m Open 回填 +30m / +2h / +1d 收益率并刷新 dashboard.html
  Part 3 (evolution) -> 赛跑完成后自动入队 evolution_queue.jsonl，供管线 A / 管线 B 异步编译

常用命令（在 wt-recent 根目录）：
  # 1. 查看当前运行与数据状态
  python3 workspaces/live_eval_20261214/live_daemon.py --status

  # 2. 只读空跑检查（绝不写 store/、绝不调真实大模型 API）
  python3 workspaces/live_eval_20261214/live_daemon.py --once --dry-run

  # 3. 冷启动打底：把当前已存在的旧快讯/日历记入去重表并同步至 RAG，不触发旧事件赛跑
  python3 workspaces/live_eval_20261214/live_daemon.py --seed-baseline

  # 4. 启动 24/7 后台常驻守护进程（仅赛跑实时新发生的一手高冲击事件）
  python3 workspaces/live_eval_20261214/live_daemon.py --daemon --poll-interval 60 --backfill-interval 300
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import pathlib
import signal
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Set

LIVE_EVAL_ROOT = pathlib.Path(__file__).resolve().parent
if str(LIVE_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(LIVE_EVAL_ROOT))

import schemas  # noqa: E402
from watcher.live_watcher import LiveWatcher, WatcherConfig  # noqa: E402
from market import quote_tracker  # noqa: E402
from runners import dashboard, live_race, post_race_router  # noqa: E402


def _setup_logger(store_dir: pathlib.Path, dry_run: bool = False) -> logging.Logger:
    logger = logging.getLogger(f"live_daemon.{store_dir}")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    fmt = logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(sh)
    if not dry_run:
        store_dir.mkdir(parents=True, exist_ok=True)
        fh = RotatingFileHandler(
            str(store_dir / "daemon.log"),
            maxBytes=5 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        fh.setFormatter(fmt)
        logger.addHandler(fh)
    return logger


def _atomic_write_json(path: pathlib.Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _default_rag_sync(stream_path: pathlib.Path, logger: logging.Logger) -> Dict[str, Any]:
    """增量同步 corpus_stream.jsonl 到 Codex 同源 Hybrid RAG 索引。"""
    try:
        from rag import indexer as rag_indexer
        res = rag_indexer.sync_stream(stream=stream_path)
        return res if isinstance(res, dict) else {"result": res}
    except Exception as exc:
        logger.warning("RAG sync-stream 失败（不中断主循环）：%s", exc)
        return {"error": str(exc)}


class LiveEvalOrchestrator:
    """串联 watcher -> rag sync -> live_race -> market backfill -> dashboard 的总控器。"""

    def __init__(
        self,
        *,
        store_dir: Optional[pathlib.Path] = None,
        models: Optional[str] = None,
        modes: Optional[str] = None,
        ds_fallback_route1: bool = False,
        mock: bool = False,
        dry_run: bool = False,
        max_age_minutes: int = 30,
        poll_interval: int = 60,
        backfill_interval: int = 300,
        max_concurrent_races: int = 2,
        skip_vip: bool = False,
        watcher: Optional[LiveWatcher] = None,
        rag_sync_fn: Optional[Callable[[pathlib.Path, logging.Logger], Dict[str, Any]]] = None,
        race_fn: Optional[Callable[..., Any]] = None,
        backfill_fn: Optional[Callable[..., Dict[str, Any]]] = None,
        dashboard_fn: Optional[Callable[..., Any]] = None,
    ) -> None:
        self.store_dir = pathlib.Path(store_dir) if store_dir else schemas.STORE_DIR
        self.models = models
        self.modes = modes
        self.ds_fallback_route1 = ds_fallback_route1
        self.mock = mock
        self.dry_run = dry_run
        self.max_age_minutes = max_age_minutes
        self.poll_interval = max(10, int(poll_interval))
        self.backfill_interval = max(30, int(backfill_interval))
        self.logger = _setup_logger(self.store_dir, dry_run=dry_run)

        if watcher is not None:
            self.watcher = watcher
        else:
            wcfg = WatcherConfig(
                store_dir=self.store_dir,
                dry_run=dry_run,
                max_age_minutes=max_age_minutes,
                skip_vip=skip_vip,
                use_agent_gate=(not mock and not dry_run),
            )
            self.watcher = LiveWatcher(wcfg)

        self._rag_degraded = False
        self._rag_sync_fn = rag_sync_fn or _default_rag_sync
        self._race_fn = race_fn or live_race.run_race
        self._backfill_fn = backfill_fn or quote_tracker.backfill_all_races
        self._dashboard_fn = dashboard_fn or dashboard.build_dashboard

        self._race_pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=max(1, int(max_concurrent_races)),
            thread_name_prefix="live-race",
        )
        self._backfill_pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="live-backfill",
        )
        self._lock = threading.Lock()
        self._dashboard_lock = threading.Lock()
        self._in_flight: Set[str] = set()
        self._futures: List[concurrent.futures.Future] = []
        self._last_backfill_ts: Optional[float] = None
        self._backfill_in_flight: bool = False
        self._backfill_future: Optional[concurrent.futures.Future] = None
        self._ticks: int = 0
        self._races_submitted: int = 0
        self._races_finished: int = 0
        self._stop_event = threading.Event()

    def _run_one_race(self, event_path: pathlib.Path, event_id: str) -> Dict[str, Any]:
        t0 = time.monotonic()
        self.logger.info("[RACE START] %s (models=%s, modes=%s)", event_id, self.models or "ALL", self.modes or "G1-G5")
        try:
            res = self._race_fn(
                event=event_path,
                models=self.models,
                modes=self.modes,
                mock=self.mock,
                ds_fallback_route1=self.ds_fallback_route1,
                store_dir=self.store_dir,
                refresh_dashboard=True,
                enqueue_evolution=True,
            )
            elapsed = time.monotonic() - t0
            with self._lock:
                self._races_finished += 1
            self.logger.info("[RACE DONE] %s 耗时=%.1fs", event_id, elapsed)
            return res if isinstance(res, dict) else {"event_id": event_id, "status": "ok"}
        except Exception as exc:
            self.logger.exception("[RACE ERROR] %s 异常：%s", event_id, exc)
            return {"event_id": event_id, "status": "error", "error": str(exc)}
        finally:
            with self._lock:
                self._in_flight.discard(event_id)

    def _submit_race(self, event_path: pathlib.Path, event_id: str) -> bool:
        race_file = self.store_dir / "races" / f"{event_id}.json"
        if race_file.exists():
            return False
        with self._lock:
            if event_id in self._in_flight:
                return False
            self._in_flight.add(event_id)
            self._races_submitted += 1
            fut = self._race_pool.submit(self._run_one_race, event_path, event_id)
            self._futures.append(fut)
            # 清理已完成 future 避免内存缓慢增长
            self._futures = [f for f in self._futures if not f.done()]
        return True

    def _execute_backfill_and_dashboard(self) -> Dict[str, Any]:
        races_dir = self.store_dir / "races"
        quotes_dir = self.store_dir / "quotes"
        summary: Dict[str, Any] = {"scanned": 0, "updated": 0, "errors": 0}
        try:
            if races_dir.exists() and any(races_dir.iterdir()):
                summary = self._backfill_fn(races_dir=races_dir, quotes_dir=quotes_dir)
                self.logger.info(
                    "[MARKET BACKFILL] scanned=%s updated=%s errors=%s",
                    summary.get("scanned"), summary.get("updated"), summary.get("errors"),
                )
        except Exception as exc:
            self.logger.warning("[MARKET BACKFILL] 异常：%s", exc)
            summary["error"] = str(exc)
        try:
            with self._dashboard_lock:
                self._dashboard_fn(store_dir=self.store_dir)
        except Exception as exc:
            self.logger.warning("[DASHBOARD] 刷新异常：%s", exc)
        finally:
            with self._lock:
                self._last_backfill_ts = time.monotonic()
                self._backfill_in_flight = False
        return summary

    def _run_backfill_and_dashboard(self, force: bool = False, wait: bool = True) -> Optional[Dict[str, Any]]:
        if self.dry_run:
            return None
        now_m = time.monotonic()
        with self._lock:
            in_flight = self._backfill_in_flight
            fut = self._backfill_future
            due = (
                force
                or (self._last_backfill_ts is None)
                or ((now_m - self._last_backfill_ts) >= self.backfill_interval)
            )
        if not due and not (wait and in_flight):
            return None

        if wait:
            if in_flight and fut is not None:
                try:
                    res = fut.result()
                except Exception as exc:
                    res = {"error": str(exc)}
                if not force:
                    return res
            with self._lock:
                if self._backfill_in_flight and self._backfill_future is not None:
                    fut2 = self._backfill_future
                else:
                    self._backfill_in_flight = True
                    fut2 = None
            if fut2 is not None:
                return fut2.result()
            return self._execute_backfill_and_dashboard()

        with self._lock:
            if self._backfill_in_flight:
                return {"scheduled": False, "already_in_flight": True}
            self._backfill_in_flight = True
            self._backfill_future = self._backfill_pool.submit(self._execute_backfill_and_dashboard)
        return {"scheduled": True}

    def _write_heartbeat(self, last_report: Dict[str, Any]) -> None:
        if self.dry_run:
            return
        with self._lock:
            in_flight = sorted(self._in_flight)
            submitted = self._races_submitted
            finished = self._races_finished
        hb = {
            "pid": os.getpid(),
            "updated_at": schemas.now_bjt_iso(),
            "ticks": self._ticks,
            "poll_interval": self.poll_interval,
            "backfill_interval": self.backfill_interval,
            "models": self.models or "ALL",
            "modes": self.modes or "G1,G2,G3,G4,G5",
            "races_submitted": submitted,
            "races_finished": finished,
            "in_flight_events": in_flight,
            "rag_degraded": self._rag_degraded,
            "last_poll_elapsed_sec": round(float(last_report.get("elapsed_sec") or 0.0), 2),
            "last_triggered_count": len(last_report.get("triggered_events") or []),
            "last_corpus_added": int(last_report.get("corpus_records_prepared") or 0),
        }
        _atomic_write_json(self.store_dir / "daemon_heartbeat.json", hb)

    def tick(self, *, wait_races: bool = False, trigger_races: bool = True, force_backfill: bool = False) -> Dict[str, Any]:
        """执行单轮完整周期：监听 -> RAG 同步 -> 并发赛跑 -> 行情回填 -> 心跳落盘。"""
        self._ticks += 1
        report = self.watcher.poll_once()
        corpus_added = int(report.get("corpus_records_prepared") or 0)
        triggered_events = report.get("triggered_events") or []
        triggered_paths = report.get("triggered_paths") or []

        self.logger.info(
            "[TICK #%d] elapsed=%.2fs lives_new=%s triggered=%d vip_queued=%s corpus+=%d",
            self._ticks,
            float(report.get("elapsed_sec") or 0.0),
            (report.get("lives") or {}).get("new", 0),
            len(triggered_events),
            (report.get("vip") or {}).get("queued_pipeline_b", 0),
            corpus_added,
        )

        rag_res = None
        if not self.dry_run and (corpus_added > 0 or self._rag_degraded):
            stream_p = self.store_dir / "corpus_stream.jsonl"
            if stream_p.exists():
                rag_res = self._rag_sync_fn(stream_p, self.logger)
                self._rag_degraded = bool(rag_res.get("error") or rag_res.get("backend") == "tfidf")
                self.logger.info("[RAG SYNC] %s", rag_res)

        dispatched: List[str] = []
        if not self.dry_run and trigger_races:
            for ev, p_str in zip(triggered_events, triggered_paths):
                # 铁律二次防线：VIP 长研报绝不进入 G1-G5 实时赛跑
                if ev.get("source_kind") == "vip_article":
                    self.logger.warning("[GUARD] 跳过 VIP 研报赛跑：%s", ev.get("event_id"))
                    continue
                if self._submit_race(pathlib.Path(p_str), str(ev["event_id"])):
                    dispatched.append(str(ev["event_id"]))

        if wait_races and dispatched:
            with self._lock:
                futs = list(self._futures)
            concurrent.futures.wait(futs)

        wait_bf = bool(wait_races or force_backfill)
        bf_res = self._run_backfill_and_dashboard(
            force=force_backfill or (wait_races and bool(dispatched)),
            wait=wait_bf,
        )
        self._write_heartbeat(report)
        return {
            "tick": self._ticks,
            "watcher_report": report,
            "rag_sync": rag_res,
            "dispatched_races": dispatched,
            "backfill": bf_res,
        }

    def seed_baseline(self) -> Dict[str, Any]:
        """冷启动打底：记录当前已存在快讯/日历/VIP 到去重状态并同步进 RAG，不触发旧事件赛跑。"""
        self.logger.info("[SEED BASELINE] 正在记录当前存量快讯/日历去重基线（不触发赛跑）...")
        res = self.tick(wait_races=False, trigger_races=False, force_backfill=False)
        self.logger.info(
            "[SEED BASELINE DONE] corpus+=%d，后续 --daemon 将只赛跑新发生的一手高冲击事件。",
            int((res["watcher_report"] or {}).get("corpus_records_prepared") or 0),
        )
        return res

    def run_forever(self) -> None:
        if not self.dry_run:
            self.store_dir.mkdir(parents=True, exist_ok=True)
            (self.store_dir / "daemon.pid").write_text(f"{os.getpid()}\n", encoding="utf-8")

        def _handle_stop(signum, _frame):
            self.logger.info("收到终止信号 (%s)，等待当前轮次与在途赛跑收尾...", signum)
            self._stop_event.set()

        signal.signal(signal.SIGINT, _handle_stop)
        signal.signal(signal.SIGTERM, _handle_stop)

        self.logger.info(
            "=== 24/7 Live Eval Daemon 启动 (pid=%d, poll=%ds, backfill=%ds, max_age=%dm, models=%s, modes=%s) ===",
            os.getpid(), self.poll_interval, self.backfill_interval, self.max_age_minutes,
            self.models or "ALL", self.modes or "G1-G5",
        )
        backoff = 0
        try:
            while not self._stop_event.is_set():
                t0 = time.monotonic()
                try:
                    self.tick(wait_races=False, trigger_races=True, force_backfill=False)
                    backoff = 0
                except Exception as exc:
                    backoff = min(300, max(15, backoff * 2 if backoff else 15))
                    self.logger.exception("主循环单轮异常，%ds 后重试：%s", backoff, exc)
                    self._stop_event.wait(backoff)
                    continue
                sleep_s = max(1.0, self.poll_interval - (time.monotonic() - t0))
                self._stop_event.wait(sleep_s)
        finally:
            self.shutdown()

    def shutdown(self) -> None:
        self._race_pool.shutdown(wait=True)
        self._backfill_pool.shutdown(wait=True)
        pid_file = self.store_dir / "daemon.pid"
        if not self.dry_run and pid_file.exists():
            try:
                if pid_file.read_text(encoding="utf-8").strip() == str(os.getpid()):
                    pid_file.unlink()
            except Exception:
                pass
        self.logger.info("=== Live Eval Daemon 已安全退出 ===")


def print_status(store_dir: pathlib.Path) -> Dict[str, Any]:
    pid_file = store_dir / "daemon.pid"
    hb_file = store_dir / "daemon_heartbeat.json"
    pid = None
    running = False
    if pid_file.exists():
        try:
            pid = int(pid_file.read_text(encoding="utf-8").strip())
            os.kill(pid, 0)
            running = True
        except Exception:
            running = False
    hb = json.loads(hb_file.read_text(encoding="utf-8")) if hb_file.exists() else {}
    events_cnt = len(list((store_dir / "events").glob("*.json"))) if (store_dir / "events").exists() else 0
    races_cnt = len(list((store_dir / "races").glob("*.json"))) if (store_dir / "races").exists() else 0
    quotes_cnt = len(list((store_dir / "quotes").glob("*.json"))) if (store_dir / "quotes").exists() else 0
    evo_stats = post_race_router.queue_stats(queue_path=store_dir / "evolution_queue.jsonl")
    info = {
        "store_dir": str(store_dir),
        "daemon_running": running,
        "pid": pid,
        "heartbeat": hb,
        "events_captured": events_cnt,
        "races_completed": races_cnt,
        "quotes_tracked": quotes_cnt,
        "evolution_queue": evo_stats,
        "dashboard_html": str(store_dir / "dashboard.html"),
    }
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return info


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--once", action="store_true", help="执行单次完整轮询、RAG 同步、赛跑（同步等待）与收益回填")
    grp.add_argument("--daemon", action="store_true", help="启动 24/7 常驻守护循环")
    grp.add_argument("--seed-baseline", action="store_true", help="冷启动打底：记录存量快讯/日历至去重表与 RAG，不触发旧事件赛跑")
    grp.add_argument("--status", action="store_true", help="查看当前守护进程、事件、赛跑、行情与演化队列状态")

    ap.add_argument("--store-dir", default=str(schemas.STORE_DIR), help="数据落盘目录")
    ap.add_argument("--poll-interval", type=int, default=60, help="daemon 轮询间隔秒数（默认 60）")
    ap.add_argument("--backfill-interval", type=int, default=300, help="行情收益回填间隔秒数（默认 300）")
    ap.add_argument("--max-age-minutes", type=int, default=30, help="只赛跑最近 N 分钟内发布的一手事件（--once 默认可设为 0）")
    ap.add_argument("--max-concurrent-races", type=int, default=1,
                    help="同时运行的事件数（默认 1，限制多场 Codex 并发内存峰值，场内选手仍并行）")
    ap.add_argument("--models", default="", help="筛选参赛模型，如 deepseek,hydrogen,codex_6luna,codex_63astra（空表示全 18 选手）")
    ap.add_argument("--modes", default="", help="筛选参赛模式，如 G1,G2,G3,G4,G5（空表示全 5 模式）")
    ap.add_argument("--ds-fallback-route1", action="store_true", help="仅对 DeepSeek 强制启用路线 1 注入兜底")
    ap.add_argument("--mock", action="store_true", help="使用 mock 后端跑全链路（零 API 消耗）")
    ap.add_argument("--dry-run", action="store_true", help="只读空跑 watcher，绝不写 store/ 或调用赛跑")
    ap.add_argument("--skip-vip", action="store_true", help="跳过 VIP 频道探测")
    return ap


def main(argv: Optional[Sequence[str]] = None) -> int:
    a = build_arg_parser().parse_args(argv)
    store_dir = pathlib.Path(a.store_dir)
    if a.status:
        print_status(store_dir)
        return 0

    orch = LiveEvalOrchestrator(
        store_dir=store_dir,
        max_concurrent_races=a.max_concurrent_races,
        models=a.models or None,
        modes=a.modes or None,
        ds_fallback_route1=a.ds_fallback_route1,
        mock=a.mock,
        dry_run=a.dry_run,
        max_age_minutes=a.max_age_minutes,
        poll_interval=a.poll_interval,
        backfill_interval=a.backfill_interval,
        skip_vip=a.skip_vip,
    )
    try:
        if a.seed_baseline:
            orch.seed_baseline()
        elif a.once:
            orch.tick(wait_races=True, trigger_races=True, force_backfill=True)
        elif a.daemon:
            orch.run_forever()
    finally:
        if not a.daemon:
            orch.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
