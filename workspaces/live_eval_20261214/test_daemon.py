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


if __name__ == "__main__":
    unittest.main(verbosity=2)
