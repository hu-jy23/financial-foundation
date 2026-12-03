"""节点级扫描：让 Codex 逐周收集该节点上有署名主体的预期变化，输出 JSONL。

用法（在 wt-recent 根目录，Python 命令前加 PYTHONUTF8=1）：
  python .../tools/node_jobs.py prepare
  python .../tools/node_jobs.py run [--workers 3] [--effort medium] [--only 黄金,比特币]
输入：events/market_days.jsonl（已查明的当日事件）、旧页面 log（作线索，标注未审）。输出：jobs/out/nodes/<节点>.md
"""
import argparse
import json
import os
import pathlib
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_views as bv  # noqa: E402

JOBS = bv.JOBS
LEGACY = bv.ROOT / "workspaces" / "recent_expectations_20261202" / "legacy_logs"

BRIEF = {
    "黄金": ("COMEX 黄金期货", "机构金价预测与调整（高盛、摩根大通、瑞银、花旗、美银、摩根士丹利、汇丰、渣打、德银、ING、TD Securities、澳新、法兴）；世界黄金协会的需求判断；央行购金（中国人民银行、波兰、土耳其、印度央行）；黄金 ETF 资金流的机构解读；实际利率与美元对金价影响的机构解读；保证金与流动性事件"),
    "货币政策冲击的期限结构传导": ("美国 2 年期和 10 年期国债收益率", "联储官员表态（Waller、Williams、Musalem、Logan、Hammack、Daly、Goolsbee、Cook、Warsh、Miran、Bowman、Jefferson、Barr、Kashkari 等）；CME FedWatch 对 12-09 的加息概率读数；各大行对联储路径的预测（高盛、摩根大通、美银、德银、摩根士丹利、巴克莱、瑞银、野村、花旗、富国、汇丰）；国债拍卖与供给预期；SOFR 与回购资金市场；期限溢价与曲线形态预测"),
    "原油供给冲击的宏观传导": ("Brent 原油", "OPEC+ 11-29 会议与产量政策；IEA 月报（11-13）、EIA 短期展望（11-10）；各大行 Brent 预测（高盛、摩根大通、美银、花旗、摩根士丹利、德银、巴克莱）与 Rystad、Kpler；霍尔木兹与胡塞袭击、伊朗谈判；美国战略储备；柴油与成品油；欧洲天然气"),
    "CoreWeave": ("CoreWeave 股价", "分析师评级和目标价（Stifel、Mizuho、Jefferies、Baird、Cantor、Citizens、Rosenblatt、Oppenheimer、Citi、BofA、Deutsche Bank、Morgan Stanley）；公司 11-10 财报指引与管理层表态；融资（Meta 合同担保贷款）；无担保债收益率与 CDS；英伟达相关事件对它的影响"),
    "HBM与存储芯片": ("美光和 SK 海力士股价", "美光、SK 海力士、三星管理层表态；TrendForce 等对 DRAM、NAND、HBM 合约价与供需的预测；大摩、高盛、野村、花旗、摩根大通对存储公司的目标价和判断；SemiAnalysis 等对 AI 资本开支与 HBM 需求的预测；设备与扩产"),
    "比特币": ("比特币价格", "机构价格预测（Standard Chartered、Bernstein、Citi、Galaxy、Fundstrat、Bitwise、VanEck、JPMorgan）；期权隐含区间与波动率；现货 ETF 资金流的机构解读；清算、资金费率；监管与政策（市场结构法案、战略储备）；市场分析师（Glassnode、Bitfinex Alpha 等）"),
    "日本银行与YCC": ("美元兑日元和日经 225", "日银官员表态（植田、氷见野、高田、田村、野口等）；OIS 对 12-18 加息的定价；机构与经济学家对日银路径的预测（野村、大和、三菱日联、瑞穗、高盛、摩根大通、路透调查）；日本政府（高市、片山）对加息和日元的表态；日元干预预期；国债购买与 ETF 出售"),
    "人民币与离岸人民币": ("美元兑人民币", "央行中间价与逆周期因子；外汇存准率；机构汇率预测（路透调查、渣打、法兴、OCBC、摩根大通、高盛、中金、华创）；LPR 下调预期；离岸人民币流动性；央行政策表态"),
    "房地产融资与住房按揭": ("没有日频价格；锚点是月度 70 城新房和二手房价格、LPR、按揭利率", "机构对 2027 年销售、房价、投资、新开工的预测与调整（中金、中指研究院、中信、国信、开源、华泰、花旗、高盛、摩根大通、国泰海通）；政策预期（贴息、首付、限购、城中村改造、收储）；LPR 下调预期（王青、董希淼等）；按揭利率；房企债务与展期（万科等）；70 城数据发布和预期"),
    "云服务与超大规模云厂商": ("Oracle 和微软股价", "微软、谷歌、亚马逊、Meta、Oracle 的资本开支指引与分析师预期；Oracle 债券与 CDS、融资；英伟达 SEC 调查和黄仁勋事件对 AI 链的影响；Broadcom 与 Oracle 财报前预期；数据中心电力与融资"),
}

PROMPT = """调研任务：整理「{node}」这个主题在 2026-11-03 到 2026-12-03 之间，**有署名的主体对相关对象的预期是怎样一次次改变的**。你可以联网搜索并打开网页。现在是 2026-12-03，这些都是已经发生的事。

【硬性要求】
- 只用没有订阅墙的公开来源。有订阅墙、打不开正文的不要用来支撑数字；价格时间点优先看华尔街见闻、金十数据、财联社快讯、公司或央行官网、Google Finance 一类公开页面。
- 只记录有主体（机构、分析师、央行官员、公司管理层，或明确是市场定价）的预期，每条要有对象、数字或明确方向、期限。不要把新闻事实当成预期，不要写没有署名主体的泛泛判断。
- 查不到的、没打开读过的，不要写成确定。数字只写你读到原文的。

【背景】这个主题的锚定价格是：{anchor}。要覆盖的主体和话题（提示召回用，不限于此）：{topics}。

【已经查明的当日事件，你不必重复，但可以引用它们的日期做背景】
{day_events}

【旧页面里留下的线索，没有审过，可能有错，需要你逐条核对；对的保留并补全，错的纠正，查不到的丢弃】
{legacy}

【做法】按周扫：11-03～11-09，11-10～11-16，11-17～11-23，11-24～12-03。每一周针对上面的主体逐个检索，不要只靠一两个关键词。找到的预期变化按日期记录。

【输出】先写不超过 300 字的中文说明：这个主题此刻的预期图景，哪些主体、哪些周你没有找到东西。然后在最后输出一个 ```jsonl 代码块，一行一条，字段如下（取不到写 null，不要编）：
{{"node": "{node}", "date": "YYYY-MM-DD（新闻发布日，上海时间或美东日期按来源写清）", "holder": "谁", "holder_type": "机构|市场|公司|官员", "metric": "指标", "prior": 数字或null, "now": 数字或null, "unit": "单位", "horizon": "期限或null", "change": "新增|改判|撤销|保持|到期|传闻|澄清", "note": "这条新闻带来的信息，一句话", "news": {{"title": "标题", "publisher": "发布方", "url": "链接", "opened": true或false}}}}"""


PROMPT2 = """补漏任务：下面是「{node}」这个主题在 2026-11-03 到 2026-12-03 的预期变化台账，是第一遍调研的结果，一定有遗漏。请你联网搜索并打开网页，专门找出台账里**没有**的、有署名主体的预期变化。现在是 2026-12-03。

【要求】只用没有订阅墙的公开来源；只记有署名主体或明确市场定价的预期；查不到、没打开读过的不要写成确定；数字只写读到原文的。

【要重点核对的主体和话题】{topics}
对上面每个主体逐个检索：它在这一个月里有没有发布新的预测、改判、撤销或表态，台账里有没有记。**同一主体后来又改过的，也要找出来**（例如先下调、几天后又调整）。

【已有台账（日期｜谁｜指标｜前值→现值｜期限）】
{ledger}

【输出】先写不超过 200 字的中文说明：你逐个核对了哪些主体，发现了哪些遗漏，哪些主体查不到。然后在最后输出一个 ```jsonl 代码块，**只放台账里没有的新记录**，字段如下，没有新增就输出空块：
{{"node": "{node}", "date": "YYYY-MM-DD", "holder": "谁", "holder_type": "机构|市场|公司|官员", "metric": "指标", "prior": 数字或null, "now": 数字或null, "unit": "单位", "horizon": "期限或null", "change": "新增|改判|撤销|保持|到期|传闻|澄清", "note": "一句话", "news": {{"title": "标题", "publisher": "发布方", "url": "链接", "opened": true或false}}}}"""


def prepare2():
    (JOBS / "nodes2").mkdir(parents=True, exist_ok=True)
    for node, (anchor, topics) in BRIEF.items():
        p = bv.EVD / f"{node}.jsonl"
        recs = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []
        led = "\n".join(f"{r.get('date')}｜{r.get('holder')}｜{r.get('metric')}｜{r.get('prior')}→{r.get('now')} {r.get('unit') or ''}｜{r.get('horizon') or ''}" for r in recs) or "（空）"
        (JOBS / "nodes2" / f"{node}.md").write_text(PROMPT2.format(node=node, topics=topics, ledger=led), encoding="utf-8")
    print("生成补漏任务", len(BRIEF))


def prepare():
    evs, _ = bv.load_events()
    (JOBS / "nodes").mkdir(parents=True, exist_ok=True)
    for node, (anchor, topics) in BRIEF.items():
        msids = bv.NODES[node][2]
        mine = [ev for ev in evs if any(bv.matches(ev, s) for s in msids)]
        de = "\n".join(f"- {ev['day']}：{ev.get('headline','')}" for ev in mine) or "（暂无）"
        lp = LEGACY / f"{node}.md"
        legacy = lp.read_text(encoding="utf-8")[:9000] if lp.exists() else "（无）"
        (JOBS / "nodes" / f"{node}.md").write_text(
            PROMPT.format(node=node, anchor=anchor, topics=topics, day_events=de, legacy=legacy), encoding="utf-8")
    print("生成", len(BRIEF), "个节点任务")


def run_one(node, effort, sub="nodes"):
    out = JOBS / "out" / sub / f"{node}.md"
    if out.exists() and out.stat().st_size > 200:
        return node, "已有，跳过"
    msg = ""
    for attempt in range(3):
        time.sleep(2 + 4 * attempt)
        r = subprocess.run([sys.executable, str(HERE / "codex_ask.py"), "--prompt-file", str(JOBS / sub / f"{node}.md"),
                            "--out", str(out), "--effort", effort, "--timeout", "2400"],
                           capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"})
        msg = (r.stdout.strip().splitlines() or ["(无输出)"])[0] + ("" if r.returncode == 0 else f" 失败 {r.returncode}: {r.stderr[-120:]}")
        if out.exists() and out.stat().st_size > 200:
            return node, f"{msg}（第{attempt + 1}次）"
    return node, "三次都失败：" + msg


def run(workers, effort, only, sub="nodes"):
    nodes = [n for n in BRIEF if not only or n in only.split(",")]
    (JOBS / "out" / sub).mkdir(parents=True, exist_ok=True)
    print(f"{len(nodes)} 个任务，并行 {workers}", flush=True)
    with ThreadPoolExecutor(workers) as ex:
        for n, m in ex.map(lambda x: run_one(x, effort, sub), nodes):
            print(n, m, flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    pp = sub.add_parser("prepare"); pp.add_argument("--second", action="store_true", help="生成补漏任务（第一遍跑完、build_views 之后）")
    r = sub.add_parser("run"); r.add_argument("--workers", type=int, default=3); r.add_argument("--effort", default="medium"); r.add_argument("--only", default=None)
    r.add_argument("--second", action="store_true", help="跑补漏任务")
    a = ap.parse_args()
    if a.cmd == "prepare":
        prepare2() if a.second else prepare()
    else:
        run(a.workers, a.effort, a.only, "nodes2" if a.second else "nodes")
