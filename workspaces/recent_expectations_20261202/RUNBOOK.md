# 近期预期：运行手册

给接手的 agent。目标：每天把过去一个月的价格、事件和预期变化补到最新。设计和字段见 `graph/50_recent/README.md`。

## 一次完整更新（约 30 到 60 分钟，主要是 Codex 联网调研的时间）

在 `wt-recent` 根目录执行，Python 命令前加 `PYTHONUTF8=1`。路径含 `&` 和中文，Bash 里必须 `cd "D:/Study/投资&价值投资/小毕设/financial_foundation_20261020/wt-recent"`。

1. **更新价格序列**：`python workspaces/recent_expectations_20261202/tools/fetch_series.py --end <明天日期>`。FRED 直接取，雅虎只能经 WSL 取。FRED 的收益率有 1 到 2 天滞后。
2. **找大波动日**：`python .../tools/move_days.py`。窗口和阈值写在脚本里，窗口起点改成需要的日期。
3. **逐日大事记**：`python .../tools/day_jobs.py prepare`，再 `python .../tools/day_jobs.py run --workers 4`。已完成的日子自动跳过；失败的日子重跑 `run`，或 `--only 2026-11-06,2026-11-09` 指定。
4. **节点扫描**：`python .../tools/node_jobs.py prepare`，再 `python .../tools/node_jobs.py run --workers 3`。可 `--only 黄金,比特币`。
5. **提炼偏离预期的事件**（核心一步）：`python .../tools/expect_jobs.py prepare`，再 `python .../tools/expect_jobs.py run --workers 4`。它把前面收集的线索交给 Codex，只留相对事前预期基准有偏离的事件，写清事前预期、实际、之后预期。预期变化的定义见 `graph/50_recent/README.md`。
6. **台账与视图**：`python .../tools/ledger.py`，再 `python .../tools/render.py`（渲染 v2：参考走势加预期时间线），`python .../tools/make_report.py`。输出在 `graph/50_recent/views/`，打开 `index.html`。`wait_and_render.py` 可以等所有任务完成后自动做这一步。`build_views.py` 现在是被 `render.py` 引用的函数库，旧的 `main()` 已经过时，不要直接运行。
7. **抽查**：见下节，做完再提交。

## 主力 Worker 与抽查规范（2026-12-12 更新）

- **主力调研 Worker 切换为 Hydrogen**：经 2026-12-12 Batch 1 盲比对照，Hydrogen 在事实深度、精确时间戳、机制洞见与自然新闻语言（GPT 味 0 命中 vs Codex 5 命中）上全面胜出，后续日常滚动调研与批次扩展默认由主 Agent 派 Hydrogen subagent 执行。
- **去 GPT 味硬性抽查（项目规则）**：凡是 Codex 完成的快图/知识库文本，必须派独立 subagent 做“去 GPT 味”抽查（重点排查 `gist`、`node_note`、`thesis` 中的稻草人否定、防御性尾巴与过程审计日记），通过后再正式入库发布。
- 随机抽 5 条事件，打开它给的链接，核对时间、数字、归因。已发现的错误类型：把 A 的时间戳安在 B 的数字上；把转载页当原始来源。
- 看 `views/<节点>.md` 末尾的“大波动日但没有记录到解释”，这是还没覆盖的日子。
- 看级别分布。`opened` 是 Codex 自己填的，视图里的级别以检索台账为准（`build_views.py` 已按事件流校验）；台账对不上的会降为聚合。

## 怎么调用 Codex

`tools/codex_ask.py` 通过 WSL 调 `codex exec`：提示词走标准输入，默认只读沙箱、空临时工作目录，联网搜索是模型侧工具。事件流存成 `<输出>.events.jsonl`（体积大，已 gitignore），`ledger.py` 把它压成 `jobs/search_ledger.json`。

- 来源要求：只用没有订阅墙的公开来源。彭博、路透只能看到搜索摘要，FT 有订阅墙，X 打不开，都不要用来支撑数字。
- 实测能打开正文的：华尔街见闻、财联社、第一财经、东方财富、美联储和 BLS 等官网、PDF、EDGAR 搜索页。
- 并发：4 路并行偶发 `Wsl/Service/E_UNEXPECTED`（WSL 同时拉起实例的竞态），运行器已加错开启动和重试。更高并发未测。
- 提示词会发送给 OpenAI 的服务，不要放个人信息。

## 已知局限

- 价格序列：雅虎和 FRED 的数据是原始行情，但个别序列有缺口（FRED 的美元指数到上周，美元兑人民币的 FRED 版到 11-23；已用雅虎的日度版代替）。房地产没有日频锚点，节点没有价格视图。
- 归因：同一天多个事件，归因只能到“最可能”，`driver_strength` 是 Codex 的判断，不是统计结论。价格反应和预期变化混杂，只能观察。
- Codex 的事件记录用了“开放式”提示，召回率没有独立估计。已用价格序列倒查大波动日来发现遗漏，但没有被价格捕捉到的小事件不在覆盖里。
