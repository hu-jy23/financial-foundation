"""根据华尔街见闻宏观日历与慢层节点清单，生成 Batch 2 ~ Batch 6 的正向 Codex 调研提示词，
同时为 Batch 1 的 shocks 补齐精确北京时间 time_bjt。

用法（在 wt-recent 根目录）：
  python3 workspaces/recent_expectations_20261202/tools/prepare_batches_v3.py
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[3]
WSCN = ROOT / "workspaces" / "recent_expectations_20261202" / "jobs" / "wscn" / "dec03_11.json"
OUT_DIR = ROOT / "workspaces" / "recent_expectations_20261202" / "jobs" / "batch_v3"
SHOCKS_PATH = ROOT / "graph" / "50_recent" / "shocks.jsonl"

BATCHES = {
    "batch2_fx_cb": {
        "name": "Batch 2：外汇与海外央行（欧、日、美元）",
        "window": "2026-12-03 到 2026-12-11",
        "countries": {"日本", "欧元区", "英国", "德国", "法国", "瑞士"},
        "nodes": [
            ("美元", "对象"),
            ("美元指数DXY与广义美元指数", "对象"),
            ("日本银行与YCC", "对象"),
            ("日元", "对象"),
            ("欧洲央行与欧元区成员国", "对象"),
            ("欧元与欧元体系", "对象"),
        ],
        "hints": "重点核查：日本央行12-18会议前的官员表态/OIS加息定价变化、日本关键数据（如薪资/GDP/短观）、欧元区与英国12-17央行会议前的通胀/PMI/官员信号、美元指数DXY及美日/美欧利差引发的汇率预期偏离。美国非农/FOMC/CPI本体已在Batch 1入库，本批不要重复写美国宏观数据本体，只写海外央行与外汇本身的一阶冲击。",
    },
    "batch3_china": {
        "name": "Batch 3：中国宏观、信用、地产与A/港股",
        "window": "2026-12-03 到 2026-12-11",
        "countries": {"中国"},
        "nodes": [
            ("中国人民银行", "对象"),
            ("LPR与贷款定价", "对象"),
            ("社会融资规模", "对象"),
            ("人民币与离岸人民币", "对象"),
            ("房地产融资与住房按揭", "对象"),
            ("A股市场", "对象"),
            ("港股市场", "对象"),
        ],
        "hints": "重点核查：12-07中共中央政治局会议对2027年经济工作的定调、12-07中国11月外汇储备、12-08中国11月进出口、12-09中国11月CPI/PPI、12-09至12-10中央经济工作会议定调、12月已公布的中国金融/社融数据（若已出）以及恒生科技指数扩容生效等。严格按一阶归属写入本批节点。",
    },
    "batch4_commodities": {
        "name": "Batch 4：黄金、能源与大宗商品",
        "window": "2026-11-03 到 2026-12-11（其中原油重点补12-03→12-11，黄金与铜补近一月自身事件）",
        "countries": {"美国", "中国", "全球"},
        "kw_filter": ["原油", "EIA", "API", "黄金", "OPEC", "天然气", "铜", "储备"],
        "nodes": [
            ("黄金", "对象"),
            ("黄金的机会成本机制", "关系"),
            ("央行购金与黄金需求结构", "关系"),
            ("原油与Brent/WTI", "对象"),
            ("OPEC与闲置产能", "对象"),
            ("原油供给冲击的宏观传导", "关系"),
            ("铜与工业金属", "对象"),
        ],
        "hints": "重点核查黄金自身的一阶预期事件（如世界黄金协会WGC月度黄金ETF流向、中国央行11月/12月黄金储备变动、黄金市场自身供需或与实际利率背离的显著事件），以及12-03→12-11的EIA原油库存、OPEC/IEA月报或中东航运地缘冲击、铜供需冲击。绝对不要把美国非农/CPI/FOMC本体重复写进黄金（它们已在Batch 1入库）。",
    },
    "batch5_ai_credit": {
        "name": "Batch 5：AI算力、云厂商、存储与信用",
        "window": "2026-12-03 到 2026-12-11",
        "countries": set(),
        "kw_filter": ["博通", "英伟达", "黄仁勋", "甲骨文", "Oracle", "美光", "Micron", "CoreWeave", "HBM", "AI", "数据中心"],
        "nodes": [
            ("云服务与超大规模云厂商", "对象"),
            ("GPU与AI加速器", "对象"),
            ("HBM与存储芯片", "对象"),
            ("CoreWeave", "对象"),
            ("数据中心", "对象"),
            ("AI相关企业CDS", "对象"),
            ("数据中心项目融资的租户信用传递", "关系"),
        ],
        "hints": "重点核查：12-09/10博通（Broadcom, AVGO）FY26 Q4财报及AI收入指引相对一致预期的偏离、英伟达12-03参议院听证会/10-Q/芯片出口动态、CoreWeave/甲骨文（12-14财报前）/云厂商资本开支或数据中心项目融资与CDS利差异动、HBM/美光（12-17财报前）与SK海力士的供需或指引变化。",
    },
    "batch6_equity_crypto": {
        "name": "Batch 6：美股大盘与数字资产",
        "window": "2026-12-03 到 2026-12-11",
        "countries": set(),
        "kw_filter": ["比特币", "加密", "ETF", "稳定币", "标普", "纳斯达克", "半导体", "通宵交易"],
        "nodes": [
            ("标普500与等权指数", "对象"),
            ("纳斯达克100指数", "对象"),
            ("费城半导体指数SOX", "对象"),
            ("比特币", "对象"),
            ("现货加密ETF", "对象"),
            ("稳定币", "对象"),
        ],
        "hints": "重点核查：12-03→12-11期间比特币与现货加密ETF资金流/监管/仓位清算事件、稳定币监管或发行规模异动、美股大盘/纳斯达克100/SOX自身显著偏离预期的行业或交易结构冲击。不要重复写美国非农/FOMC/CPI本体（已在Batch 1入库）。",
    },
}

TEMPLATE = """调研任务：正向制作快图 v3「<<name>>」在 **<<window>>** 之间真正偏离市场预期的冲击事件（以及重要“保持”），并按**一阶归属**写入本批慢层节点。现在是 2026-12-11，请结合下方华尔街见闻日历线索，联网搜索并实际打开公开网页核实原文数字。

【本批调研重点】
<<hints>>

【华尔街见闻宏观日历与快讯参考线索（精确北京时间，供核对与召回）】
<<clues>>

【本批允许写入的慢层节点（必须逐字匹配以下中文名与类型）】
<<nodes>>

【核心规则（严格遵守）】
1. **精确时间**：每条冲击尽量填 `time_bjt`（格式 `"YYYY-MM-DD HH:MM BJT"`，若确实只知日期则留空 `""`）。
2. **一阶归属**：只在 `SHOCKS` 记录客观偏离（基准查不到就不写，不要编造）；在 `NODE_ENTRIES` 只挂接到**直接受影响**的 1–2 个本批节点；没有合格一阶证据的节点老实留空。
3. **主导 / 博弈中 主线（`CLAIMS`）**：为本批有活跃变化的节点，输出截至 `2026-12-11` 的 1–2 条活跃预期主线（明确区分 `主导` 与 `博弈中`，写清最新锚与反证条件）。
4. **公开无订阅墙来源**：优先用官方机构（央行、统计局、SEC/财报公告、EIA/OPEC/WGC）及无订阅墙中英文媒体（华尔街见闻、财联社、第一财经、东方财富、CNBC、Investing、Kiplinger、FXStreet 等），实际打开正文核对数字。

【输出格式】
先用不超过 200 字总结本批核心预期主线，然后严格输出以下三个代码块（每行一个合法 JSON 对象）：

```jsonl:SHOCKS
{"shock_id": "2026-12-xx-slug", "date": "2026-12-xx", "time_bjt": "2026-12-xx HH:MM BJT", "kind": "数据发布|政策决议|官员表态|公司业绩或指引|地缘事件|市场事件", "title": "不超过20字标题", "event": "一句话客观事实", "baseline": {"type": "共识预测|市场隐含|此前指引|前日定价", "what": "被预期指标", "value": 数字或null, "unit": "单位", "as_of": "YYYY-MM-DD", "source": {"title": "标题", "publisher": "发布方", "url": "链接", "opened": true}}, "alt_baselines": [], "actual": {"what": "实际指标", "value": 数字或null, "unit": "单位"}, "deviation": {"direction": "高于预期|低于预期|符合预期|方向性偏离", "size": 数字或null, "unit": "单位"}, "gist": "无数值时一句话概括"}
```

```jsonl:NODE_ENTRIES
{"entry_id": "2026-12-xx-节点名-01", "date": "2026-12-xx", "node": "节点中文名", "node_type": "对象|关系", "shock_id": "2026-12-xx-slug", "status": "偏离|保持", "holder": "预期持有者", "after_label": "不超过14字的之后预期标签", "after": {"what": "偏离之后的预期", "value": 数字或null, "unit": "单位", "as_of": "YYYY-MM-DD", "source": {"title": "标题", "publisher": "发布方", "url": "链接", "opened": true}}, "node_note": "一句话：这次冲击对该节点预期意味着什么", "gist": "可选概括"}
```

```jsonl:CLAIMS
{"claim_id": "节点名-主线短名", "as_of": "2026-12-11", "opened_date": "2026-12-xx", "node": "节点中文名", "node_type": "对象|关系", "thesis": "一句话概括截至12-11该节点当前主导或博弈中的预期主线", "status": "主导|博弈中|边缘化", "key_anchor": "最新关键价格/概率/指引锚", "latest_shock_id": "对应shock_id", "falsifier": "后续什么数据或事件会推翻这条主线"}
```
"""


def main():
    w = json.loads(WSCN.read_text(encoding="utf-8"))
    macro = w.get("macro", [])
    lives = w.get("lives", [])

    # 1. 给 Batch 1 已有 shocks 补齐精确 time_bjt
    b1_times = {
        "2026-12-03-us-initial-claims": "2026-12-03 21:30 BJT",
        "2026-12-03-us-ism-services-nov": "2026-12-03 23:00 BJT",
        "2026-12-04-us-nfp-nov": "2026-12-04 21:30 BJT",
        "2026-12-08-us-treasury-10y-auction": "2026-12-09 02:00 BJT",
        "2026-12-09-us-fomc": "2026-12-10 03:00 BJT",
        "2026-12-10-us-cpi-nov": "2026-12-10 21:30 BJT",
        "2026-12-10-us-treasury-30y-auction": "2026-12-11 02:00 BJT",
    }
    if SHOCKS_PATH.exists():
        rows = [json.loads(l) for l in SHOCKS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
        for r in rows:
            if r["shock_id"] in b1_times and not r.get("time_bjt"):
                r["time_bjt"] = b1_times[r["shock_id"]]
        SHOCKS_PATH.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for key, cfg in BATCHES.items():
        clues = []
        kws = cfg.get("kw_filter") or []
        ctys = cfg.get("countries") or set()
        for m in macro:
            if m["importance"] < 2:
                continue
            hit = (m["country"] in ctys and not kws) or (kws and any(k.lower() in m["title"].lower() for k in kws))
            if hit:
                vals = f"今值={m['actual']} 预期={m['forecast']} 前值={m['previous']} {m['unit']}".strip()
                clues.append(f"- {m['time_bjt']}｜{m['country']}｜{m['title']}｜{vals}")
        for lv in lives:
            if kws and any(k.lower() in (lv["title"] + lv["text"]).lower() for k in kws):
                clues.append(f"- [快讯] {lv['time_bjt']}｜{lv['text'][:120]}")
        clues_txt = "\n".join(clues[:40]) or "（日历中无直接命中，请直接联网检索本批重点事件）"
        nodes_txt = "\n".join(f"- `{n}`（{t}）" for n, t in cfg["nodes"])
        text = (
            TEMPLATE.replace("<<name>>", cfg["name"])
            .replace("<<window>>", cfg["window"])
            .replace("<<hints>>", cfg["hints"])
            .replace("<<clues>>", clues_txt)
            .replace("<<nodes>>", nodes_txt)
        )
        (OUT_DIR / f"{key}.md").write_text(text, encoding="utf-8")
        print(f"生成 {key}.md（日历/快讯线索 {len(clues[:40])} 条）")


if __name__ == "__main__":
    main()
