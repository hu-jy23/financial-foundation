"""生成 Scaling 批次（Batch 7 ~ Batch 10，覆盖 2026-11-03 → 2026-12-11）的正向 Codex 提示词。

用法（在 wt-recent 根目录）：
  python3 workspaces/recent_expectations_20261202/tools/prepare_scaling_v3.py
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[3]
WSCN_DIR = ROOT / "workspaces" / "recent_expectations_20261202" / "jobs" / "wscn"
OUT_DIR = ROOT / "workspaces" / "recent_expectations_20261202" / "jobs" / "batch_v3"

BATCHES = {
    "batch7_fiscal_credit": {
        "name": "Batch 7：财政、信用利差、资金流动性与化债",
        "window": "2026-11-03 到 2026-12-11",
        "kw_filter": ["赤字", "债务", "停摆", "财政", "预算", "国债", "信用", "利差", "高收益", "SOFR", "回购", "化债", "专项债", "评级"],
        "nodes": [
            ("财政赤字与初级赤字", "对象"),
            ("债务上限与政府停摆", "对象"),
            ("主权信用风险与CDS", "对象"),
            ("信用利差", "对象"),
            ("投资级公司债", "对象"),
            ("高收益债", "对象"),
            ("中国国债与政策性金融债", "对象"),
            ("地方债务置换与化债", "对象"),
            ("SOFR与担保融资基准", "对象"),
        ],
        "hints": "重点核查 2026-11-03 至 2026-12-11 期间：美国中期选举后财政赤字/预算/债务上限预期变化、主权信用评级或主权CDS异动、美元高收益债/投资级公司债信用利差偏离、SOFR/回购资金面偏紧信号、中国超长期特别国债或地方化债置换落地与债市预期变化。不要重复写美联储FOMC/非农/CPI本体。",
    },
    "batch8_energy_metals_power": {
        "name": "Batch 8：能源化工、工业金属与电力电网",
        "window": "2026-11-03 到 2026-12-11",
        "kw_filter": ["天然气", "LNG", "TTF", "白银", "铝", "铁矿", "钢铁", "煤炭", "焦煤", "铀", "核电", "电力", "电网", "能源安全", "战略储备"],
        "nodes": [
            ("天然气与LNG", "对象"),
            ("白银与贵金属", "对象"),
            ("铝与电力成本", "对象"),
            ("铁矿石与钢铁", "对象"),
            ("煤炭与焦煤", "对象"),
            ("铀", "对象"),
            ("电力、电网与发电容量", "对象"),
            ("战略储备与能源安全", "对象"),
        ],
        "hints": "重点核查 2026-11-03 至 2026-12-11 期间：欧洲TTF/美国天然气库存与寒冬/俄乌过境预期偏离、白银独立供需或暴涨暴跌偏离、铝/铁矿石/焦煤供需或中国钢厂开工预期变化、AI数据中心引发的核电/铀/美国电网容量拍卖或电力瓶颈新事件、战略石油储备(SPR)或能源安全政策。不要重复写原油EIA和黄金本体。",
    },
    "batch9_tech_giants_semi": {
        "name": "Batch 9：半导体制造与科技巨头个体",
        "window": "2026-11-03 到 2026-12-11",
        "kw_filter": ["台积电", "TSMC", "ASML", "英伟达", "NVIDIA", "AMD", "微软", "Microsoft", "谷歌", "Alphabet", "亚马逊", "Amazon", "Meta", "甲骨文", "Oracle", "美光", "Micron"],
        "nodes": [
            ("NVIDIA", "对象"),
            ("TSMC", "对象"),
            ("ASML", "对象"),
            ("AMD", "对象"),
            ("Microsoft", "对象"),
            ("Alphabet", "对象"),
            ("Amazon", "对象"),
            ("Meta", "对象"),
            ("甲骨文", "对象"),
            ("Micron", "对象"),
        ],
        "hints": "重点核查 2026-11-03 至 2026-12-11 期间这 10 家核心科技/半导体公司自身的重大预期偏离事件：TSMC 月度营收（11月/10月）与先进制程/CoWoS产能指引、ASML订单/出口指引、NVIDIA/AMD财报或产品交付与治理事件、Microsoft/Alphabet/Amazon/Meta 的AI资本开支或云业务重磅指引、甲骨文CDS/云订单/12-14财报前预期变动、Micron 12-17财报前HBM指引。每家公司只写真正有事前基准且发生偏离的事件。",
    },
    "batch10_vol_regional_trade": {
        "name": "Batch 10：波动率、区域股市、关税与出口管制",
        "window": "2026-11-03 到 2026-12-11",
        "kw_filter": ["VIX", "波动率", "CTA", "韩国", "KOSPI", "日经", "恒生", "印度", "Nifty", "关税", "出口管制", "芯片禁令", "以太坊", "ETH"],
        "nodes": [
            ("隐含波动率与实现波动率", "对象"),
            ("趋势跟随与CTA", "对象"),
            ("韩国综合股价指数KOSPI", "对象"),
            ("日经225指数", "对象"),
            ("恒生指数与恒生科技指数", "对象"),
            ("印度Nifty 50指数", "对象"),
            ("出口管制与技术限制", "对象"),
            ("关税的跨境成本分担", "关系"),
            ("以太坊与智能合约平台", "对象"),
        ],
        "hints": "重点核查 2026-11-03 至 2026-12-11 期间：VIX 波动率飙升/回落偏离事件、CTA 触发系统性减仓/加仓阈值、韩国KOSPI/日经225/印度Nifty 50/恒生科技指数的独立基本面或制度冲击、特朗普关税新政（如12-04多晶硅关税或其他行业关税）与半导体出口管制新规、以太坊协议升级/ETF资金流偏离事件。",
    },
}

TEMPLATE = """调研任务：正向制作快图 v3「<<name>>」在 **<<window>>** 之间真正偏离市场预期的冲击事件（以及重要“保持”），并按**一阶归属**写入本批慢层节点。现在是 2026-12-11，请结合下方华尔街见闻日历线索，联网搜索并实际打开公开网页核实原文数字。

【本批调研重点】
<<hints>>

【华尔街见闻日历参考线索（精确北京时间）】
<<clues>>

【本批允许写入的慢层节点（必须逐字匹配以下中文名与类型）】
<<nodes>>

【核心规则（严格遵守）】
1. **精确时间**：每条冲击尽量填 `time_bjt`（格式 `"YYYY-MM-DD HH:MM BJT"`，若确实只知日期则留空 `""`）。
2. **一阶归属**：只在 `SHOCKS` 记录客观偏离（基准查不到就不写，绝不编造数字）；在 `NODE_ENTRIES` 只挂接到直接受影响的 1–2 个本批节点；没有合格一阶证据的节点老实留空。
3. **主导 / 博弈中 主线（`CLAIMS`）**：为本批有活跃变化的节点，输出截至 `2026-12-11` 的 1–2 条活跃预期主线（明确区分 `主导` 与 `博弈中`，写清最新锚与反证条件）。
4. **公开无订阅墙来源**：优先用官方机构、公司财报/公告、华尔街见闻、财联社、第一财经、东方财富、CNBC、Investing、Kiplinger、FXStreet 等，实际打开正文核对数字。

【输出格式】
先用不超过 200 字总结本批核心预期主线，然后严格输出以下三个代码块（每行一个合法 JSON 对象）：

```jsonl:SHOCKS
{"shock_id": "2026-xx-xx-slug", "date": "2026-xx-xx", "time_bjt": "2026-xx-xx HH:MM BJT", "kind": "数据发布|政策决议|官员表态|公司业绩或指引|地缘事件|市场事件", "title": "不超过20字标题", "event": "一句话客观事实", "baseline": {"type": "共识预测|市场隐含|此前指引|前日定价", "what": "被预期指标", "value": 数字或null, "unit": "单位", "as_of": "YYYY-MM-DD", "source": {"title": "标题", "publisher": "发布方", "url": "链接", "opened": true}}, "alt_baselines": [], "actual": {"what": "实际指标", "value": 数字或null, "unit": "单位"}, "deviation": {"direction": "高于预期|低于预期|符合预期|方向性偏离", "size": 数字或null, "unit": "单位"}, "gist": "无数值时一句话概括"}
```

```jsonl:NODE_ENTRIES
{"entry_id": "2026-xx-xx-节点名-01", "date": "2026-xx-xx", "node": "节点中文名", "node_type": "对象|关系", "shock_id": "2026-xx-xx-slug", "status": "偏离|保持", "holder": "预期持有者", "after_label": "不超过14字的之后预期标签", "after": {"what": "偏离之后的预期", "value": 数字或null, "unit": "单位", "as_of": "YYYY-MM-DD", "source": {"title": "标题", "publisher": "发布方", "url": "链接", "opened": true}}, "node_note": "一句话：这次冲击对该节点预期意味着什么", "gist": "可选概括"}
```

```jsonl:CLAIMS
{"claim_id": "节点名-主线短名", "as_of": "2026-12-11", "opened_date": "2026-xx-xx", "node": "节点中文名", "node_type": "对象|关系", "thesis": "一句话概括截至12-11该节点当前主导或博弈中的预期主线", "status": "主导|博弈中|边缘化", "key_anchor": "最新关键价格/概率/指引锚", "latest_shock_id": "对应shock_id", "falsifier": "后续什么数据或事件会推翻这条主线"}
```
"""


def main():
    macro = []
    for fn in ("nov03_dec02.json", "dec03_11.json"):
        p = WSCN_DIR / fn
        if p.exists():
            macro.extend(json.loads(p.read_text(encoding="utf-8")).get("macro", []))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for key, cfg in BATCHES.items():
        kws = cfg["kw_filter"]
        clues = []
        for m in macro:
            if m.get("importance", 0) < 2:
                continue
            t = (m.get("title") or "") + " " + (m.get("country") or "")
            if any(k.lower() in t.lower() for k in kws):
                vals = f"今值={m['actual']} 预期={m['forecast']} 前值={m['previous']} {m['unit']}".strip()
                clues.append(f"- {m['time_bjt']}｜{m['country']}｜{m['title']}｜{vals}")
        clues_txt = "\n".join(clues[:40]) or "（日历无直接命中，请联网核查本批重点公司与宏观事件）"
        nodes_txt = "\n".join(f"- `{n}`（{t}）" for n, t in cfg["nodes"])
        text = (
            TEMPLATE.replace("<<name>>", cfg["name"])
            .replace("<<window>>", cfg["window"])
            .replace("<<hints>>", cfg["hints"])
            .replace("<<clues>>", clues_txt)
            .replace("<<nodes>>", nodes_txt)
        )
        (OUT_DIR / f"{key}.md").write_text(text, encoding="utf-8")
        print(f"生成 {key}.md（日历线索 {len(clues[:40])} 条）")


if __name__ == "__main__":
    main()
