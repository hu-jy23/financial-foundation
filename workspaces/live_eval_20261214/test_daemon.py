"""总控守护进程 live_daemon.py 隔离沙盒测试（零外部网络与 API 消耗）。"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

LIVE_EVAL_ROOT = pathlib.Path(__file__).resolve().parent
if str(LIVE_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(LIVE_EVAL_ROOT))

import live_daemon  # noqa: E402
import schemas  # noqa: E402


class _FakeWatcher:
    def __init__(self, store_dir: pathlib.Path, events: list, corpus_added: int = 3):
        self.store_dir = store_dir
        self._events = events
        self._corpus_added = corpus_added
        self.calls = 0

    def poll_once(self):
        self.calls += 1
        ev_dir = self.store_dir / "events"
        ev_dir.mkdir(parents=True, exist_ok=True)
        paths = []
        for ev in self._events:
            p = ev_dir / f"{ev['event_id']}.json"
            p.write_text(json.dumps(ev, ensure_ascii=False), encoding="utf-8")
            paths.append(str(p))
        stream_p = self.store_dir / "corpus_stream.jsonl"
        with stream_p.open("a", encoding="utf-8") as fh:
            for i in range(self._corpus_added):
                fh.write(json.dumps({"doc_id": f"doc-{self.calls}-{i}", "title": "t"}) + "\n")
        return {
            "detected_at": schemas.now_bjt_iso(),
            "elapsed_sec": 0.12,
            "lives": {"new": len(self._events)},
            "vip": {"queued_pipeline_b": 1},
            "corpus_records_prepared": self._corpus_added,
            "triggered_events": self._events,
            "triggered_paths": paths,
            "errors": [],
        }


class TestLiveDaemonOrchestrator(unittest.TestCase):
    def test_daemon_serializes_events_by_default(self):
        from unittest.mock import patch
        for extra, limit in [([], 1), (["--max-concurrent-races", "2"], 2)]:
            with self.subTest(limit=limit), patch.object(live_daemon, "LiveEvalOrchestrator") as factory:
                live_daemon.main(["--daemon", "--models", "deepseek,codex_6luna,codex_63astra", *extra])
                self.assertEqual(factory.call_args.kwargs["max_concurrent_races"], limit)
                self.assertEqual(factory.call_args.kwargs["models"], "deepseek,codex_6luna,codex_63astra")
                factory.return_value.run_forever.assert_called_once()

    def test_quiet_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            watcher = _FakeWatcher(root, [], 1)
            calls = []
            def sync(*args):
                calls.append(1)
                return {"backend": "tfidf" if len(calls)==1 else "zhipu"}
            orch = live_daemon.LiveEvalOrchestrator(store_dir=root, watcher=watcher, rag_sync_fn=sync)
            try:
                orch.seed_baseline()
                watcher._corpus_added = 0
                orch.seed_baseline()
                orch.seed_baseline()
                self.assertEqual(len(calls),2)
                self.assertFalse(orch._rag_degraded)
            finally:
                orch.shutdown()

    def test_seed_baseline_syncs_rag_without_racing(self):
        with tempfile.TemporaryDirectory(prefix="test_daemon_seed_") as td:
            store = pathlib.Path(td)
            ev = {
                "event_id": "old-flash-001",
                "source_kind": "live_flash",
                "source_id": "1001",
                "title": "存量旧快讯",
                "body": "测试旧快讯",
                "published_at": "2026-12-12T10:00:00+08:00",
                "detected_at": "2026-12-14T03:00:00+08:00",
                "trigger_reason": "whitelist:ORCL",
            }
            rag_calls = []
            race_calls = []
            orch = live_daemon.LiveEvalOrchestrator(
                store_dir=store,
                watcher=_FakeWatcher(store, [ev], corpus_added=2),
                rag_sync_fn=lambda p, log: rag_calls.append(p) or {"added": 2},
                race_fn=lambda **kw: race_calls.append(kw),
                backfill_fn=lambda **kw: {"scanned": 0, "updated": 0, "errors": 0},
                dashboard_fn=lambda **kw: None,
            )
            try:
                res = orch.seed_baseline()
                self.assertEqual(len(rag_calls), 1)
                self.assertEqual(len(race_calls), 0)
                self.assertEqual(res["dispatched_races"], [])
                self.assertTrue((store / "daemon_heartbeat.json").exists())
            finally:
                orch.shutdown()

    def test_tick_dispatches_flash_blocks_vip_runs_mock_race_and_backfill(self):
        with tempfile.TemporaryDirectory(prefix="test_daemon_tick_") as td:
            store = pathlib.Path(td)
            flash_ev = {
                "event_id": "live-flash-001",
                "source_kind": "live_flash",
                "source_id": "2001",
                "title": "甲骨文公布Q2财报超预期",
                "body": "甲骨文云基础设施收入同比增长52%。",
                "published_at": "2026-12-14T05:00:00+08:00",
                "detected_at": "2026-12-14T05:00:10+08:00",
                "trigger_reason": "whitelist:ORCL",
                "candidate_nodes": ["甲骨文"],
            }
            vip_ev = {
                "event_id": "live-vip-999",
                "source_kind": "vip_article",
                "source_id": "9999",
                "title": "深度复盘研报",
                "body": "事后深度复盘。",
                "published_at": "2026-12-14T05:00:00+08:00",
                "detected_at": "2026-12-14T05:00:10+08:00",
                "trigger_reason": "vip_guard_test",
            }
            rag_calls = []
            bf_calls = []
            orch = live_daemon.LiveEvalOrchestrator(
                store_dir=store,
                models="deepseek",
                modes="G1,G2,G3,G4",
                mock=True,
                watcher=_FakeWatcher(store, [flash_ev, vip_ev], corpus_added=4),
                rag_sync_fn=lambda p, log: rag_calls.append(str(p)) or {"synced": 4},
                backfill_fn=lambda **kw: bf_calls.append(kw) or {"scanned": 1, "updated": 1, "errors": 0},
            )
            try:
                res = orch.tick(wait_races=True, trigger_races=True, force_backfill=True)
                self.assertEqual(res["dispatched_races"], ["live-flash-001"])
                self.assertEqual(len(rag_calls), 1)
                self.assertEqual(len(bf_calls), 1)
                self.assertTrue((store / "races" / "live-flash-001.json").exists())
                self.assertFalse((store / "races" / "live-vip-999.json").exists())
                self.assertTrue((store / "dashboard.html").exists())
                # 同一事件再次 tick 不重复赛跑
                res2 = orch.tick(wait_races=True, trigger_races=True, force_backfill=False)
                self.assertEqual(res2["dispatched_races"], [])
                st = live_daemon.print_status(store)
                self.assertEqual(st["races_completed"], 1)
            finally:
                orch.shutdown()

    def test_daemon_tick_non_blocking_backfill_does_not_starve_heartbeat(self):
        import threading
        import time

        with tempfile.TemporaryDirectory(prefix="test_daemon_nb_") as td:
            store = pathlib.Path(td)
            (store / "races").mkdir(parents=True, exist_ok=True)
            (store / "races" / "dummy.json").write_text("{}", encoding="utf-8")

            started = threading.Event()
            release = threading.Event()
            bf_count = 0

            def slow_backfill(**_kw):
                nonlocal bf_count
                bf_count += 1
                started.set()
                release.wait(timeout=2.0)
                return {"scanned": 1, "updated": 1, "errors": 0}

            orch = live_daemon.LiveEvalOrchestrator(
                store_dir=store,
                backfill_interval=30,
                watcher=_FakeWatcher(store, [], corpus_added=0),
                backfill_fn=slow_backfill,
                dashboard_fn=lambda **kw: None,
            )
            try:
                t0 = time.monotonic()
                res1 = orch.tick(wait_races=False, trigger_races=False, force_backfill=False)
                elapsed1 = time.monotonic() - t0
                self.assertLess(elapsed1, 0.35)
                self.assertEqual(res1["backfill"], {"scheduled": True})
                self.assertTrue((store / "daemon_heartbeat.json").exists())
                self.assertTrue(started.wait(timeout=1.0))

                # 在途期间再次 tick：不得阻塞，也不得重入调度第二个 backfill
                res2 = orch.tick(wait_races=False, trigger_races=False, force_backfill=False)
                self.assertEqual(res2["backfill"], {"scheduled": False, "already_in_flight": True})

                release.set()
                orch._backfill_future.result(timeout=2.0)
                self.assertEqual(bf_count, 1)

                # 完成后的下一次 tick 在 backfill_interval 内不得立即触发第二次
                res3 = orch.tick(wait_races=False, trigger_races=False, force_backfill=False)
                self.assertIsNone(res3["backfill"])
            finally:
                release.set()
                orch.shutdown()


if __name__ == "__main__":
    unittest.main(verbosity=2)
