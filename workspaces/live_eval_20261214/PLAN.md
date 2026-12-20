# 24/7 实时事件监听、多路线并发评测与异步自演化系统工程规划

> 目录：`wt-recent/workspaces/live_eval_20261214/`
> 立足点：以**实时同起跑线赛跑**与**入场成本价收益率（`t_done + 1m Open → +30m / +2h / +1d`）**，正面验证「状态化双层记忆图谱（G3）」相对「同源高质量 Hybrid RAG（G2）」的准确度与二阶传导优势，以及相对「深度联网 Deep Research（G4）」的速度与实盘捕获优势。
> 外界资料供给方式：**路线 2（Agentic 自主查库/翻图）**——Hydrogen 与 Codex 在严格冻结的只读沙盒中自主查 RAG / 顺 Markdown 链接翻双层图谱；DeepSeek API 优先走 Function Calling 自主调工具，若不稳定可仅 DeepSeek 回退路线 1 注入兜底。

---

## 一、三段式解耦架构

```text
[Part 1 · watcher/] 24/7 实时监听华尔街见闻（快讯 + 宏观日历 + 新VIP）
   │  每 60s 轻量轮询 → 去重 → 过滤纯点位水文 → 三层高冲击触发闸门
   ├──► 写入 store/corpus_stream.jsonl（同步供 G1 同源 RAG 增量索引）
   └──► 触发高冲击事件 → 落盘 store/events/<event_id>.json（锁定 t_news / t_detected / t_0）
            │
            ▼
[Part 2 · runners/ + graph_ctx/ + rag/ + market/] 同起跑线并发赛跑 & 行情追踪
   │  严格冻结信息截止点 cutoff_ts = t_detected（零未来泄漏）
   │  并发拉起 Model × Mode 矩阵：
   │    • G1（裸 LLM）：DeepSeek / Hydrogen(low) / Codex 6-Luna(low) / Codex 6.3-Astra(low)
   │    • G2（同源 Hybrid RAG，路线2）：同上 4 个配置，在无图谱沙盒中自主调用固定 cutoff 的 rag 检索工具（DeepSeek 走 FC 工具，可选回退路线1）
   │    • G3（双层图谱，路线2）：同上 4 个配置，在冻结只读图谱沙盒中自主浏览 catalog/快层卡片/慢层机制（DeepSeek 走 FC 读图工具，可选回退路线1）
   │    • G4（Deep Research）：DeepSeek-R1+Tavily / Hydrogen(xhigh+联网) / Codex 6-Luna(max+live search)
   │  每位选手完成即记 t_done / latency_s / tokens / 结构化判断 JSON
   │  market/ 自动以 (t_done 下一分钟 1m Open) 锁定入场价，持续回填 +30m / +2h / +1d 收益率
   │  实时刷新 store/dashboard.html 评测看板
            │
            ▼
[Part 3 · evolution/] 赛后异步离线编译（绝不污染本次赛跑）
   │  赛跑完全落盘后，将事件/新文章推入 store/evolution_queue.jsonl
   └──► 路由决策：
        • 快讯/日历/异动 → 管线 A（更新快层 shocks/nodes/claims + 冻结新快照）
        • 新 VIP 深度研报 → 管线 B（3–5 篇小批次提取 expectations + 慢层提案）
```

---

## 二、模块分工与目录边界（零文件冲突）

| 模块目录 | 负责方 | 核心职责 | 独立验收标准 |
|---|---|---|---|
| `schemas.py` & `PLAN.md` | **主控（已完成）** | 统一数据契约、目录常量、凭证安全加载、统一 Prompt 模板与结构化输出解析 | `py_compile` + 契约自检 |
| `rag/` | **Codex（独立交付）** | 同源高质量 Hybrid RAG（VIP 381 篇 + 免费深文 + 实时流 `corpus_stream.jsonl`；Dense 向量 + SQLite FTS5/BM25 + RRF 重排；强制 `published_at < cutoff_ts` 防泄漏） | 隔离单测证明零泄漏 + 真实查询召回测试 |
| `watcher/` | **Hydrogen-A** | 24/7 华尔街见闻监听守护进程（7 频道快讯 + 宏观日历 + VIP 新篇探测）、状态持久化、三层高冲击触发器（避免水文烧额度） | `--once` 实弹拉取验证 + 去重与触发过滤单测 |
| `market/` | **Hydrogen-B** | 分钟级行情追踪器（Yahoo Finance `1m` 含盘前盘后 & 24h 期货）、图谱中文节点/资产名 → Ticker 映射表、`t_done + 1m Open` 入场价与 `+30m/+2h/+1d` 收益率/休市切窗回填 | 实测拉取 `NVDA/ORCL/MU/GC=F/HG=F/BTC-USD` 1m K 线与收益率计算单测 |
| `graph_ctx/` | **Hydrogen-C** | G2 双层图谱上下文编译器：输入 `LiveEvent` + `cutoff_date` 快照，毫秒级定位一阶节点、走慢层 1–2 跳关联机制，输出紧凑、防泄漏的 `nodes+claims+expectations+慢层机制` 上下文包（与 G1 可比 Token 预算） | 针对 CoreWeave/甲骨文/美光/黄金模拟事件测试召回与防泄漏截断 |
| `runners/` | **Hydrogen-D** | 多模型 × 多模式并发赛跑引擎（DeepSeek API + Tavily G4 / Codex exec / Hydrogen `agy -p`）、结构化 JSON 解析与容错、赛后异步演化队列入队、以及静态实时 HTML 评测看板 `dashboard.html` | 模拟事件 Dry-Run 实测 + 并发与超时隔离测试 |

---

## 三、分步推进计划

1. **Step 1（当前）**：主控落盘 `PLAN.md`、`schemas.py` 与 `CODEX_RAG_PROMPT.md`；你把 Prompt 交给 Codex 制作 `rag/`，同时我并行拉起 4 个 Hydrogen Subagent 构建 `watcher/`、`market/`、`graph_ctx/`、`runners/`。
2. **Step 2（单模块验收）**：5 个模块各自通过独立单元测试与 `--dry-run` 检查；检查 Codex 产出的 `rag/` 接口是否 100% 对齐 `schemas.py`。
3. **Step 3（端到端集成联调）**：用一个真实历史事件（例如 12-12 华为昇腾/CoreWeave/甲骨文）走通 `watcher → graph_ctx + rag → runners (G0/G1/G2/G4) → market → dashboard.html → evolution_queue` 全链路，核对耗时、Token、入场价与零泄漏。
4. **Step 4（正式 24/7 开跑 + 离线实验 2）**：
   - 启动 `live_daemon.py` 7×24 监听下周全部事件（12-14 → 12-18，覆盖甲骨文财报、法国预算、美光财报及突发宏观冲击）；
   - 并行离线跑完 **实验 2（旧预期覆盖 + 非日历阈值 15 题受控压力测试）**，直接形成答辩核心对比图表。

---

## 四、用到的外部凭证清单（全部仅运行时从 `D:\Study\Tokens & API_Key\` 只读加载，绝不写入仓库或日志）

1. `wallstreetcn.com_cookies.txt` —— 华尔街见闻快讯/日历/VIP 实时采集
2. `Deepseek.txt` —— DeepSeek API（`deepseek-chat` 跑 G0/G1/G2；`deepseek-reasoner` 配合 Tavily 跑 G4）
3. `Tavily API Key.txt` —— DeepSeek G4 实时联网搜索后端
4. `智谱API Key.txt`（或 `OpenAI_CodexKey.txt`） —— 同源 Hybrid RAG 的 Dense 语义向量生成（381+ 篇文章一次性嵌入缓存，成本极低）
5. 本机已登录 CLI：`codex`（6-Luna / 6.3-Astra）与 `agy`（Hydrogen）
