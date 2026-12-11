"""生成 Wave 2（时间维度回溯：2026-11-03 → 2026-12-02）的 3 个并行 Codex 补全提示词，
把 Batch 1–6 新扩节点的历史深度统一补满到完整 38 天（11-03 → 12-11）。

用法（在 wt-recent 根目录）：
  python3 workspaces/recent_expectations_20261202/tools/prepare_backfill_nov.py
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[3]
WSCN = ROOT / "workspaces" / "recent_expectations_20261202" / "jobs" / "wscn" / "nov03_dec02.json"
OUT_DIR = ROOT / "workspaces" / "recent_expectations_20261202/jobs/batch_v3"

BACKFILLS = {
    "backfill1_nov_us_fx_cb": {
        "name": "回溯 Batch A（11-03→12-02）：美欧日央行、通胀、美债与外汇",
        "countries": {"美国", "欧元区", "德国", "英国", "日本"},
        "nodes": [
            ("美联储与FOMC", "对象"),
            ("美国国债", "对象"),
            ("美元", "对象"),
            ("美元指数DXY与广义美元指数", "对象"),
            ("欧洲央行与欧元区成员国", "对象"),
            ("欧元与欧元体系", "对象"),
            ("欧元区通胀与工业景气", "对象"),
            ("日元", "对象"),
        ],
        "hints": "补齐 2026-11-03 到 2026-12-02 的历史冲击（注意：11-03/12-01 JOLTS、11-06 10月非农、11-10 10月CPI、11-25 10月核心PCE 已入库，不要重复写这4条！重点补：11-18 FOMC纪要、11月美债10Y/30Y/TIPS拍卖、11月美国Q3 GDP修正与零售/PPI、欧元区11月CPI初值与PMI、英国央行11月决议、日本11月CPI与汇市干预预期变化）。只输出 SHOCKS 和 NODE_ENTRIES，CLAIMS 可留空（保留12-11最新主线）。",
    },
    "backfill2_nov_china_commod": {
        "name": "回溯 Batch B（11-03→12-02）：中国宏观/A港股、黄金与铜",
        "countries": {"中国"},
        "kw_extra": ["黄金", "铜", "WGC", "央行购金"],
        "nodes": [
            ("中国人民银行", "对象"),
            ("中国物价与外贸基本面", "对象"),
            ("A股市场", "对象"),
            ("港股市场", "对象"),
            ("黄金", "对象"),
            ("央行购金与黄金需求结构", "关系"),
            ("铜与工业金属", "对象"),
        ],
        "hints": "补齐 2026-11-03 到 2026-12-02 的历史冲击（11-20 LPR维持已入库，不要重复写）：重点补中国10月进出口、10月CPI/PPI、10月社融/金融数据、10月工业增加值/社零/70城房价、11-30中国11月官方PMI、中国央行10月黄金储备数据、WGC 11月发布的黄金ETF流向报告、铜矿/LME铜11月重大供需偏离。CLAIMS 留空即可。",
    },
    "backfill3_nov_ai_equity_crypto": {
        "name": "回溯 Batch C（11-03→12-02）：AI芯片/信用、美股大盘与稳定币",
        "countries": set(),
        "kw_extra": ["英伟达", "博通", "美股", "标普", "纳斯达克", "半导体", "稳定币", "ETF", "CoreWeave", "数据中心"],
        "nodes": [
            ("GPU与AI加速器", "对象"),
            ("定制AI芯片与ASIC", "对象"),
            ("数据中心", "对象"),
            ("AI相关企业CDS", "对象"),
            ("标普500与等权指数", "对象"),
            ("纳斯达克100指数", "对象"),
            ("费城半导体指数SOX", "对象"),
            ("稳定币", "对象"),
        ],
        "hints": "补齐 2026-11-03 到 2026-12-02 的历史冲击（11-10 CoreWeave财报、11-12/23 黄仁勋辞任复任、11-17 英伟达Q3财报、11-24 Dell财报已入库，不要重复写）：重点补11月期间AI相关企业CDS（如甲骨文/CoreWeave 11月下旬CDS飙升）、数据中心融资/电力审批冲击、11月美股大盘/纳指/SOX自身显著回调或风格切换事件、11月稳定币立法/发行规模重要偏离。CLAIMS 留空即可。",
    },
}

TEMPLATE = """调研任务：时间维度历史回溯「<<name>>」，补齐 **2026-11-03 到 2026-12-02** 之间真正偏离市场预期的客观冲击事件，并按一阶归属写入本批慢层节点。现在是 2026-12-11，这些都已发生，请结合下方华尔街见闻历史日历线索联网核实原文数字。

【本批回溯重点（严禁重复已入库条目）】
<<hints>>

【华尔街见闻 11-03→12-02 历史日历参考线索（精确北京时间）】
<<clues>>

【本批允许写入的慢层节点（必须逐字匹配中文名与类型）】
<<nodes>>

【规则】
1. 每条冲击填 `time_bjt`（`"YYYY-MM-DD HH:MM BJT"`）；基准查不到就不写，绝不编造；基准与实际单位统一。
2. 严格一阶归属，只用无订阅墙公开来源并实际打开核对。
3. 本次只做历史回溯，不需要重写 12-11 的 `CLAIMS`（`jsonl:CLAIMS` 留空即可）。

【输出格式】
先用不超过 150 字概括本批 11 月核心事件，然后严格输出以下代码块：

```jsonl:SHOCKS
{"shock_id": "2026-11-xx-slug", "date": "2026-11-xx", "time_bjt": "2026-11-xx HH:MM BJT", "kind": "数据发布|政策决议|官员表态|公司业绩或指引|地缘事件|市场事件", "title": "不超过20字标题", "event": "一句话客观事实", "baseline": {"type": "共识预测|市场隐含|此前指引|前日定价", "what": "被预期指标", "value": 数字或null, "unit": "单位", "as_of": "YYYY-MM-DD", "source": {"title": "标题", "publisher": "发布方", "url": "链接", "opened": true}}, "alt_baselines": [], "actual": {"what": "实际指标", "value": 数字或null, "unit": "单位"}, "deviation": {"direction": "高于预期|低于预期|符合预期|方向性偏离", "size": 数字或null, "unit": "单位"}, "gist": "无数值时一句话概括"}
```

```jsonl:NODE_ENTRIES
{"entry_id": "2026-11-xx-节点名-01", "date": "2026-11-xx", "node": "节点中文名", "node_type": "对象|关系", "shock_id": "2026-11-xx-slug", "status": "偏离|保持", "holder": "预期持有者", "after_label": "不超过14字标签", "after": {"what": "偏离之后的预期", "value": 数字或null, "unit": "单位", "as_of": "YYYY-MM-DD", "source": {"title": "标题", "publisher": "发布方", "url": "链接", "opened": true}}, "node_note": "一句话：这次冲击对该节点预期意味着什么", "gist": "可选概括"}
```

```jsonl:CLAIMS
```
"""


def main():
    macro = json.loads(WSCN.read_text(encoding="utf-8")).get("macro", [])
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for key, cfg in BACKFILLS.items():
        ctys = cfg.get("countries") or set()
        kws = cfg.get("kw_extra") or []
        clues = []
        for m in macro:
            if m.get("importance", 0) < 3 and not (m.get("importance", 0) >= 2 and m.get("forecast")):
                continue
            hit = (m["country"] in ctys) or (kws and any(k.lower() in (m.get("title") or "").lower() for k in kws))
            if hit:
                vals = f"今值={m['actual']} 预期={m['forecast']} 前值={m['previous']} {m['unit']}".strip()
                clues.append(f"- {m['time_bjt']}｜{m['country']}｜{m['title']}｜{vals}")
        clues_txt = "\n".join(clues[:45]) or "（请直接联网核查本批 11-03→12-02 重大事件）"
        nodes_txt = "\n".join(f"- `{n}`（{t}）" for n, t in cfg["nodes"])
        text = (
            TEMPLATE.replace("<<name>>", cfg["name"])
            .replace("<<hints>>", cfg["hints"])
            .replace("<<clues>>", clues_txt)
            .replace("<<nodes>>", nodes_txt)
        )
        (OUT_DIR / f"{key}.md").write_text(text, encoding="utf-8")
        print(f"生成 {key}.md（历史日历线索 {len(clues[:45])} 条）")


if __name__ == "__main__":
    main()
