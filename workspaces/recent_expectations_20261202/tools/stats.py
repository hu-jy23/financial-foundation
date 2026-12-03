"""汇总每个节点的覆盖和级别统计，写入 jobs/stats.json 并打印。报告里的数字都从这里取。

用法（在 wt-recent 根目录，Python 命令前加 PYTHONUTF8=1）：python workspaces/recent_expectations_20261202/tools/stats.py
"""
import collections
import datetime
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_views as bv  # noqa: E402


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    evs, _ = bv.load_events()
    mv = json.loads((bv.JOBS / "move_days.json").read_text(encoding="utf-8"))
    out = {"nodes": {}, "totals": {}}
    lv_all = collections.Counter()
    for node, (csids, mode, msids) in bv.NODES.items():
        mine = [ev for ev in evs if any(bv.matches(ev, s) for s in msids)]
        recs = bv.load_node_records(node)
        led_all = bv.ledger([] if recs else mine, recs)
        num = [r for r in led_all if bv.num(r["now"]) is not None]
        days = {ev["day"] for ev in mine} | {(r["date"] or "")[:10] for r in led_all}
        days = {d for d in days if "2026-11-03" <= d <= "2026-12-03"}
        big = sorted({d["date"] for s in msids if s in mv.get(node, {}) for d in mv[node][s]["days"]})
        explained = {ev["day"] for ev in mine if ev.get("driver_strength") in ("强", "中", "弱")}
        rx = bv.reactions(node, num, csids)
        lv = collections.Counter(r["level"] for r in led_all)
        lv_all.update(lv)
        out["nodes"][node] = {"events": len(mine), "ledger_numeric": len(num), "ledger_qualitative": len(led_all) - len(num),
                              "days_with_record": len(days), "days_in_window": 31, "big_days": len(big),
                              "big_days_unexplained": len([d for d in big if d not in explained]), "levels": dict(lv),
                              "reactions": len(rx), "reactions_same_direction": sum(1 for x in rx if x["chg"] * x["d0"] > 0)}
    dc = [e for e in evs if e.get("opened")]
    nrec = [r for n in bv.NODES for r in bv.load_node_records(n)]
    nc = [r for r in nrec if (r.get("news") or {}).get("opened")]
    out["totals"]["backing"] = {"day_claimed": len(dc), "day_backed": sum(1 for e in dc if e["backed"]),
                                "node_claimed": len(nc), "node_backed": sum(1 for r in nc if r["backed"])}
    ledger = json.loads((bv.JOBS / "search_ledger.json").read_text(encoding="utf-8")) if (bv.JOBS / "search_ledger.json").exists() else {}
    out["totals"].update({"market_day_events": len(evs), "market_day_levels": dict(collections.Counter(e["level"] for e in evs)),
                          "node_record_levels": dict(lv_all), "search_ledger": ledger.get("totals"),
                          "generated_at": datetime.datetime.now().isoformat(timespec="seconds")})
    (bv.JOBS / "stats.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{'节点':14}{'事件':>4}{'数字台账':>8}{'定性':>5}{'有记录天数':>9}{'大波动日':>7}{'未解释':>6}{'改判':>5}{'同向':>5}")
    for n, v in out["nodes"].items():
        print(f"{n[:10]:14}{v['events']:4}{v['ledger_numeric']:8}{v['ledger_qualitative']:5}{v['days_with_record']:7}/31{v['big_days']:7}{v['big_days_unexplained']:6}{v['reactions']:5}{v['reactions_same_direction']:5}")
    print(out["totals"])


if __name__ == "__main__":
    main()
