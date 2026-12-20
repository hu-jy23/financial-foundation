"""严格防未来泄漏（mask future info）的历史事件重放评测脚本。

对指定通过新 watcher（Code + deepseek-v4-pro）放行的事件集合：
1. 将每条事件的 detected_at / cutoff_ts 严格锁定为其原始 published_at（并清空 snapshot_dir，
   强制 graph_ctx 与 rag 均按 < published_at 动态过滤，绝对屏蔽截点之后的任何图谱/研报/快讯）；
2. 仅运行可严格屏蔽未来信息的 G1（裸LLM）/ G2（同源RAG）/ G3（双层图谱）三模式
   （跳过 G4 联网搜索，因当前时刻联网无法真正屏蔽事后网页）；
3. 赛跑完成后，按每名选手的真实耗时折算模拟交卷时刻 t_done_sim = published_at + latency_sec，
   调用 market/quote_tracker 计算 7 档（30m/1h/2h/4h/6h/12h/1d）真实历史收益率并生成独立看板。
"""
from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import re
import sys
import concurrent.futures
from typing import Any, Dict, List

LIVE_EVAL_ROOT = pathlib.Path(__file__).resolve().parent
if str(LIVE_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(LIVE_EVAL_ROOT))

import schemas  # noqa: E402
from watcher import trigger_rules as tr, agent_gate as ag  # noqa: E402
from runners import live_race, dashboard  # noqa: E402
from market import quote_tracker  # noqa: E402

BJT = datetime.timezone(datetime.timedelta(hours=8))


def _shift_iso(iso_str: str, delta_sec: float) -> str:
    dt = datetime.datetime.fromisoformat(iso_str)
    return (dt + datetime.timedelta(seconds=float(delta_sec))).astimezone(BJT).isoformat(timespec="seconds")


def select_approved_events(stream_path: pathlib.Path) -> List[Dict[str, Any]]:
    lines = [json.loads(l) for l in stream_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    cat = tr.NodeCatalog()
    seen_hashes = set()
    candidates = []
    for r in lines:
        if r.get("source_kind") != "live_flash":
            continue
        title = str(r.get("title") or "")
        body = str(r.get("body_text") or "")
        dec = tr.evaluate_flash_trigger(title, body, 1, cat)
        if dec.is_noise or dec.rule == "digest_or_preview":
            continue
        norm_sig = re.sub(r"\s+", "", (title + body[:80]))
        h = hashlib.sha1(norm_sig.encode("utf-8", errors="ignore")).hexdigest()[:16]
        if h in seen_hashes:
            continue
        seen_hashes.add(h)
        if dec.triggered:
            candidates.append((r, dec))

    approved = []
    for r, dec in candidates:
        v = ag.judge_flash_with_agent(
            title=str(r.get("title") or ""),
            body=str(r.get("body_text") or ""),
            score=1,
            rule_hint=dec.trigger_reason,
            candidate_nodes=dec.candidate_nodes,
        )
        if v.get("ok") and v.get("trigger"):
            pub = str(r.get("published_at") or "")
            sid = str(r.get("doc_id") or "").replace("wscn-live-", "")
            tag_date = pub[:10].replace("-", "")
            tag_time = pub[11:19].replace(":", "")
            ev = {
                "event_id": f"replay-{tag_date}-{tag_time}-wscn-{sid}",
                "source_kind": "live_flash",
                "source_id": sid,
                "title": str(r.get("title") or ""),
                "body": str(r.get("body_text") or ""),
                "published_at": pub,
                # 严格 mask future info：截点锁死在事件发布时刻！
                "detected_at": pub,
                "trigger_reason": f"{dec.trigger_reason}+agent:{v.get('category','ok')}",
                "channel": "replay",
                "url": str(r.get("url") or ""),
                "calendar_meta": {},
                "candidate_nodes": dec.candidate_nodes,
                # 清空 snapshot_dir，强制 graph_ctx 按 < published_at 动态过滤！
                "snapshot_dir": "",
            }
            approved.append(ev)
    return approved


def main() -> int:
    store_dir = LIVE_EVAL_ROOT / "store_replay_v2"
    (store_dir / "events").mkdir(parents=True, exist_ok=True)
    (store_dir / "races").mkdir(parents=True, exist_ok=True)
    (store_dir / "quotes").mkdir(parents=True, exist_ok=True)

    approved = select_approved_events(schemas.CORPUS_STREAM_PATH)
    print(f"Selected {len(approved)} future-masked events for replay (G1/G2/G3 x 3 models = {len(approved)*9} runs):")
    for ev in approved:
        ev_p = store_dir / "events" / f"{ev['event_id']}.json"
        ev_p.write_text(json.dumps(ev, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  - {ev['event_id']} | cutoff={ev['detected_at']} | {ev['title'][:45]}")

    for idx, ev in enumerate(approved, 1):
        ev_p = store_dir / "events" / f"{ev['event_id']}.json"
        race_p = store_dir / "races" / f"{ev['event_id']}.json"
        if race_p.exists():
            print(f"[{idx}/{len(approved)}] SKIP already raced: {ev['event_id']}")
            continue
        print(f"\n[{idx}/{len(approved)}] RACING {ev['event_id']} (cutoff={ev['detected_at']})...")
        res = live_race.run_race(
            event=ev_p,
            models="deepseek,hydrogen,codex_6luna",
            modes="G1,G2,G3",
            mock=False,
            store_dir=store_dir,
            refresh_dashboard=False,
            enqueue_evolution=False,
        )
        # 将 runs 里的 started_at / finished_at 按事件发布时刻 + 实测 latency_sec 对齐，便于真实历史 1m K 线回测
        race_data = json.loads(race_p.read_text(encoding="utf-8"))
        pub = ev["published_at"]
        for r in race_data.get("runs", []):
            r["wall_started_at"] = r.get("started_at")
            r["wall_finished_at"] = r.get("finished_at")
            r["started_at"] = pub
            r["finished_at"] = _shift_iso(pub, float(r.get("latency_sec") or 0.0))
        race_p.write_text(json.dumps(race_data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  DONE ok={res.get('ok')}/{res.get('entrants')} err={res.get('error')} timeout={res.get('timeout')}")

    print("\n=== BACKFILLING 7-WINDOW HISTORICAL RETURNS (30m/1h/2h/4h/6h/12h/1d) ===")
    bf = quote_tracker.backfill_all_races(
        races_dir=store_dir / "races",
        quotes_dir=store_dir / "quotes",
        force=True,
    )
    print(json.dumps(bf, ensure_ascii=False, indent=2))
    dashboard.build_dashboard(store_dir=store_dir)
    print(f"Dashboard built: {store_dir / 'dashboard.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
