"""快图 v3 一键日更与评测截点快照流水线。

用法（在 wt-recent 根目录）：
  # 1. 拉取当日行情 + 华尔街见闻日历与7x24快讯 + 生成当日 Codex 正向日更提示词
  python3 workspaces/recent_expectations_20261202/tools/daily_update.py --date 2026-12-14 --step prepare

  # 2. 运行当日 Codex 联网调研（正向制作 + 一阶归属）
  python3 workspaces/recent_expectations_20261202/tools/daily_update.py --date 2026-12-14 --step run

  # 3. 核验台账入库 + 强校验 + 渲染全图 + 冻结当日无泄漏评测快照（graph/50_recent/snapshots/YYYY-MM-DD/）
  python3 workspaces/recent_expectations_20261202/tools/daily_update.py --date 2026-12-14 --step commit

  # 也可一步跑完 prepare -> run -> commit：
  python3 workspaces/recent_expectations_20261202/tools/daily_update.py --date 2026-12-14 --step all

  # 仅冻结某个历史日期的只读评测快照（不改数据）：
  python3 workspaces/recent_expectations_20261202/tools/daily_update.py --date 2026-12-11 --step snapshot
"""
import argparse
import datetime
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
TOOLS = pathlib.Path(__file__).resolve().parent
RECENT = ROOT / "graph" / "50_recent"
JOBS = ROOT / "workspaces" / "recent_expectations_20261202" / "jobs"

DAILY_PROMPT = """调研任务：快图 v3 每日滚动更新（目标日期：**<<date>>**）。
请结合下方华尔街见闻当日宏观日历与 7x24 重要快讯线索，联网核实当日（<<date>>）真正偏离市场预期的客观冲击事件（以及重要“保持”，如央行按预期维持利率、关键数据完全符合预期），并严格按**一阶归属**更新相关慢层节点与活跃主线。

【当日华尔街见闻宏观日历与重要快讯线索（精确北京时间）】
<<clues>>

【当前活跃慢层节点清单（必须逐字匹配中文名；若当日明确击中慢层 catalog_index.json 中的其他节点也可按准确中文名写入）】
<<nodes>>

【当前各节点已有活跃主线（更新时请对照旧主线，显式标出动作：强化/削弱/维持/转向/证伪/新立，以及状态跃迁如 主导→博弈中）】
<<existing_claims>>

【规则（严格遵守）】
1. 每条冲击务必填 `time_bjt`（`"YYYY-MM-DD HH:MM BJT"`）；基准查不到就不写，绝不编造数字。
2. 严格一阶归属：同一宏观数据/财报/决议在 `SHOCKS` 只写 1 条，在 `NODE_ENTRIES` 只挂接到直接受影响的 1–2 个节点，不跨跳硬塞。
3. 顺手刷新当日受影响节点的 `CLAIMS`（`as_of: "<<date>>"`，对照上方已有主线，写明 `action` 与 `prev_status` → `status`，例如由「主导」演进为「博弈中」）。
4. 只用无订阅墙、实际打开读到正文的公开来源（官方机构、财报公告、华尔街见闻、财联社、第一财经、东方财富、CNBC、Kiplinger、Investing 等）。
5. 如果当日确实没有值得入库的偏离或重要保持，三个代码块可以留空。

【输出格式】
先用不超过 150 字总结 <<date>> 当日市场预期变化，然后严格输出三个代码块：

```jsonl:SHOCKS
{"shock_id": "<<date>>-slug", "date": "<<date>>", "time_bjt": "<<date>> HH:MM BJT", "kind": "数据发布|政策决议|官员表态|公司业绩或指引|地缘事件|市场事件", "title": "不超过20字标题", "event": "一句话客观事实", "baseline": {"type": "共识预测|市场隐含|此前指引|前日定价", "what": "被预期指标", "value": 数字或null, "unit": "单位", "as_of": "<<date>>", "source": {"title": "标题", "publisher": "发布方", "url": "链接", "opened": true}}, "alt_baselines": [], "actual": {"what": "实际指标", "value": 数字或null, "unit": "单位"}, "deviation": {"direction": "高于预期|低于预期|符合预期|方向性偏离", "size": 数字或null, "unit": "单位"}, "gist": "无数值时一句话概括"}
```

```jsonl:NODE_ENTRIES
{"entry_id": "<<date>>-节点名-01", "date": "<<date>>", "node": "节点中文名", "node_type": "对象|关系", "shock_id": "<<date>>-slug", "status": "偏离|保持", "holder": "预期持有者", "after_label": "不超过14字的之后预期标签", "after": {"what": "偏离之后的预期", "value": 数字或null, "unit": "单位", "as_of": "<<date>>", "source": {"title": "标题", "publisher": "发布方", "url": "链接", "opened": true}}, "node_note": "一句话：这次冲击对该节点预期意味着什么", "gist": "可选概括"}
```

```jsonl:CLAIMS
{"claim_id": "节点名-主线短名", "as_of": "<<date>>", "opened_date": "<<date>>", "node": "节点中文名", "node_type": "对象|关系", "action": "强化|削弱|维持|转向|证伪|新立", "prev_status": "旧状态或null", "status": "主导|博弈中|边缘化|已证伪", "thesis": "一句话概括截至<<date>>该节点的主导或博弈中主线", "key_anchor": "最新关键锚", "latest_shock_id": "对应shock_id", "falsifier": "反证条件"}
```
"""


def run_py(script, args):
    cmd = [sys.executable, str(TOOLS / script), *args]
    print(">>>", " ".join(cmd))
    r = subprocess.run(cmd, cwd=str(ROOT))
    if r.returncode != 0:
        sys.exit(r.returncode)


def do_prepare(day, skip_series=False):
    next_day = (datetime.date.fromisoformat(day) + datetime.timedelta(days=1)).isoformat()
    if not skip_series:
        run_py("fetch_series.py", ["--end", next_day])
    wscn_out = JOBS / "wscn" / f"day_{day}.json"
    run_py("fetch_wscn.py", ["--start", day, "--end", day, "--with-lives", "--out", str(wscn_out)])

    w = json.loads(wscn_out.read_text(encoding="utf-8"))
    clues = []
    for m in w.get("macro", []):
        if m.get("importance", 0) >= 2:
            vals = f"今值={m['actual']} 预期={m['forecast']} 前值={m['previous']} {m['unit']}".strip()
            clues.append(f"- {m['time_bjt']}｜{m['country']}｜{m['title']}｜{vals}")
    for lv in w.get("lives", []):
        if lv.get("date") == day:
            clues.append(f"- [快讯] {lv['time_bjt']}｜{lv['text'][:120]}")

    active_nodes = sorted(p.stem.replace("／", "/") for p in (RECENT / "nodes").glob("*.jsonl"))
    # 收集当前已有活跃主线，供 Codex 做状态跃迁（如 主导→博弈中）
    claim_lines = []
    for cp in sorted((RECENT / "claims").glob("*.jsonl")):
        rows = [json.loads(l) for l in cp.read_text(encoding="utf-8").splitlines() if l.strip()]
        latest = {}
        for c in rows:
            if (c.get("as_of") or "") < day:
                latest[c["claim_id"]] = c
        for c in latest.values():
            claim_lines.append(f"- [{c.get('status')}] {c.get('claim_id')}（{c.get('node')}）：{c.get('thesis')}")
    prompt_dir = JOBS / "daily"
    prompt_dir.mkdir(parents=True, exist_ok=True)
    prompt_path = prompt_dir / f"{day}.md"
    text = (
        DAILY_PROMPT.replace("<<date>>", day)
        .replace("<<clues>>", "\n".join(clues[:60]) or "（当日无二星以上日历条目，请直接核查当日重大快讯与财报）")
        .replace("<<nodes>>", "、".join(active_nodes))
        .replace("<<existing_claims>>", "\n".join(claim_lines[:50]) or "（暂无历史主线）")
    )
    prompt_path.write_text(text, encoding="utf-8")
    print(f"已生成当日提示词：{prompt_path}（线索 {len(clues[:60])} 条）")


def do_run(day, effort="medium"):
    prompt_path = JOBS / "daily" / f"{day}.md"
    out_path = JOBS / "out" / "daily" / f"{day}.md"
    if not prompt_path.exists():
        raise SystemExit(f"找不到提示词 {prompt_path}，请先运行 --step prepare")
    run_py("codex_ask.py", ["--prompt-file", str(prompt_path), "--out", str(out_path), "--search", "live", "--effort", effort, "--timeout", "600"])


def do_snapshot(day):
    snap_dir = RECENT / "snapshots" / day
    run_py("render_v3.py", ["--as-of", day, "--out", str(snap_dir)])
    print(f"已冻结无泄漏截点快照：{snap_dir}")


def do_commit(day):
    out_path = JOBS / "out" / "daily" / f"{day}.md"
    if not out_path.exists():
        raise SystemExit(f"找不到 Codex 输出 {out_path}，请先运行 --step run")
    run_py("ingest_batch_v3.py", [str(out_path)])
    run_py("validate_fast_graph.py", ["--as-of", day])
    run_py("build_briefing.py", ["--as-of", day])
    run_py("render_v3.py", ["--as-of", day])
    run_py("evolve_slow_graph.py", ["scan", "--as-of", day])
    do_snapshot(day)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default=datetime.date.today().isoformat(), help="目标日期 YYYY-MM-DD")
    ap.add_argument("--step", required=True, choices=["prepare", "run", "commit", "all", "snapshot"])
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--skip-series", action="store_true", help="prepare 时跳过拉行情")
    a = ap.parse_args()

    if a.step == "prepare":
        do_prepare(a.date, a.skip_series)
    elif a.step == "run":
        do_run(a.date, a.effort)
    elif a.step == "commit":
        do_commit(a.date)
    elif a.step == "snapshot":
        do_snapshot(a.date)
    elif a.step == "all":
        do_prepare(a.date, a.skip_series)
        do_run(a.date, a.effort)
        do_commit(a.date)


if __name__ == "__main__":
    main()
