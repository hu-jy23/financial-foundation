"""赛后异步演化路由（Part 3 入口队列管理）。

职责：
1. 仅在赛跑结果完全落盘后，将事件或新 VIP 文章按 `source_kind` 路由并追加到
   `schemas.EVOLUTION_QUEUE_PATH`（绝不反向污染本次赛跑！）：
   - `live_flash` / `macro_calendar` -> `route="pipeline_a"`（快层 shocks/nodes/claims + 冻结新快照）
   - `vip_article` -> `route="pipeline_b"`（3–5 篇小批次提取 expectations + 慢层提案）
2. 支持查看待处理队列、按路由筛选、统计队列状态以及原子标记已消费。
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import pathlib
import sys
import threading
from typing import Any, Dict, Iterable, List, Optional, Union

_LIVE_EVAL_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(_LIVE_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_LIVE_EVAL_ROOT))

import schemas  # noqa: E402

ROUTE_BY_SOURCE_KIND: Dict[str, str] = {
    "live_flash": "pipeline_a",
    "macro_calendar": "pipeline_a",
    "vip_article": "pipeline_b",
}

_QUEUE_LOCK = threading.Lock()


def resolve_route(source_kind: str) -> str:
    """根据事件 source_kind 决定赛后异步演化管线。"""
    kind = (source_kind or "").strip().lower()
    if kind in ROUTE_BY_SOURCE_KIND:
        return ROUTE_BY_SOURCE_KIND[kind]
    # 兜底：未知或 manual_test 类事件默认归入轻量快层管线 A
    return "pipeline_a"


def _normalize_event(event: Union[schemas.LiveEvent, Dict[str, Any]]) -> Dict[str, Any]:
    if dataclasses.is_dataclass(event):
        return dataclasses.asdict(event)
    if isinstance(event, dict):
        return dict(event)
    raise TypeError(f"Unsupported event type for evolution router: {type(event)!r}")


def _read_queue_raw(queue_path: pathlib.Path) -> List[Dict[str, Any]]:
    if not queue_path.exists():
        return []
    records: List[Dict[str, Any]] = []
    with queue_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
                if isinstance(obj, dict):
                    records.append(obj)
            except json.JSONDecodeError:
                continue
    return records


def _atomic_write_queue(queue_path: pathlib.Path, records: List[Dict[str, Any]]) -> None:
    queue_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = queue_path.with_suffix(queue_path.suffix + f".{os.getpid()}.tmp")
    with tmp_path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    os.replace(tmp_path, queue_path)


def enqueue_for_evolution(
    event: Union[schemas.LiveEvent, Dict[str, Any]],
    queue_path: Optional[Union[str, pathlib.Path]] = None,
    race_file: str = "",
    event_file: str = "",
    deduplicate: bool = True,
) -> Dict[str, Any]:
    """将赛跑完毕的事件或新 VIP 文章按 source_kind 路由并写入演化队列 JSONL。"""
    ev = _normalize_event(event)
    event_id = str(ev.get("event_id") or "").strip()
    if not event_id:
        raise ValueError("event must contain a non-empty 'event_id'")

    source_kind = str(ev.get("source_kind") or "live_flash").strip()
    route = resolve_route(source_kind)
    qpath = pathlib.Path(queue_path) if queue_path is not None else schemas.EVOLUTION_QUEUE_PATH

    entry: Dict[str, Any] = {
        "queue_id": event_id,
        "event_id": event_id,
        "source_kind": source_kind,
        "source_id": str(ev.get("source_id") or ""),
        "title": str(ev.get("title") or ""),
        "published_at": str(ev.get("published_at") or ""),
        "detected_at": str(ev.get("detected_at") or ""),
        "trigger_reason": str(ev.get("trigger_reason") or ""),
        "channel": str(ev.get("channel") or ""),
        "url": str(ev.get("url") or ""),
        "route": route,
        "status": "pending",
        "enqueued_at": schemas.now_bjt_iso(),
        "consumed_at": "",
        "consumer_note": "",
        "race_file": str(race_file or ""),
        "event_file": str(event_file or ""),
    }

    with _QUEUE_LOCK:
        qpath.parent.mkdir(parents=True, exist_ok=True)
        if deduplicate and qpath.exists():
            existing = _read_queue_raw(qpath)
            for item in existing:
                if item.get("event_id") == event_id:
                    res = dict(item)
                    res["already_queued"] = True
                    return res
        with qpath.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    return entry


def list_queue(
    queue_path: Optional[Union[str, pathlib.Path]] = None,
    status: Optional[str] = "pending",
    route: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """查看演化队列条目；默认仅返回 pending，传 status=None 返回全部。"""
    qpath = pathlib.Path(queue_path) if queue_path is not None else schemas.EVOLUTION_QUEUE_PATH
    with _QUEUE_LOCK:
        records = _read_queue_raw(qpath)

    # 若历史存在重复 event_id 记录，按最后一条覆盖合并
    merged: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for rec in records:
        key = str(rec.get("event_id") or rec.get("queue_id") or len(order))
        if key not in merged:
            order.append(key)
        merged[key] = rec

    out: List[Dict[str, Any]] = []
    for key in order:
        rec = merged[key]
        if status is not None and rec.get("status") != status:
            continue
        if route is not None and rec.get("route") != route:
            continue
        out.append(rec)
    return out


def mark_consumed(
    event_ids: Union[str, Iterable[str]],
    queue_path: Optional[Union[str, pathlib.Path]] = None,
    note: str = "",
) -> int:
    """将一个或多个 event_id 标记为 consumed，返回实际更新条数。"""
    if isinstance(event_ids, str):
        target_ids = {event_ids}
    else:
        target_ids = {str(x) for x in event_ids if str(x).strip()}
    if not target_ids:
        return 0

    qpath = pathlib.Path(queue_path) if queue_path is not None else schemas.EVOLUTION_QUEUE_PATH
    updated = 0
    now_iso = schemas.now_bjt_iso()

    with _QUEUE_LOCK:
        records = _read_queue_raw(qpath)
        if not records:
            return 0
        for rec in records:
            eid = str(rec.get("event_id") or rec.get("queue_id") or "")
            if eid in target_ids and rec.get("status") != "consumed":
                rec["status"] = "consumed"
                rec["consumed_at"] = now_iso
                if note:
                    rec["consumer_note"] = note
                updated += 1
        if updated > 0:
            _atomic_write_queue(qpath, records)

    return updated


def queue_stats(
    queue_path: Optional[Union[str, pathlib.Path]] = None,
) -> Dict[str, Any]:
    """统计队列各路由与各状态数量。"""
    items = list_queue(queue_path=queue_path, status=None)
    stats: Dict[str, Any] = {
        "total": len(items),
        "pending": 0,
        "consumed": 0,
        "by_route": {
            "pipeline_a": {"pending": 0, "consumed": 0},
            "pipeline_b": {"pending": 0, "consumed": 0},
        },
    }
    for it in items:
        st = it.get("status", "pending")
        rt = it.get("route", "pipeline_a")
        if st == "consumed":
            stats["consumed"] += 1
        else:
            stats["pending"] += 1
            st = "pending"
        stats["by_route"].setdefault(rt, {"pending": 0, "consumed": 0})
        stats["by_route"][rt][st] += 1
    return stats


def _build_cli() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="赛后异步演化队列管理 CLI")
    ap.add_argument(
        "--queue",
        default=str(schemas.EVOLUTION_QUEUE_PATH),
        help="队列 JSONL 路径（默认 store/evolution_queue.jsonl）",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="列出队列条目")
    p_list.add_argument("--all", action="store_true", help="显示全部状态（默认仅 pending）")
    p_list.add_argument("--route", choices=["pipeline_a", "pipeline_b"], default=None)

    p_enq = sub.add_parser("enqueue", help="将事件 JSON 文件入队")
    p_enq.add_argument("event_file", help="事件 JSON 文件路径")
    p_enq.add_argument("--race-file", default="", help="关联赛跑结果文件路径")

    p_con = sub.add_parser("consume", help="标记一个或多个 event_id 为已消费")
    p_con.add_argument("event_ids", nargs="+", help="要标记的 event_id 列表")
    p_con.add_argument("--note", default="", help="消费备注")

    sub.add_parser("stats", help="打印队列统计")
    return ap


def main(argv: Optional[List[str]] = None) -> int:
    ap = _build_cli()
    args = ap.parse_args(argv)
    qpath = pathlib.Path(args.queue)

    if args.cmd == "list":
        status = None if args.all else "pending"
        items = list_queue(queue_path=qpath, status=status, route=args.route)
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "enqueue":
        ev_path = pathlib.Path(args.event_file)
        ev = json.loads(ev_path.read_text(encoding="utf-8"))
        rec = enqueue_for_evolution(
            ev, queue_path=qpath, race_file=args.race_file, event_file=str(ev_path)
        )
        print(json.dumps(rec, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "consume":
        n = mark_consumed(args.event_ids, queue_path=qpath, note=args.note)
        print(json.dumps({"marked_consumed": n, "event_ids": args.event_ids}, ensure_ascii=False))
        return 0

    if args.cmd == "stats":
        print(json.dumps(queue_stats(queue_path=qpath), ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
