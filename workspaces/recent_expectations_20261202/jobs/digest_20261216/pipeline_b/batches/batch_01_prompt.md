你正在执行快图 v3 **管线 B（VIP 深度研报小批次精读，Batch 1/5）**，截止日期：`2026-12-16`。
请逐篇精读下方本批 **4** 篇华尔街见闻 VIP 深度长文/会员早报（严控 4 篇/批防压缩丢失，有干货全留，没干货不硬凑），完成四槽位结构化提取。

【本批入选深度长文目录（路径相对 wt-recent 根目录，请逐篇完整阅读正文）】
- `[VIP]` `2026-12-14 04:30` **12月14日会员早报：周末五艘油轮在霍尔木兹海峡触雷起火 英欧日三大央行本周料接力加息**（ID `3787991`，作者 `乐鸣`，1650字）-> `workspaces/recent_expectations_20261202/jobs/digest_20261216/pipeline_b/articles/3787991_12月14日会员早报：周末五艘油轮在霍尔木兹海峡触雷起火_英欧日三大央行本周料接力加息.md`
- `[VIP]` `2026-12-15 06:18` **12月15日会员早报：Anthropic逾3亿股明日解禁 美联储放风“再加几次”**（ID `3788087`，作者 `乐鸣`，2249字）-> `workspaces/recent_expectations_20261202/jobs/digest_20261216/pipeline_b/articles/3788087_12月15日会员早报：Anthropic逾3亿股明日解禁_美联储放风“再加几次”.md`
- `[VIP]` `2026-12-15 13:23` **7%利率冰封美国楼市：美地产市场是否已摇摇欲坠？**（ID `3788126`，作者 `弋文涛`，2160字）-> `workspaces/recent_expectations_20261202/jobs/digest_20261216/pipeline_b/articles/3788126_7%利率冰封美国楼市：美地产市场是否已摇摇欲坠？.md`
- `[VIP]` `2026-12-16 07:18` **12月16日会员早报：美国11月PPI核心价格仍未降温 美联储继续“放风”明年继续加息**（ID `3788202`，作者 `乐鸣`，2060字）-> `workspaces/recent_expectations_20261202/jobs/digest_20261216/pipeline_b/articles/3788202_12月16日会员早报：美国11月PPI核心价格仍未降温_美联储继续“放风”明年继续加息.md`

【同期大师课短导语雷达（<600字，仅作背景参考）】
- `2026-12-14` **付鹏：关键时点推演美债收益率曲线的后续变化【付鹏说9】**（ID `3788018`，454字）
- `2026-12-15` **三大执行器吃掉70%成本：人形机器人的钱，集中在哪一环？【中信建投大师课1.2】**（ID `3788142`，394字）
- `2026-12-15` **绿氢距平价还差4块钱，氢能的机会藏在哪一环？【中信建投大师课1.1】**（ID `3788140`，415字）
- `2026-12-15` **培风客看2027：市场在等下一个“9·24”，美联储在等科技巨头的AI预算？【大鹏说10】**（ID `3788154`，477字）

【你的四槽位产出（严格零 GPT 味、自然新闻语言）】
0. **连续记忆与防旧预期回流（必做）**：
   - 开工前先只读查看 `workspaces/recent_expectations_20261202/jobs/deep_read/analyst_memory.md`，以及目标节点既有的 `graph/50_recent/nodes/<节点>.jsonl` 与 `graph/50_recent/expectations/<节点>.jsonl`（可同时参考 `graph/00_start/catalog_index.json` 核对 305 个合法慢层中文节点名）。
   - 若节点已有更新日期的修订，旧研报数字不得覆写活跃卡；若新研报推翻旧活跃预期，须在 `EXPECTATIONS` 中显式更新对应 `exp_id` 或新增最新预期并在手记中注明需 `superseded` 的旧条。
   - **绝不修改 `graph/` 或 `store/` 下的任何文件**；所有产出只写入指定输出 Markdown 文件。
1. **快图非日历市场预期（`jsonl:EXPECTATIONS`，最优先）**：逐条抽取文中所有高价值非日历机构共识、市场隐含定价、情景阈值与催化窗口，严守忠实性铁律（不跨机构拼接区间端点、不把独立 OR 风险捆成 AND、不把模型假设写成成本线）与 4 形态边界：
   - 所有条目**必填 `source_date`（原文公开日期 YYYY-MM-DD）与独立 `source` 对象**（`article_id`, `title`, `author`, `publisher`, `url`）；`as_of` 填 `2026-12-16`；
   - `共识与目标`（必填 `scope` + `metric` + `expected` + `holder` + `holder_type` 枚举：`机构/研究观点|公司指引/目标|市场报价隐含`，可选 `divergence`）；
   - `市场隐含`（必填 `metric` + `priced_in` + `holder` 写清是客观报价还是作者基于价格的解读）；
   - `情景阈值`（仅收快图 1–8 季度内带硬阈值或明确时限的 If-Then 规则；跨周期机理归 `SLOW_UPDATES`）；
   - `催化窗口`（仅收外部离散硬窗口：财报日/听证会/法规大限/待定价大额融资/解禁日；分析师推演的“拐点/最差季度”归 `共识与目标`）。
2. **快图深度主线校准（`jsonl:CLAIMS`）**：仅当节点定性主线发生新立/强化/削弱/转向时更新（不加“主导：”前缀，禁写防御尾巴与过程审计日记），可附 `watch_signals` 字符串数组记录连续型高频观测指标与当前读数。
3. **慢图存量节点正文补丁（`jsonl:SLOW_UPDATES`）**：凡文章对**已有**慢层节点补充了跨周期机理、估值框架、商业模式或先行指标，输出存量正文增量补丁。
4. **慢图拓扑演化提案（`jsonl:PROPOSALS`）**：仅当存量 305 个节点确实装不下时再提新建子概念/子机制（默认 `status: "pending_review"`, `gate: "human_approve"`）。
   - **命名审美红线**：概念、子概念与一级机制须凝练有代表性（理想 2–8 字），不把具体公司/产品或法案工具名硬缝进抽象主题名，不把双主题生拼成「A与B」；子机制可保留具象传导语境。
5. **写作纯净禁令（零 GPT 味）**：
   - 所有展示字段禁止出现防御性否定尾巴（`不能据此/尚不足以/不代表/不等于/不等同于/不能由此/不外推/不推定/须逐家/仍待验证/需持续观察`）、过程审计语（`已打开/所开研报/不挂接/留空/未将…写成/不声称`）与裸 URL。

【输出格式】
先用不超过 200 字列出本批长文最核心的 2–4 个市场洞见与核验手记，然后严格输出以下四个代码块（每行一条合法单行 JSON；无内容可留空）：

```jsonl:EXPECTATIONS
{"exp_id": "节点名-短名", "as_of": "2026-12-16", "source_date": "YYYY-MM-DD", "node": "慢层准确中文节点名", "node_type": "对象|关系", "type": "共识与目标|市场隐含|情景阈值|催化窗口", "scope": "仅共识与目标必填：对象+口径", "metric": "指标或议题名", "horizon": "时间窗口", "expected": "共识与目标值", "holder_type": "机构/研究观点|公司指引/目标|市场报价隐含", "holder": "机构或作者名", "divergence": "可选机构分歧", "priced_in": "仅市场隐含必填", "market_venue": "美股|债市|CDS|现货|一级融资|A股|商品|外汇", "condition": "仅情景阈值必填", "expected_impact": "仅情景阈值必填", "window_date": "仅催化窗口必填", "event_desc": "仅催化窗口必填", "key_focus": "仅催化窗口必填", "status": "活跃|已上修|已下修|已兑现|已失效", "source": {"article_id": "文章ID", "title": "文章标题", "author": "作者", "publisher": "华尔街见闻VIP", "url": "链接"}}
```

```jsonl:CLAIMS
{"claim_id": "节点名-主线短名", "as_of": "2026-12-16", "opened_date": "2026-12-16", "node": "慢层准确中文节点名", "node_type": "对象|关系", "action": "强化|削弱|维持|转向|新立", "prev_status": "旧状态或null", "status": "主导|博弈中|边缘化", "thesis": "≤55字自然正面主线", "key_anchor": "最新关键锚", "latest_shock_id": "", "falsifier": "反证条件", "watch_signals": ["连续型高频指标+当前读数"]}
```

```jsonl:SLOW_UPDATES
{"update_id": "2026-12-16-节点名-slug", "target_node": "已有慢层准确中文节点名", "node_type": "对象|关系", "section_hint": "建议补充位置", "patch_summary": "一句话概括要沉淀的跨周期机制或框架", "source_articles": ["文章id与标题"]}
```

```jsonl:PROPOSALS
{"proposal_id": "2026-12-16-deep-slug", "action": "add_sub_concept|add_sub_mechanism|revise_mechanism_note", "gate": "human_approve", "status": "pending_review", "importance": "高|中", "target_name": "建议节点或机制中文名", "parent_name": "挂接父节点名", "reason": "一句话说明文章揭示的新逻辑或机制钝化", "source_articles": ["文章id与标题"]}
```
