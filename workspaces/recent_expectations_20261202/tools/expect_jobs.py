"""偏离预期的事件提炼：让 Codex 从已收集的线索里，找出真正偏离事前预期的事件，并写清事前预期、实际、之后预期。

用法（在 wt-recent 根目录，Python 命令前加 PYTHONUTF8=1）：
  python workspaces/recent_expectations_20261202/tools/expect_jobs.py prepare
  python workspaces/recent_expectations_20261202/tools/expect_jobs.py run [--workers 4] [--effort medium] [--only 黄金,比特币]
输入：逐日事件、节点表态记录、价格大波动日（都只是线索）。输出：jobs/out/expect/<节点>.md（末尾 jsonl 块）。
定义见 graph/50_recent/README.md：预期变化 ≠ 数值变化；只记相对事前预期基准出现偏离的事件。
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_views as bv  # noqa: E402
import node_jobs as nj  # noqa: E402

JOBS = bv.JOBS

PROMPT = """调研任务：找出「<<node>>」这个主题在 2026-11-03 到 2026-12-03 之间，**真正偏离了市场预期的事件**，并把每一次偏离前后的预期写清楚。你可以联网搜索并打开网页。现在是 2026-12-03，这些都是已经发生的事。

【什么叫“预期变化”——请先理解这一点，这是这次任务的核心】
预期变化不是“数字变了”。市场一直在预测，专家预测也是行业专家推算出来的，所以大多数新闻只是符合预期，早就被价格反映了，不算预期变化。
例子：美国就业数据，前值 10.0，专家预测 12.0，实际公布 14.0。数值从 10 变到 12 是符合预期，已经被市场完全定价；真正的偏离是实际值 14.0 高于预测 12.0，它会改变市场对美联储加息和就业的预期。
所以只记录**偏离预期的事件**：新信息（数据、决议、官员表态、公司业绩或指引、地缘事件）相对于**事前的预期基准**出现了偏离，并且市场或机构因此重新调整了预期。
事前的预期基准可以是：共识预测（路透或彭博调查、一致预期）、市场隐含（利率期货概率、期货曲线、期权隐含）、官方或公司此前的指引、前一天的市场定价。
一个月里真正偏离预期的事件通常只有 3 到 10 个。如果你找到的超过 12 个，说明你把符合预期的新闻也算进来了。
分析师或机构调整自己的目标价、预测，**本身不算预期变化事件**（它们多半是价格走了之后的跟随调整），但可以作为“偏离之后预期落在了哪里”的证据。

【要求】
- 只用没有订阅墙的公开来源。有订阅墙、打不开正文的不要用来支撑数字。
- 每个事件要给出：事前基准是什么、数值是多少、来自谁、什么时候、你打开读了哪个页面；实际发生了什么；偏离方向和大小；偏离之后的预期（新的市场隐含或共识）落在哪里。**基准查不到就不要写这个事件**，不要用感觉补。
- 数字只写你读到原文的。查不到写 null。同一个事件的基准和实际要用同一个单位，方便比较。
- 也可以记最多 3 条“保持”：事前有明确预期，事件发生后预期没有变（例如央行按市场预期维持利率），并且对读新闻的人有信息。

【背景】锚定价格：<<anchor>>。可以关注的主体和话题（提示召回用，不限于此）：<<topics>>

【已经收集到的线索，没有审过，可能有错，只是帮你回忆有哪些事】
当天事件（日期｜一句话）：
<<day_events>>

机构和市场的表态记录（日期｜谁｜指标｜前值→现值）：
<<ledger>>

价格上过去一个月动得最大的几天（不代表一定有预期偏离）：
<<moves>>

【输出】先写不超过 300 字的中文说明：这个主题过去一个月，市场的预期主线是什么，偏离发生在哪几次，哪些你想记但查不到基准。然后在最后输出一个 ```jsonl 代码块，一行一个事件，字段如下（取不到写 null，不要编）：
{"node": "<<node>>", "date": "YYYY-MM-DD", "status": "偏离|保持", "kind": "数据发布|政策决议|官员表态|公司业绩或指引|地缘事件|市场事件", "title": "不超过20字的头条标题，数据类末尾括号写单位，如：美国10月核心CPI环比 (%)", "gist": "不超过30字的一句话，没有数字时用它概括，如：此前表态不复任，后来复任", "after_label": "不超过14字，说明“之后预期”是什么，如：12月加息50bp概率", "event": "一句话事实", "holder": "受影响的预期持有者（市场，或具体机构）", "baseline": {"type": "共识预测|市场隐含|此前指引|前日定价", "what": "被预期的是什么", "value": 数字或null, "unit": "单位", "as_of": "YYYY-MM-DD", "source": {"title": "标题", "publisher": "发布方", "url": "链接", "opened": true或false}}, "actual": {"what": "实际发生或公布了什么", "value": 数字或null, "unit": "单位"}, "deviation": {"direction": "高于预期|低于预期|符合预期|方向性偏离", "size": 数字或null, "unit": "单位", "note": "一句话，说明这次偏离对预期意味着什么"}, "after": {"what": "偏离之后的预期", "value": 数字或null, "unit": "单位", "as_of": "YYYY-MM-DD", "source": {"title": "标题", "publisher": "发布方", "url": "链接", "opened": true或false}}}"""


def prepare():
    evs, _ = bv.load_events()
    mv = json.loads((JOBS / "move_days.json").read_text(encoding="utf-8"))
    (JOBS / "expect").mkdir(parents=True, exist_ok=True)
    for node, (anchor, topics) in nj.BRIEF.items():
        msids = bv.NODES[node][2]
        mine = [ev for ev in evs if any(bv.matches(ev, s) for s in msids)]
        de = "\n".join(f"{ev['day'][5:]}｜{ev.get('headline', '')}（{ev.get('driver_strength', '')}）" for ev in mine[:70]) or "（暂无）"
        recs = bv.load_node_records(node)
        led = bv.ledger([], recs)
        led = [r for r in led if r["holder"] and r["metric"]][-80:]
        lg = "\n".join(f"{(r['date'] or '')[5:10]}｜{r['holder']}｜{r['metric']}｜{r['prior']}→{r['now']} {r['unit'] or ''}" for r in led) or "（暂无）"
        mvl = []
        for sid, info in mv.get(node, {}).items():
            mvl.append(f"{bv.NAME.get(sid, sid)}：" + "，".join(f"{d['date'][5:]} {d['change']:+.1f}{info['unit']}" for d in info["days"]))
        text = (PROMPT.replace("<<node>>", node).replace("<<anchor>>", anchor).replace("<<topics>>", topics)
                .replace("<<day_events>>", de).replace("<<ledger>>", lg).replace("<<moves>>", "\n".join(mvl) or "（无日频价格）"))
        (JOBS / "expect" / f"{node}.md").write_text(text, encoding="utf-8")
    print("生成提炼任务", len(nj.BRIEF))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prepare")
    r = sub.add_parser("run")
    r.add_argument("--workers", type=int, default=4)
    r.add_argument("--effort", default="medium")
    r.add_argument("--only", default=None)
    a = ap.parse_args()
    prepare() if a.cmd == "prepare" else nj.run(a.workers, a.effort, a.only, "expect")
