"""管线 A｜快图 v3 每日滚动更新与评测截点快照流水线（主力 Worker：Hydrogen）。

三层无墙漏斗（prepare 阶段）：
  - 桶 A：华尔街见闻宏观日历（二星+带今值/预期）
  - 桶 B：FRED/雅虎日频行情异常波动扫描（|r| > 2σ 或硬阈值，自动查漏）
  - 桶 C：华尔街见闻 7 频道去重去噪突发快讯（已踢纯报价水文）

用法（在 wt-recent 根目录）：
  # 1. 准备当日三桶线索包与 Hydrogen 零GPT味提示词
  python3 workspaces/recent_expectations_20261202/tools/daily_update.py --date 2026-12-14 --step prepare

  # 2. （默认）由主 Agent 派 Hydrogen subagent 读取 jobs/daily/YYYY-MM-DD.md 并输出到 jobs/out/daily/YYYY-MM-DD.md
  #    （若需备用 Codex，可运行 --step run-codex）

  # 3. 入库（Hydrogen 用 --trust-opened）+ 0错误/0警告强校验 + 刷新 briefing.html 与 index.html + 冻结截点快照 + 慢图巡检
  python3 workspaces/recent_expectations_20261202/tools/daily_update.py --date 2026-12-14 --step commit --worker hydrogen

  # 仅冻结某个日期的只读评测快照：
  python3 workspaces/recent_expectations_20261202/tools/daily_update.py --date 2026-12-11 --step snapshot
"""
import argparse
import csv
import datetime
import json
import math
import pathlib
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_views as bv  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[3]
TOOLS = HERE
RECENT = ROOT / "graph" / "50_recent"
JOBS = ROOT / "workspaces" / "recent_expectations_20261202" / "jobs"

HYDROGEN_DAILY_PROMPT = """你是 Hydrogen，负责执行快图 v3 管线 A 的每日滚动更新（目标日期：**<<date>>**）。
请结合下方脚本采集的「三桶候选线索包」，自主联网核实一手公开来源（官方机构、财报公告、财政部曲线、华尔街见闻、财联社、CNBC、Morningstar 等），完成当日的**筛选、查证、归因、一阶归属与主线跃迁**。

【桶 A｜当日宏观日历数值线索（华尔街见闻日历，精确北京时间；今值与预期已给出，重点查公布后市场预期变化 after）】
<<bucket_a>>

【桶 B｜当日行情异常波动雷达（相对近 20 日波动超 2σ 或硬阈值，日历未解释的请定向倒查诱因）】
<<bucket_b>>

【桶 C｜当日 7 频道去噪突发快讯（已踢纯报价播报；请合并同类事件，剔除噪音与事后调目标价）】
<<bucket_c>>

【当前活跃慢层节点清单（必须逐字匹配中文名；若当日明确击中慢层 catalog_index.json 中其他节点也可按准确中文名写入；找不到合法节点但结构重要时只写进 SHOCKS 留作孤儿，绝不硬凑）】
<<nodes>>

【各节点现有活跃主线（更新时请对照旧主线，显式标出 action：强化/削弱/维持/转向/证伪/新立，以及状态跃迁 prev_status → status）】
<<existing_claims>>

【核心硬规则（严格遵守）】
1. **精确时间**：每条冲击填写 `time_bjt`（`"YYYY-MM-DD HH:MM BJT"`）；基准查不到就不写，绝不编造数字；基准与实际使用相同单位。
2. **一阶归属与增量原则**：每条 Shock 全局只写 1 条，只挂接直接击中的 1–2 个一阶慢层节点；`CLAIMS` 只输出当日确实发生变化或新立的主线，未受影响的节点不要重复输出。
3. **写作纯净禁令（零 GPT 味）**：
   - `gist`、`node_note`、`thesis` 只写**自然、直接、能上财经报纸的正面中文**（单句 ≤45 字）；
   - **严禁**在展示字段写入：① 防御性否定尾巴（`不能据此/尚不足以/不代表/不等于/不等同于/不能由此/不外推/不推定/须逐家/仍待验证`）；② 过程审计语（`已打开/所开研报/不挂接/留空/未将…写成/不声称`）；③ 裸 `http(s)://` 链接（URL 只放 `source.url`）；④ `thesis` 开头冗余的 `主导：`/`博弈中：` 前缀。
   - 如需交代口径分歧、为何留空或为何不挂某节点，**统一写在代码块之外的「核验手记」里**，绝不污染 JSONL 展示字段。
4. 若当日确实无值得入库的偏离或重要保持，三个代码块留空即可。

【输出格式】
先用不超过 180 字写当日摘要与「核验手记」（如有口径说明放此处），然后严格输出三个代码块：

```jsonl:SHOCKS
{"shock_id": "<<date>>-slug", "date": "<<date>>", "time_bjt": "<<date>> HH:MM BJT", "kind": "数据发布|政策决议|官员表态|公司业绩或指引|地缘事件|市场事件", "title": "不超过20字标题", "event": "一句话客观事实", "baseline": {"type": "共识预测|市场隐含|此前指引|前日定价", "what": "被预期指标", "value": 数字或null, "unit": "单位", "as_of": "<<date>>", "source": {"title": "标题", "publisher": "发布方", "url": "链接", "opened": true}}, "alt_baselines": [], "actual": {"what": "实际指标", "value": 数字或null, "unit": "单位"}, "deviation": {"direction": "高于预期|低于预期|符合预期|方向性偏离", "size": 数字或null, "unit": "单位"}, "gist": "≤45字自然正面概括"}
```

```jsonl:NODE_ENTRIES
{"entry_id": "<<date>>-节点名-01", "date": "<<date>>", "node": "节点中文名", "node_type": "对象|关系", "shock_id": "<<date>>-slug", "status": "偏离|保持", "holder": "预期持有者", "after_label": "不超过14字标签", "after": {"what": "偏离之后的预期", "value": 数字或null, "unit": "单位", "as_of": "<<date>>", "source": {"title": "标题", "publisher": "发布方", "url": "链接", "opened": true}}, "node_note": "≤45字自然正面说明", "gist": "可选概括"}
```

```jsonl:CLAIMS
{"claim_id": "节点名-主线短名", "as_of": "<<date>>", "opened_date": "<<date>>", "node": "节点中文名", "node_type": "对象|关系", "action": "强化|削弱|维持|转向|证伪|新立", "prev_status": "旧状态或null", "status": "主导|博弈中|边缘化|已证伪", "thesis": "≤55字自然正面主线（不加状态前缀）", "key_anchor": "最新关键锚", "latest_shock_id": "对应shock_id", "falsifier": "反证条件"}
```
"""


def run_py(script, args):
    cmd = [sys.executable, str(TOOLS / script), *args]
    print(">>>", " ".join(cmd))
    r = subprocess.run(cmd, cwd=str(ROOT))
    if r.returncode != 0:
        sys.exit(r.returncode)


def scan_anomalies(target_day):
    """计算全部已绑行情序列在 target_day（或最近一个交易日 <= target_day）的涨跌幅与 20 日 Z-score。"""
    ser_dir = RECENT / "series"
    anomalies = []
    seen_sid = set()
    for node, (csids, _, _) in bv.NODES.items():
        for sid in csids:
            if sid in seen_sid:
                continue
            p = ser_dir / f"{sid}.csv"
            if not p.exists():
                continue
            with p.open(encoding="utf-8") as f:
                r = csv.reader(f)
                next(r, None)
                pts = [(d, float(v)) for d, v in r if d <= target_day]
            if len(pts) < 6:
                continue
            last_d, last_v = pts[-1]
            prev_d, prev_v = pts[-2]
            # 只看 target_day 当日或前一日刚落地的最新交易日
            gap = (datetime.date.fromisoformat(target_day) - datetime.date.fromisoformat(last_d)).days
            if gap > 1 or prev_v == 0:
                continue
            is_bp = sid in bv.BP
            chg = (last_v - prev_v) * 100 if is_bp else (last_v / prev_v - 1) * 100
            hist = [
                ((pts[i][1] - pts[i - 1][1]) * 100 if is_bp else (pts[i][1] / pts[i - 1][1] - 1) * 100)
                for i in range(max(1, len(pts) - 21), len(pts) - 1)
                if pts[i - 1][1] != 0
            ]
            mean = sum(hist) / len(hist) if hist else 0.0
            std = math.sqrt(sum((x - mean) ** 2 for x in hist) / max(1, len(hist))) if hist else 0.0
            z = abs(chg - mean) / std if std > 1e-6 else 0.0
            hard = (is_bp and abs(chg) >= 8.0) or (not is_bp and abs(chg) >= 2.5)
            if z >= 1.8 or hard:
                seen_sid.add(sid)
                unit = "bp" if is_bp else "%"
                val_str = (f"{last_v:.4f}" if abs(last_v) < 10 else f"{last_v:,.2f}").rstrip("0").rstrip(".")
                anomalies.append((
                    z,
                    f"- **{node}**（{bv.NAME.get(sid, sid)}，{last_d}）：收盘 `{val_str}`，日变动 **`{chg:+.2f}{unit}`**（20日 Z={z:.1f}σ）"
                ))
    anomalies.sort(key=lambda t: t[0], reverse=True)
    return [txt for _, txt in anomalies[:15]]


def do_prepare(day, skip_series=False):
    next_day = (datetime.date.fromisoformat(day) + datetime.timedelta(days=1)).isoformat()
    if not skip_series:
        run_py("fetch_series.py", ["--end", next_day])
    wscn_out = JOBS / "wscn" / f"day_{day}.json"
    run_py("fetch_wscn.py", ["--start", day, "--end", day, "--with-lives", "--out", str(wscn_out)])

    w = json.loads(wscn_out.read_text(encoding="utf-8"))
    # 桶 A：二星+宏观日历（含带今值/预期 或 三星重要会议/决议）
    bucket_a = []
    for m in w.get("macro", []):
        imp = m.get("importance") or 0
        if imp >= 3 or (imp >= 2 and (m.get("actual") or m.get("forecast"))):
            vals = f"今值={m['actual'] or '—'} 预期={m['forecast'] or '—'} 前值={m['previous'] or '—'} {m['unit']}".strip()
            bucket_a.append(f"- {m['time_bjt']}｜{m['country']}｜{'★'*imp} {m['title']}｜{vals}")

    # 桶 B：异常波动节点
    bucket_b = scan_anomalies(day)

    # 桶 C：当日及前一日晚间（覆盖美盘盘后跨零点）7 频道去噪快讯
    prev_day = (datetime.date.fromisoformat(day) - datetime.timedelta(days=1)).isoformat()
    bucket_c = []
    for lv in w.get("lives", []):
        ld = lv.get("date") or ""
        tb = lv.get("time_bjt") or ""
        if ld == day or (ld == prev_day and tb >= f"{prev_day} 20:00"):
            sc = "【重点】" if (lv.get("score") or 0) >= 2 else ""
            bucket_c.append(f"- {tb}｜{sc}{lv['text'][:160]}")

    active_nodes = sorted(p.stem.replace("／", "/") for p in (RECENT / "nodes").glob("*.jsonl"))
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
        HYDROGEN_DAILY_PROMPT.replace("<<date>>", day)
        .replace("<<bucket_a>>", "\n".join(bucket_a[:35]) or "（当日无二星以上宏观日历条目）")
        .replace("<<bucket_b>>", "\n".join(bucket_b) or "（当日无节点触发 2σ 异常波动）")
        .replace("<<bucket_c>>", "\n".join(bucket_c[:45]) or "（当日无高分/触发词突发快讯）")
        .replace("<<nodes>>", "、".join(active_nodes))
        .replace("<<existing_claims>>", "\n".join(claim_lines[:150]) or "（暂无历史主线）")
    )
    prompt_path.write_text(text, encoding="utf-8")

    # 空日熔断提示
    quiet = (not bucket_a) and (not bucket_b) and (len(bucket_c) < 3)
    print(f"管线 A prepare 完成（{day}）：桶A日历={len(bucket_a)}，桶B异常波动={len(bucket_b)}，桶C去噪快讯={len(bucket_c)}")
    print(f"Hydrogen 提示词 -> {prompt_path}" + (" 【提示：当日偏清淡，可按需熔断跳过】" if quiet else ""))


def do_run_codex(day, effort="medium"):
    prompt_path = JOBS / "daily" / f"{day}.md"
    out_path = JOBS / "out" / "daily" / f"{day}.md"
    if not prompt_path.exists():
        raise SystemExit(f"找不到提示词 {prompt_path}，请先运行 --step prepare")
    run_py("codex_ask.py", ["--prompt-file", str(prompt_path), "--out", str(out_path), "--search", "live", "--effort", effort, "--timeout", "600"])
    print("⚠ 项目规则提醒：Codex 输出必须经独立 subagent 去 GPT 味抽查后才可执行 --step commit。")


def do_snapshot(day, force=False):
    snap_dir = RECENT / "snapshots" / day
    if snap_dir.exists() and not force:
        ts = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%H%M")
        snap_dir = RECENT / "snapshots" / f"{day}_v{ts}"
        print(f"提示：历史快照 snapshots/{day} 已锁定保护，本次另存版本快照至 {snap_dir}（如需覆盖请显式传 --force）")
    run_py("render_v3.py", ["--as-of", day, "--out", str(snap_dir)])
    bh = RECENT / "views" / "briefing.html"
    if bh.exists():
        shutil.copy2(bh, snap_dir / "briefing.html")
    print(f"已冻结无泄漏截点快照：{snap_dir}")


def do_commit(day, worker="hydrogen"):
    out_path = JOBS / "out" / "daily" / f"{day}.md"
    if not out_path.exists():
        raise SystemExit(f"找不到输出 {out_path}，请先由 Hydrogen（或 run-codex）产出该文件")
    ingest_args = [str(out_path)]
    if worker == "hydrogen":
        ingest_args.append("--trust-opened")
    run_py("ingest_batch_v3.py", ingest_args)
    run_py("validate_fast_graph.py", ["--as-of", day])
    run_py("build_briefing.py", ["--as-of", day])
    run_py("render_v3.py", ["--as-of", day])
    run_py("evolve_slow_graph.py", ["scan", "--as-of", day])
    do_snapshot(day)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default=datetime.date.today().isoformat(), help="目标日期 YYYY-MM-DD")
    ap.add_argument("--step", required=True, choices=["prepare", "run-codex", "commit", "snapshot"])
    ap.add_argument("--worker", default="hydrogen", choices=["hydrogen", "codex"])
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--skip-series", action="store_true", help="prepare 时跳过拉行情")
    ap.add_argument("--force", action="store_true", help="snapshot 时允许覆盖已有同日快照")
    a = ap.parse_args()

    if a.step == "prepare":
        do_prepare(a.date, a.skip_series)
    elif a.step == "run-codex":
        do_run_codex(a.date, a.effort)
    elif a.step == "commit":
        do_commit(a.date, a.worker)
    elif a.step == "snapshot":
        do_snapshot(a.date, force=a.force)


if __name__ == "__main__":
    main()
