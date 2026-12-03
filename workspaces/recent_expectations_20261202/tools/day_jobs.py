"""逐日市场大事记：为共同大波动日生成 Codex 调研任务并并行执行。

用法（在 wt-recent 根目录，Python 命令前加 PYTHONUTF8=1）：
  python .../tools/day_jobs.py prepare [--min-nodes 2]     生成 jobs/days/<日期>.md 提示词
  python .../tools/day_jobs.py run [--workers 4] [--effort medium]   并行跑尚未完成的日子，输出 jobs/out/days/<日期>.md
"""
import argparse
import csv
import json
import pathlib
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
JOBS = ROOT / "workspaces" / "recent_expectations_20261202" / "jobs"
SER = ROOT / "graph" / "50_recent" / "series"
LABEL = {"GOLD_FUT": "COMEX黄金期货", "DGS2": "美国2年期国债收益率", "DGS10": "美国10年期国债收益率", "BRENT_FUT": "Brent期货",
         "BRENT_FRED": "Brent现货", "CRWV": "CoreWeave股价", "MU": "美光股价", "SKH": "SK海力士股价", "BTC": "比特币",
         "USDJPY": "美元兑日元", "NIKKEI": "日经225", "USDCNY_YH": "美元兑人民币", "ORCL": "Oracle股价", "MSFT": "微软股价",
         "NVDA": "NVIDIA股价", "SAMSUNG": "三星电子股价", "META": "Meta股价", "GOOGL": "Alphabet股价", "AMZN": "亚马逊股价",
         "SOFR": "SOFR", "REAL10": "10年期TIPS实际收益率", "TTF": "TTF天然气期货"}
BP = {"DGS2", "DGS10", "SOFR", "REAL10"}

PROMPT = """调研任务：弄清楚 {date} 这一天各市场为什么这样波动。你可以联网搜索并打开网页。目前日期是 2026-12-03，所以这些都是已经发生的事。

【当天各锚定指标的变动，来自原始行情数据，已核对，不用再查】
{table}
（日期是该市场的交易日；美股用美东收盘，亚洲市场用当地收盘，收益率用美东收盘。）

【要做的事】
1. 找出这一天以及前一个交易日收盘后到这一天收盘之间，最可能驱动上述波动的新闻和事件。按发生顺序，每条写：发生的时间（带时区）、一句话事实、发布方、链接、你是“打开读了正文”还是“只看到搜索摘要”。
2. 对表里每个变动明显的指标，写出你认为最能解释它的新闻，并说出证据：价格变动的时间点和新闻时间的先后、媒体自己的归因、多个来源是否一致。证据不足就写“未能确定”，并列出候选，不要硬归因。
3. 记录这一天里“某个主体对某个对象的预期发生了变化”的情况：机构或分析师的预测调整、央行官员表态改变市场定价、市场隐含概率变化（如利率期货概率）、公司指引调整。只写你读到原文的数字。
4. 同一个事件如果影响多个市场，只写一次，并列出它影响了哪些指标。

【输出格式】先写不超过 400 字的中文说明（当天发生了什么、哪些指标有解释、哪些没有）。然后在最后输出一个 ```jsonl 代码块，一行一条记录，字段如下（取不到的字段写 null，不要编）：
{{"day": "{date}", "event_id": "{date}-序号", "time": "ISO时间带时区或null", "headline": "一句话事实", "category": "货币政策|通胀与数据|地缘与能源|AI与科技|加密|日本|中国|公司财报|其他", "publisher": "发布方", "url": "链接", "opened": true或false, "affects": ["受影响的锚定指标，用上表里的名字"], "driver_strength": "强|中|弱|未能确定", "evidence": "归因的证据，一句话", "expectation_changes": [{{"holder": "谁", "metric": "指标", "prior": 数字或null, "now": 数字或null, "unit": "单位", "horizon": "期限或null", "note": "一句话"}}]}}
没有检索到的、没有打开读过的，不要写成确定的事实。"""


def series(sid):
    with (SER / f"{sid}.csv").open(encoding="utf-8") as f:
        r = csv.reader(f); next(r)
        return [(d, float(v)) for d, v in r]


def prepare(min_nodes, extra=None):
    mv = json.loads((JOBS / "move_days.json").read_text(encoding="utf-8"))
    cnt = {}
    for node, sids in mv.items():
        for sid, info in sids.items():
            for d in info["days"]:
                cnt.setdefault(d["date"], set()).add(node)
    days = sorted(set(d for d, ns in cnt.items() if len(ns) >= min_nodes) | set((extra or "").split(",")) - {""})  # extra：最近几天无论波动大小都查，保证覆盖到最新
    (JOBS / "days").mkdir(parents=True, exist_ok=True)
    allsids = [s for sids in mv.values() for s in sids]
    for day in days:
        lines = []
        for sid in dict.fromkeys(allsids):
            s = series(sid)
            for (d0, v0), (d1, v1) in zip(s, s[1:]):
                if d1 == day:
                    c = (v1 - v0) * 100 if sid in BP else (v1 / v0 - 1) * 100
                    lines.append(f"- {LABEL.get(sid, sid)}：{c:+.1f}{'bp' if sid in BP else '%'}（收于 {v1:g}）")
        (JOBS / "days" / f"{day}.md").write_text(PROMPT.format(date=day, table="\n".join(lines)), encoding="utf-8")
    print(f"生成 {len(days)} 个日子:", " ".join(d[5:] for d in days))


def run_one(day, effort):
    out = JOBS / "out" / "days" / f"{day}.md"
    if out.exists() and out.stat().st_size > 200:
        return day, "已有，跳过"
    import time
    msg = ""
    for attempt in range(3):  # WSL 并发启动偶发 E_UNEXPECTED，错开后重试
        time.sleep(2 + 4 * attempt)
        r = subprocess.run([sys.executable, str(HERE / "codex_ask.py"), "--prompt-file", str(JOBS / "days" / f"{day}.md"),
                            "--out", str(out), "--effort", effort, "--timeout", "1500"],
                           capture_output=True, text=True, encoding="utf-8", env={**__import__("os").environ, "PYTHONUTF8": "1"})
        msg = (r.stdout.strip().splitlines() or ["(无输出)"])[0] + ("" if r.returncode == 0 else f" 失败 {r.returncode}: {r.stderr[-120:]}")
        if out.exists() and out.stat().st_size > 200:
            return day, f"{msg}（第{attempt + 1}次）"
    return day, "三次都失败：" + msg


def run(workers, effort, only=None):
    days = sorted(p.stem for p in (JOBS / "days").glob("*.md"))
    if only:
        days = [d for d in days if d in only.split(",")]
    (JOBS / "out" / "days").mkdir(parents=True, exist_ok=True)
    print(f"{len(days)} 个任务，并行 {workers}", flush=True)
    with ThreadPoolExecutor(workers) as ex:
        for day, msg in ex.map(lambda d: run_one(d, effort), days):
            print(day, msg, flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare"); p.add_argument("--min-nodes", type=int, default=2); p.add_argument("--extra", default=None, help="逗号分隔的日期，无论波动大小都生成")
    r = sub.add_parser("run"); r.add_argument("--workers", type=int, default=4); r.add_argument("--effort", default="medium"); r.add_argument("--only", default=None, help="逗号分隔的日期")
    a = ap.parse_args()
    prepare(a.min_nodes, a.extra) if a.cmd == "prepare" else run(a.workers, a.effort, a.only)
