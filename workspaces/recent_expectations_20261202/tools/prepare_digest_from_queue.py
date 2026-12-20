"""Daily Digest 准备脚本：从 live_eval 的 evolution_queue.jsonl（只读）打包管线 A + 管线 B 提示词包。

特点：
  1. 严格只读访问 workspaces/live_eval_20261214/store/，绝不干扰正在运行的 24/7 守护进程；
  2. 将积压的 pipeline_a 事件（按日期分组、去重并保留完整正文/日历数值/URL）打包成 pipeline_a/prompt.md；
  3. 将积压的 pipeline_b 新 VIP 长文（对照 seen_articles.json 去重、正文 >=600 字）导出为独立 .md，
     并按 --batch-size 4 物理切分为 batch_01..batch_0N 提示词，便于 Hydrogen / Codex / Astra 同题盲测比对；
  4. 路径统一写相对 wt-recent 根目录的斜杠路径，Windows 与 WSL 均可无缝读取。

用法（在 wt-recent 根目录）：
  python workspaces/recent_expectations_20261202/tools/prepare_digest_from_queue.py --as-of 2026-12-16
"""
import argparse
import datetime
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[3]
RECENT = ROOT / "graph" / "50_recent"
CATALOG = ROOT / "graph" / "00_start" / "catalog_index.json"
JOBS = ROOT / "workspaces" / "recent_expectations_20261202" / "jobs"
LIVE_STORE = ROOT / "workspaces" / "live_eval_20261214" / "store"

NOISE_TITLE_RE = re.compile(
    r"^(?:12月\d+日)?(?:午间收评|午评|收评|早评|盘前必读|整点回顾|机构：|券商：|理财机构布局)"
)


def safe_name(s: str) -> str:
    return re.sub(r'[\\/:*?"<>|\s]+', "_", s).strip("_")[:48]


def iso_to_bjt_str(iso_s: str) -> str:
    if not iso_s:
        return ""
    s = iso_s.replace("T", " ")
    return s[:16] + " BJT"


PIPELINE_A_PROMPT = """你正在执行快图 v3 **管线 A（Daily Digest 滚动更新）**，本次覆盖日期范围：**<<date_range>>**（截止 `<<as_of>>`）。
请基于下方从实时系统 `evolution_queue.jsonl` 采集的一手高冲击事件包（已按日期分组并附原始正文与日历数值），完成**筛选、合并同类事件、一阶归属、预期偏离判定与主线跃迁**。

【开工前必读】
- 可按需只读查看 `graph/50_recent/nodes/<节点>.jsonl` 与 `graph/50_recent/claims/<节点>.jsonl` 核对已有基准，避免重复写入已入库事件或与已有口径冲突。
- **绝不修改 `graph/` 或 `store/` 下的任何文件**；所有产出只写入指定输出 Markdown 文件。

【一、宏观日历落地事件（共 <<n_macro>> 条）】
<<macro_events>>

【二、突发快讯一手事件（共 <<n_flash>> 条，已去重并剔除明显午评/券商晨报）】
<<flash_events>>

【当前活跃快层节点（优先匹配；也可使用 `graph/00_start/catalog_index.json` 中 305 个慢层节点的准确中文名；找不到合法节点但结构重要时只写进 SHOCKS 留作孤儿，绝不硬凑）】
<<active_nodes>>

【各节点现有活跃主线（截至 2026-12-13；请对照旧主线显式标出 action：强化/削弱/维持/转向/证伪/新立 与状态跃迁）】
<<existing_claims>>

【核心硬规则（严格遵守）】
1. **合并与去噪**：同一连续事件的密集快讯（如美联储某官员同日多条表态、霍尔木兹海峡多条油轮遇袭进展、同日同批发布的中国社融与人民币贷款数据）请合并为 1 条结构清晰的高信息密度 Shock，不要机械拆成碎片；明显无实质新信息的口水表态直接跳过。
2. **精确时间、数值基准与日期**：每条 Shock 的 `date` 必须填事件真实发生日期，`time_bjt` 填 `"YYYY-MM-DD HH:MM BJT"`；凡日历给出预期/前值或已有明确市场基准的，**务必完整填入 `baseline.value` 与 `actual.value`**（同单位，勿随意省略为 `null`）；确实查不到基准时才填 `null`，绝不编造数字。
3. **一阶归属与主线覆盖**：每条 Shock 全局只写 1 条，只挂接直接击中的 1–2 个一阶慢层节点（跨节点二阶传导由渲染器顺慢图自动投影，绝不重复写）；**凡当日事件对既有活跃节点主线造成实质强化、削弱、转向或催生新主线，务必在 `CLAIMS` 中显式更新（不要过度惜字漏更新）**。
4. **写作纯净禁令（零 GPT 味）**：
   - `gist`、`node_note`、`thesis` 只写**自然、直接、能上财经报纸的正面中文**（单句 ≤45 字，`thesis` ≤55 字）；
   - **严禁**在展示字段写入：① 防御性否定尾巴（`不能据此/尚不足以/不代表/不等于/不等同于/不能由此/不外推/不推定/须逐家/仍待验证/需持续观察`）；② 过程审计语（`已打开/所开研报/不挂接/留空/未将…写成/不声称/本文/本批`）；③ 裸 `http(s)://` 链接（URL 只放 `source.url`）；④ `thesis` 开头冗余的 `主导：`/`博弈中：` 前缀。
   - 如需交代口径分歧、合并理由或跳过原因，**统一写在代码块之外的「核验手记」里**，绝不污染 JSONL 展示字段。

【输出格式】
先用不超过 250 字写本周期摘要与「核验手记」，然后严格输出三个代码块（每行一条合法单行 JSON）：

```jsonl:SHOCKS
{"shock_id": "YYYY-MM-DD-slug", "date": "YYYY-MM-DD", "time_bjt": "YYYY-MM-DD HH:MM BJT", "kind": "数据发布|政策决议|官员表态|公司业绩或指引|地缘事件|市场事件", "title": "不超过20字标题", "event": "一句话客观事实", "baseline": {"type": "共识预测|市场隐含|此前指引|前日定价", "what": "被预期指标", "value": null, "unit": "单位", "as_of": "YYYY-MM-DD", "source": {"title": "标题", "publisher": "华尔街见闻", "url": "链接", "opened": true}}, "alt_baselines": [], "actual": {"what": "实际指标", "value": null, "unit": "单位"}, "deviation": {"direction": "高于预期|低于预期|符合预期|方向性偏离", "size": null, "unit": "单位"}, "gist": "≤45字自然正面概括"}
```

```jsonl:NODE_ENTRIES
{"entry_id": "YYYY-MM-DD-节点名-01", "date": "YYYY-MM-DD", "node": "节点中文名", "node_type": "对象|关系", "shock_id": "YYYY-MM-DD-slug", "status": "偏离|保持", "holder": "预期持有者", "after_label": "不超过14字标签", "after": {"what": "偏离之后的预期", "value": null, "unit": "单位", "as_of": "YYYY-MM-DD", "source": {"title": "标题", "publisher": "华尔街见闻", "url": "链接", "opened": true}}, "node_note": "≤45字自然正面说明"}
```

```jsonl:CLAIMS
{"claim_id": "节点名-主线短名", "as_of": "YYYY-MM-DD", "opened_date": "YYYY-MM-DD", "node": "节点中文名", "node_type": "对象|关系", "action": "强化|削弱|维持|转向|证伪|新立", "prev_status": "旧状态或null", "status": "主导|博弈中|边缘化|已证伪", "thesis": "≤55字自然正面主线（不加状态前缀）", "key_anchor": "最新关键锚", "latest_shock_id": "对应shock_id", "falsifier": "反证条件"}
```
"""


PIPELINE_B_PROMPT = """你正在执行快图 v3 **管线 B（VIP 深度研报小批次精读，Batch <<batch_idx>>/<<batch_total>>）**，截止日期：`<<as_of>>`。
请逐篇精读下方本批 **<<n_full>>** 篇华尔街见闻 VIP 深度长文/会员早报（严控 4 篇/批防压缩丢失，有干货全留，没干货不硬凑），完成四槽位结构化提取。

【本批入选深度长文目录（路径相对 wt-recent 根目录，请逐篇完整阅读正文）】
<<article_list>>

【同期大师课短导语雷达（<600字，仅作背景参考）】
<<vip_radar>>

【你的四槽位产出（严格零 GPT 味、自然新闻语言）】
0. **连续记忆与防旧预期回流（必做）**：
   - 开工前先只读查看 `workspaces/recent_expectations_20261202/jobs/deep_read/analyst_memory.md`，以及目标节点既有的 `graph/50_recent/nodes/<节点>.jsonl` 与 `graph/50_recent/expectations/<节点>.jsonl`（可同时参考 `graph/00_start/catalog_index.json` 核对 305 个合法慢层中文节点名）。
   - 若节点已有更新日期的修订，旧研报数字不得覆写活跃卡；若新研报推翻旧活跃预期，须在 `EXPECTATIONS` 中显式更新对应 `exp_id` 或新增最新预期并在手记中注明需 `superseded` 的旧条。
   - **绝不修改 `graph/` 或 `store/` 下的任何文件**；所有产出只写入指定输出 Markdown 文件。
1. **快图非日历市场预期（`jsonl:EXPECTATIONS`，最优先）**：逐条抽取文中所有高价值非日历机构共识、市场隐含定价、情景阈值与催化窗口，严守忠实性铁律（不跨机构拼接区间端点、不把独立 OR 风险捆成 AND、不把模型假设写成成本线）与 4 形态边界：
   - 所有条目**必填 `source_date`（原文公开日期 YYYY-MM-DD）与独立 `source` 对象**（`article_id`, `title`, `author`, `publisher`, `url`）；`as_of` 填 `<<as_of>>`；
   - `共识与目标`（必填 `scope` + `metric` + `expected` + `holder` + `holder_type` 枚举：`机构/研究观点|公司指引/目标|市场报价隐含`，可选 `divergence`）；
   - `市场隐含`（必填 `metric` + `priced_in` + `holder` 写清是客观报价还是作者基于价格的解读）；
   - `情景阈值`（仅收快图 1–8 季度内带硬阈值或明确时限的 If-Then 规则；跨周期机理归 `SLOW_UPDATES`）；
   - `催化窗口`（**凡文中出现明确的外部离散硬日期——如央行议息日、财报日、听证会、法规/拨款到期大限、大额解禁日、待定价融资窗口——务必单独保留为 `催化窗口` 卡，不要只折进 `市场隐含` 而丢失日历窗口**；分析师推演的“拐点/最差季度”归 `共识与目标`）。
2. **快图深度主线校准（`jsonl:CLAIMS`）**：仅当节点定性主线发生新立/强化/削弱/转向时更新（不加“主导：”前缀，禁写防御尾巴与过程审计日记），可附 `watch_signals` 字符串数组记录连续型高频观测指标与当前读数。
3. **慢图存量节点正文补丁（`jsonl:SLOW_UPDATES`）**：凡文章对**已有**慢层节点补充了跨周期机理、估值框架、商业模式或先行指标，输出存量正文增量补丁。
4. **慢图拓扑演化提案（`jsonl:PROPOSALS`）**：仅当存量 305 个节点确实装不下时再提新建子概念/子机制（默认 `status: "pending_review"`, `gate: "human_approve"`）。
   - **命名审美红线**：概念、子概念与一级机制须凝练有代表性（理想 2–8 字），不把具体公司/产品或法案工具名硬缝进抽象主题名，不把双主题生拼成「A与B」；子机制可保留具象传导语境。
5. **写作纯净禁令（零 GPT 味）**：
   - 所有展示字段禁止出现防御性否定尾巴（`不能据此/尚不足以/不代表/不等于/不等同于/不能由此/不外推/不推定/须逐家/仍待验证/需持续观察`）、过程审计语（`已打开/所开研报/不挂接/留空/未将…写成/不声称`）与裸 URL。

【输出格式】
先用不超过 200 字列出本批长文最核心的 2–4 个市场洞见与核验手记，然后严格输出以下四个代码块（每行一条合法单行 JSON；无内容可留空）：

```jsonl:EXPECTATIONS
{"exp_id": "节点名-短名", "as_of": "<<as_of>>", "source_date": "YYYY-MM-DD", "node": "慢层准确中文节点名", "node_type": "对象|关系", "type": "共识与目标|市场隐含|情景阈值|催化窗口", "scope": "仅共识与目标必填：对象+口径", "metric": "指标或议题名", "horizon": "时间窗口", "expected": "共识与目标值", "holder_type": "机构/研究观点|公司指引/目标|市场报价隐含", "holder": "机构或作者名", "divergence": "可选机构分歧", "priced_in": "仅市场隐含必填", "market_venue": "美股|债市|CDS|现货|一级融资|A股|商品|外汇", "condition": "仅情景阈值必填", "expected_impact": "仅情景阈值必填", "window_date": "仅催化窗口必填", "event_desc": "仅催化窗口必填", "key_focus": "仅催化窗口必填", "status": "活跃|已上修|已下修|已兑现|已失效", "source": {"article_id": "文章ID", "title": "文章标题", "author": "作者", "publisher": "华尔街见闻VIP", "url": "链接"}}
```

```jsonl:CLAIMS
{"claim_id": "节点名-主线短名", "as_of": "<<as_of>>", "opened_date": "<<as_of>>", "node": "慢层准确中文节点名", "node_type": "对象|关系", "action": "强化|削弱|维持|转向|新立", "prev_status": "旧状态或null", "status": "主导|博弈中|边缘化", "thesis": "≤55字自然正面主线", "key_anchor": "最新关键锚", "latest_shock_id": "", "falsifier": "反证条件", "watch_signals": ["连续型高频指标+当前读数"]}
```

```jsonl:SLOW_UPDATES
{"update_id": "<<as_of>>-节点名-slug", "target_node": "已有慢层准确中文节点名", "node_type": "对象|关系", "section_hint": "建议补充位置", "patch_summary": "一句话概括要沉淀的跨周期机制或框架", "source_articles": ["文章id与标题"]}
```

```jsonl:PROPOSALS
{"proposal_id": "<<as_of>>-deep-slug", "action": "add_sub_concept|add_sub_mechanism|revise_mechanism_note", "gate": "human_approve", "status": "pending_review", "importance": "高|中", "target_name": "建议节点或机制中文名", "parent_name": "挂接父节点名", "reason": "一句话说明文章揭示的新逻辑或机制钝化", "source_articles": ["文章id与标题"]}
```
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--as-of", default="2026-12-16", help="截止日期 YYYY-MM-DD")
    ap.add_argument("--tag", default="", help="输出目录名（默认 digest_YYYYMMDD）")
    ap.add_argument("--batch-size", type=int, default=4, help="管线 B 物理切分批次大小（默认 4）")
    ap.add_argument("--min-chars", type=int, default=600, help="管线 B 长文最小正文字数")
    args = ap.parse_args()

    tag = args.tag or f"digest_{args.as_of.replace('-', '')}"
    out_root = JOBS / tag
    pa_dir = out_root / "pipeline_a"
    pb_dir = out_root / "pipeline_b"
    pb_art_dir = pb_dir / "articles"
    pb_batch_dir = pb_dir / "batches"
    for d in (pa_dir, pb_art_dir, pb_batch_dir, out_root / "out_hydrogen", out_root / "out_astra"):
        d.mkdir(parents=True, exist_ok=True)

    # 1. 只读加载 evolution_queue、corpus_stream、seen_articles、seen_digest_events
    eq_path = LIVE_STORE / "evolution_queue.jsonl"
    cs_path = LIVE_STORE / "corpus_stream.jsonl"
    ev_dir = LIVE_STORE / "events"
    seen_path = JOBS / "wscn" / "seen_articles.json"
    seen_ev_path = JOBS / "wscn" / "seen_digest_events.json"

    seen_ids = set(str(x) for x in json.loads(seen_path.read_text(encoding="utf-8"))) if seen_path.exists() else set()
    seen_ev_ids = set(str(x) for x in json.loads(seen_ev_path.read_text(encoding="utf-8"))) if seen_ev_path.exists() else set()
    eq_items = [json.loads(l) for l in eq_path.read_text(encoding="utf-8").splitlines() if l.strip()]

    cs_by_id = {}
    if cs_path.exists():
        for l in cs_path.read_text(encoding="utf-8").splitlines():
            if l.strip():
                o = json.loads(l)
                cs_by_id[o.get("doc_id")] = o

    # 2. 打包管线 A（按 seen_digest_events.json 增量去重，不重复消费往日已消化事件）
    pa_pending = [x for x in eq_items if x.get("route") == "pipeline_a" and x.get("status") == "pending"]
    macro_lines, flash_lines = [], []
    seen_pa_keys = set()
    dropped_pa = []
    skipped_seen_pa = []
    included_pa_ids = []
    dates_seen = set()

    for x in sorted(pa_pending, key=lambda r: r.get("published_at") or r.get("enqueued_at") or ""):
        ev_id = str(x.get("event_id") or "")
        if ev_id and ev_id in seen_ev_ids:
            skipped_seen_pa.append(ev_id)
            continue
        ev_file = ev_dir / f"{ev_id}.json"
        ev = json.loads(ev_file.read_text(encoding="utf-8")) if ev_file.exists() else x
        title = (ev.get("title") or "").strip()
        pub = ev.get("published_at") or x.get("published_at") or ""
        day = pub[:10]
        if day:
            dates_seen.add(day)
        if NOISE_TITLE_RE.search(title):
            dropped_pa.append((ev_id, title, "noise_title"))
            if ev_id:
                included_pa_ids.append(ev_id)
            continue
        dedup_key = (day, re.sub(r"\s+", "", title))
        if dedup_key in seen_pa_keys:
            dropped_pa.append((ev_id, title, "duplicate_title"))
            if ev_id:
                included_pa_ids.append(ev_id)
            continue
        seen_pa_keys.add(dedup_key)
        if ev_id:
            included_pa_ids.append(ev_id)

        bjt = iso_to_bjt_str(pub)
        body = (ev.get("body") or "").strip().replace("\n", " ")
        url = ev.get("url") or ""
        cands = "、".join(ev.get("candidate_nodes") or [])
        sk = ev.get("source_kind") or ""
        if sk == "macro_calendar" or ev.get("calendar_meta"):
            cm = ev.get("calendar_meta") or {}
            line = (
                f"- `{bjt}`｜**{title}**｜{body}"
                + (f"｜候选节点：`{cands}`" if cands else "")
                + (f"｜URL: {url}" if url else "")
            )
            macro_lines.append(line)
        else:
            snippet = body[:360] + ("…" if len(body) > 360 else "")
            line = (
                f"- `{bjt}`｜**{title}**｜{snippet}"
                + (f"｜候选节点：`{cands}`" if cands else "")
                + (f"｜URL: {url}" if url else "")
            )
            flash_lines.append(line)

    active_nodes = sorted(p.stem.replace("／", "/") for p in (RECENT / "nodes").glob("*.jsonl"))
    claim_lines = []
    for cp in sorted((RECENT / "claims").glob("*.jsonl")):
        rows = [json.loads(l) for l in cp.read_text(encoding="utf-8").splitlines() if l.strip()]
        latest = {}
        for c in rows:
            if (c.get("as_of") or "") <= args.as_of:
                latest[c["claim_id"]] = c
        for c in latest.values():
            claim_lines.append(f"- [{c.get('status')}] {c.get('claim_id')}（{c.get('node')}）：{c.get('thesis')}")

    date_range = f"{min(dates_seen)} ~ {max(dates_seen)}" if dates_seen else args.as_of
    pa_prompt_text = (
        PIPELINE_A_PROMPT.replace("<<date_range>>", date_range)
        .replace("<<as_of>>", args.as_of)
        .replace("<<n_macro>>", str(len(macro_lines)))
        .replace("<<macro_events>>", "\n".join(macro_lines) or "（无）")
        .replace("<<n_flash>>", str(len(flash_lines)))
        .replace("<<flash_events>>", "\n".join(flash_lines) or "（无）")
        .replace("<<active_nodes>>", "、".join(active_nodes))
        .replace("<<existing_claims>>", "\n".join(claim_lines[:160]) or "（暂无）")
    )
    (pa_dir / "prompt.md").write_text(pa_prompt_text, encoding="utf-8")
    (pa_dir / "manifest.json").write_text(
        json.dumps(
            {
                "as_of": args.as_of,
                "date_range": date_range,
                "total_pending": len(pa_pending),
                "skipped_already_digested": len(skipped_seen_pa),
                "macro_kept": len(macro_lines),
                "flash_kept": len(flash_lines),
                "included_event_ids": included_pa_ids,
                "dropped": dropped_pa,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    # 3. 打包管线 B
    pb_pending = [x for x in eq_items if x.get("route") == "pipeline_b" and x.get("status") == "pending"]
    selected, radar, skipped_seen = [], [], []
    seen_pb_ids = set()
    for x in sorted(pb_pending, key=lambda r: r.get("published_at") or ""):
        aid = str(x.get("source_id") or "")
        if not aid or aid in seen_pb_ids:
            continue
        seen_pb_ids.add(aid)
        if aid in seen_ids:
            skipped_seen.append(aid)
            continue
        doc = cs_by_id.get(x.get("doc_id")) or {}
        body = (doc.get("body_text") or "").strip()
        rec = {
            "id": aid,
            "doc_id": x.get("doc_id") or "",
            "title": (x.get("title") or doc.get("title") or "").strip(),
            "author": (x.get("author") or doc.get("author") or "").strip(),
            "published_at": x.get("published_at") or doc.get("published_at") or "",
            "url": x.get("url") or doc.get("url") or "",
            "candidate_nodes": x.get("candidate_nodes") or [],
            "body": body,
            "body_chars": len(body),
        }
        if len(body) >= args.min_chars:
            selected.append(rec)
        else:
            radar.append(rec)

    # 按主题相似度简单排序（先宏观/外汇/债/早报，再AI/算力/科技，再原油/商品，再中国地产/消费/其他），让同批更聚焦
    def theme_bucket(rec):
        t = rec["title"]
        if any(k in t for k in ("加息", "美联储", "美元", "美债", "美国楼市", "7%利率")):
            return (1, rec["published_at"])
        if any(k in t for k in ("甲骨文", "OpenAI", "HBM", "PCB", "算力", "AI硬件")):
            return (2, rec["published_at"])
        if any(k in t for k in ("油价", "原油", "会员早报")):
            return (3, rec["published_at"])
        if any(k in t for k in ("机器人", "散热", "脑机接口", "大师课")):
            return (4, rec["published_at"])
        return (5, rec["published_at"])

    selected.sort(key=theme_bucket)

    # 写出独立文章 md
    for rec in selected:
        fn = f"{rec['id']}_{safe_name(rec['title'])}.md"
        fp = pb_art_dir / fn
        rel_fp = fp.relative_to(ROOT).as_posix()
        rec["rel_path"] = rel_fp
        fp.write_text(
            f"# {rec['title']}\n\n"
            f"- ID: `{rec['id']}`｜发布时间: `{iso_to_bjt_str(rec['published_at'])}`｜作者: `{rec['author'] or '未知'}`｜字数: {rec['body_chars']}\n"
            f"- 链接: {rec['url']}\n"
            f"- 候选节点: `{', '.join(rec['candidate_nodes'])}`\n\n"
            f"{rec['body']}\n",
            encoding="utf-8",
        )

    radar_lines = [
        f"- `{r['published_at'][:10]}` **{r['title']}**（ID `{r['id']}`，{r['body_chars']}字）"
        for r in radar
    ]
    radar_text = "\n".join(radar_lines) or "（无）"

    batches = [selected[i : i + args.batch_size] for i in range(0, len(selected), args.batch_size)]
    batch_metas = []
    for idx, b in enumerate(batches, 1):
        art_lines = [
            f"- `[VIP]` `{r['published_at'][:16].replace('T', ' ')}` **{r['title']}**（ID `{r['id']}`，作者 `{r['author'] or '未知'}`，{r['body_chars']}字）-> `{r['rel_path']}`"
            for r in b
        ]
        b_json = pb_batch_dir / f"batch_{idx:02d}.json"
        b_prompt = pb_batch_dir / f"batch_{idx:02d}_prompt.md"
        meta = {
            "batch_index": idx,
            "batch_total": len(batches),
            "as_of": args.as_of,
            "article_ids": [r["id"] for r in b],
            "articles": [
                {
                    "id": r["id"],
                    "title": r["title"],
                    "author": r["author"],
                    "published_at": r["published_at"],
                    "url": r["url"],
                    "rel_path": r["rel_path"],
                    "body_chars": r["body_chars"],
                }
                for r in b
            ],
        }
        b_json.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        b_prompt.write_text(
            PIPELINE_B_PROMPT.replace("<<batch_idx>>", str(idx))
            .replace("<<batch_total>>", str(len(batches)))
            .replace("<<as_of>>", args.as_of)
            .replace("<<n_full>>", str(len(b)))
            .replace("<<article_list>>", "\n".join(art_lines))
            .replace("<<vip_radar>>", radar_text),
            encoding="utf-8",
        )
        batch_metas.append(meta)

    (pb_dir / "manifest.json").write_text(
        json.dumps(
            {
                "as_of": args.as_of,
                "total_pending": len(pb_pending),
                "skipped_already_seen": len(skipped_seen),
                "selected_full_articles": len(selected),
                "short_radar": len(radar),
                "batch_size": args.batch_size,
                "batches": [
                    {"batch": m["batch_index"], "ids": m["article_ids"], "titles": [a["title"] for a in m["articles"]]}
                    for m in batch_metas
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"Daily Digest 准备完成 -> {out_root.relative_to(ROOT).as_posix()}")
    print(f"  管线 A ({date_range}): 保留日历 {len(macro_lines)} 条 + 快讯 {len(flash_lines)} 条（过滤 {len(dropped_pa)} 条噪音/重复）")
    print(f"  管线 B (新VIP): 跳过已读 {len(skipped_seen)} 篇，保留长文 {len(selected)} 篇（切成 {len(batches)} 批，每批 <= {args.batch_size} 篇），短导语雷达 {len(radar)} 篇")
    for m in batch_metas:
        print(f"    batch_{m['batch_index']:02d}: " + " | ".join(a["title"][:24] for a in m["articles"]))


if __name__ == "__main__":
    main()
