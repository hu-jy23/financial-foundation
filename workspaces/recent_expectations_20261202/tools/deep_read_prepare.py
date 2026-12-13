"""管线 B｜慢图与深度主线深读准备脚本（延续 Step 2 华尔街见闻深度文章路线）。

功能：
  1. 调用 fetch_wscn.py 拉取 7 频道去重资讯（免费全文 + 若配置本地 .wscn_cookie 则同步拉已购 VIP 全文；无 cookie 时记 VIP 标题作选题雷达）。
  2. 过滤掉“隔夜复盘/早报/晚报/纯点位播报”类水文，不设固定篇数上限——凡正文充实、含逻辑/机制/研报解读的“好的全留”。
  3. 与已读记录 jobs/wscn/seen_articles.json 去重，将入选长文落盘到 jobs/deep_read/<date>/articles/ 并生成 Hydrogen 深读提示词（用于：① 校准快图主线与市场分歧；② 产出慢图演化提案 proposals/）。

用法（在 wt-recent 根目录）：
  python3 workspaces/recent_expectations_20261202/tools/deep_read_prepare.py --date 2026-12-12
"""
import argparse
import datetime
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
TOOLS = pathlib.Path(__file__).resolve().parent
RECENT = ROOT / "graph" / "50_recent"
JOBS = ROOT / "workspaces" / "recent_expectations_20261202" / "jobs"

# 典型复盘水文 / 每日大盘行情汇总 / 会员早报 / 广告标题特征（直接过滤，避免与管线 A 重复）
FLUFF_TITLE_RE = re.compile(
    r"^(?:华尔街见闻早餐|见闻早餐|早盘|午盘|收盘|收评|盘前必读|隔夜市场|美股收|欧股收|港股收|A股收|A股三大股指|创业板.{0,8}(?:反弹|收涨|收跌)|一周前瞻|今日焦点)"
    r"|早餐FM|见闻历|会员早报|会员专享活动|福利放送|【大师课·实战课】"
    r"|(?:纳指反弹|美股指重挫|A股三大股指).{0,40}(?:中概|恒指|恒科指|金银|航空股)"
)

DEEP_PROMPT = """你是 Hydrogen 深度研读员（延续 Step 2 慢图建图与快图主线校准职责）。
请阅读下方「管线 B」从华尔街见闻精选去重后的深度长文（已剔除水文，不设固定产出数量——有干货全留，没干货不硬凑），完成两件事：

【本批入选深度长文目录（请逐篇阅读正文，共 <<n_full>> 篇）】
<<article_list>>

【同期 VIP 选题雷达（未解锁正文，仅作热点提示；如有高度重要议题可另搜公开一手源核实）】
<<vip_radar>>

【你的四槽位产出（严格零 GPT 味、自然新闻语言；单批精读严控 3–5 篇防压缩丢失）】
0. **连续记忆与防旧预期回流**：开工前先读 `workspaces/recent_expectations_20261202/jobs/deep_read/analyst_memory.md`，并核对目标节点既有的 `graph/50_recent/nodes/<节点>.jsonl` 与 `expectations/<节点>.jsonl`——若节点已有更新日期的修订，旧研报数字不得覆写活跃卡！
1. **快图非日历市场预期（`jsonl:EXPECTATIONS`，最优先）**：逐条抽取文中所有非日历机构共识、市场隐含定价、情景阈值与催化窗口，严守忠实性铁律（不跨机构拼接区间端点、不把独立 OR 风险捆成 AND、不把模型假设写成成本线）与 4 形态边界：
   - 所有条目**必填 `source_date`（原文/判断公开日期 YYYY-MM-DD）与独立 `source` 对象**（`article_id`, `title`, `author`, `url`）；
   - `共识与目标`（必填 `scope` + `metric` + `expected` + `holder` + `holder_type` 枚举：`机构/研究观点|公司指引/目标|市场报价隐含`，可选 `divergence`）；
   - `市场隐含`（必填 `metric` + `priced_in` + `holder` 写清是客观报价还是作者基于价格的解读）；
   - `情景阈值`（仅收快图 1–8 季度内带硬阈值或明确时限的 If-Then 规则；跨周期机理归 `SLOW_UPDATES`）；
   - `催化窗口`（仅收外部离散硬窗口：财报日/听证会/法规大限/待定价大额融资；分析师推演的“拐点/最差季度”归 `共识与目标`）。
2. **快图深度主线校准（`jsonl:CLAIMS`）**：仅当节点定性主线发生新立/强化/削弱/转向时更新（不加“主导：”前缀，禁写防御尾巴与过程审计日记），可附 `watch_signals` 字符串数组记录连续型高频观测指标与当前读数。
3. **慢图存量节点正文补丁（`jsonl:SLOW_UPDATES`）**：凡文章对**已有**慢层节点补充了跨周期机理、估值框架、商业模式或先行指标，输出存量正文增量补丁（审阅后合入慢层 `.md`）。
4. **慢图拓扑演化提案（`jsonl:PROPOSALS`）**：仅当存量节点确实装不下时再提新建子概念/子机制（默认 `status: "pending_review"`, `gate: "human_approve"`）。
   - **命名审美红线**：概念、子概念与一级机制须凝练有代表性（理想 2–8 字），不把具体公司/产品或法案工具名硬缝进抽象主题名（如用「国产算力」而非「华为与昇腾国产算力」），不把双主题生拼成「A与B」（如用「后量子加密」「网络安全」分立）；子机制可保留具象传导语境。

【输出格式】
先用不超过 200 字列出本批长文最核心的 2–4 个市场洞见，然后输出以下四个代码块（无内容可留空）：

```jsonl:EXPECTATIONS
{"exp_id": "节点名-短名", "as_of": "<<date>>", "source_date": "原文公开日YYYY-MM-DD", "node": "慢层准确中文节点名", "node_type": "对象|关系", "type": "共识与目标|市场隐含|情景阈值|催化窗口", "scope": "仅共识与目标必填：对象+口径", "metric": "指标或议题名", "horizon": "时间窗口", "expected": "共识与目标值", "holder_type": "机构/研究观点|公司指引/目标|市场报价隐含", "holder": "机构或作者名", "divergence": "可选机构分歧", "priced_in": "仅市场隐含必填", "market_venue": "美股|债市|CDS|现货|一级融资", "condition": "仅情景阈值必填", "expected_impact": "仅情景阈值必填", "window_date": "仅催化窗口必填", "event_desc": "仅催化窗口必填", "key_focus": "仅催化窗口必填", "status": "活跃|已上修|已下修|已兑现|已失效", "source": {"article_id": "文章ID", "title": "文章标题", "author": "作者", "publisher": "华尔街见闻VIP", "url": "链接"}}
```

```jsonl:CLAIMS
{"claim_id": "节点名-主线短名", "as_of": "<<date>>", "opened_date": "<<date>>", "node": "慢层准确中文节点名", "node_type": "对象|关系", "action": "强化|削弱|维持|转向|新立", "prev_status": "旧状态或null", "status": "主导|博弈中|边缘化", "thesis": "≤55字自然正面主线", "key_anchor": "最新关键锚", "latest_shock_id": "", "falsifier": "反证条件", "watch_signals": ["连续型高频指标+当前读数"]}
```

```jsonl:SLOW_UPDATES
{"update_id": "<<date>>-节点名-slug", "target_node": "已有慢层准确中文节点名", "node_type": "对象|关系", "section_hint": "建议补充位置", "patch_summary": "一句话概括要沉淀的跨周期机制或框架", "source_articles": ["文章id与标题"]}
```

```jsonl:PROPOSALS
{"proposal_id": "<<date>>-deep-slug", "action": "add_sub_concept|add_sub_mechanism|revise_mechanism_note", "gate": "human_approve", "status": "pending_review", "importance": "高|中", "target_name": "建议节点或机制中文名", "parent_name": "挂接父节点名", "reason": "一句话说明文章揭示的新逻辑或机制钝化", "source_articles": ["文章id与标题"]}
```
"""


def safe_name(s):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", s).strip("_")[:48]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--min-chars", type=int, default=600, help="保留深度长文的最小正文字数")
    ap.add_argument("--article-limit", type=int, default=35, help="每个频道抓取条数（默认 35，可覆盖 VIP 深度栏）")
    ap.add_argument("--vip-pages", type=int, default=3, help="专属 VIP 流抓取页数（每页 20 篇，默认 3 页≈60篇）")
    ap.add_argument("--batch-size", type=int, default=4, help="自动物理切分批次大小（默认 4 篇/批，严控 3–5 篇）")
    ap.add_argument("--ignore-seen", action="store_true", help="忽略历史已读记录（用于首次试跑）")
    a = ap.parse_args()

    raw_out = JOBS / "wscn" / f"articles_{a.date}.json"
    cmd = [
        sys.executable,
        str(TOOLS / "fetch_wscn.py"),
        "--start", a.date,
        "--end", a.date,
        "--with-articles",
        "--with-vip",
        "--article-limit", str(a.article_limit),
        "--vip-pages", str(a.vip_pages),
        "--out", str(raw_out),
    ]
    r = subprocess.run(cmd, cwd=str(ROOT))
    if r.returncode != 0:
        sys.exit(r.returncode)

    data = json.loads(raw_out.read_text(encoding="utf-8"))
    seen_path = JOBS / "wscn" / "seen_articles.json"
    seen_ids = set(json.loads(seen_path.read_text(encoding="utf-8"))) if (seen_path.exists() and not a.ignore_seen) else set()

    # 合并 7 频道文章流与专属 VIP 流，按 id 去重（VIP 优先保留已解锁全文版本）
    merged = {}
    for art in (data.get("articles") or []) + (data.get("vip_articles") or []):
        aid = str(art["id"])
        if aid not in merged or (art.get("full_readable") and not merged[aid].get("full_readable")):
            merged[aid] = art
    all_arts = sorted(merged.values(), key=lambda x: x.get("time_bjt") or "", reverse=True)

    selected, vip_radar, dropped = [], [], []
    for art in all_arts:
        aid = str(art["id"])
        title = art.get("title") or ""
        if aid in seen_ids:
            continue
        if FLUFF_TITLE_RE.search(title):
            dropped.append((aid, title, "复盘/活动水文"))
            continue
        if art.get("full_readable"):
            if (art.get("body_chars") or 0) < a.min_chars:
                dropped.append((aid, title, f"正文偏短({art.get('body_chars')}字)"))
                continue
            selected.append(art)
        elif art.get("is_vip"):
            vip_radar.append(art)
        else:
            dropped.append((aid, title, "无可读正文"))

    out_dir = JOBS / "deep_read" / a.date
    art_dir = out_dir / "articles"
    art_dir.mkdir(parents=True, exist_ok=True)

    art_lines = []
    for art in selected:
        fn = f"{art['id']}_{safe_name(art['title'])}.md"
        fp = art_dir / fn
        vip_tag = "[VIP]" if art.get("is_vip") else "[免费]"
        fp.write_text(
            f"# {art['title']}\n\n"
            f"- ID: `{art['id']}`｜时间: `{art['time_bjt']}`｜类型: {vip_tag}｜频道: `{', '.join(art['channels'])}`｜字数: {art['body_chars']}\n"
            f"- 链接: {art['uri']}\n\n"
            f"{art['body']}\n",
            encoding="utf-8",
        )
        art_lines.append(f"- {vip_tag} `{art['time_bjt'][5:16]}` **{art['title']}**（{art['body_chars']}字，`{', '.join(art['channels'])}`）-> `{fp}`")

    vip_lines = [
        f"- [VIP标题] `{v['time_bjt'][5:16]}` **{v['title']}**（`{', '.join(v['channels'])}`）｜导语：{(v.get('summary') or '')[:80]}"
        for v in vip_radar
    ]

    prompt_path = out_dir / "prompt.md"
    prompt_path.write_text(
        DEEP_PROMPT.replace("<<date>>", a.date)
        .replace("<<n_full>>", str(len(selected)))
        .replace("<<article_list>>", "\n".join(art_lines) or "（本轮无新增深度全文）")
        .replace("<<vip_radar>>", "\n".join(vip_lines) or "（无未解锁 VIP 标题）"),
        encoding="utf-8",
    )

    # 工程化物理切分 3–5 篇/批，配合 commit_deep_read.py --batch-file 安全逐批提交
    batch_dir = out_dir / "batches"
    batch_dir.mkdir(parents=True, exist_ok=True)
    bsz = max(1, a.batch_size)
    batch_files = []
    for bi in range(0, len(selected), bsz):
        chunk = selected[bi:bi + bsz]
        chunk_lines = art_lines[bi:bi + bsz]
        bnum = bi // bsz + 1
        bf = batch_dir / f"batch_{bnum:02d}.json"
        bf.write_text(json.dumps({"date": a.date, "batch": bnum, "articles": [{"id": x["id"], "time_bjt": x["time_bjt"], "title": x["title"], "body_chars": x["body_chars"]} for x in chunk]}, ensure_ascii=False, indent=1), encoding="utf-8")
        bp = batch_dir / f"batch_{bnum:02d}_prompt.md"
        bp.write_text(
            DEEP_PROMPT.replace("<<date>>", a.date)
            .replace("<<n_full>>", str(len(chunk)))
            .replace("<<article_list>>", "\n".join(chunk_lines))
            .replace("<<vip_radar>>", "\n".join(vip_lines) if bnum == 1 else "（见第 1 批）"),
            encoding="utf-8",
        )
        batch_files.append(str(bf))

    manifest = {
        "date": a.date,
        "vip_cookie_loaded": data.get("vip_cookie_loaded", False),
        "selected_count": len(selected),
        "vip_radar_count": len(vip_radar),
        "dropped_count": len(dropped),
        "selected": [{"id": x["id"], "time_bjt": x["time_bjt"], "title": x["title"], "body_chars": x["body_chars"], "is_vip": x["is_vip"], "channels": x["channels"]} for x in selected],
        "vip_radar": [{"id": x["id"], "time_bjt": x["time_bjt"], "title": x["title"], "channels": x["channels"]} for x in vip_radar],
        "dropped": dropped,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"管线 B 准备完成（{a.date}）：入选深度全文 {len(selected)} 篇（不设篇数上限），VIP 标题雷达 {len(vip_radar)} 篇，滤除水文/短文 {len(dropped)} 篇")
    print(f"清单 -> {out_dir / 'manifest.json'} | Hydrogen 深读提示词 -> {prompt_path}")


if __name__ == "__main__":
    main()
