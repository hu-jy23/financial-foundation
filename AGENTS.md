# 工作约定

- 本目录是唯一工作仓库；项目版本由Git管理，不复制整份目录创建新版本。
- 修改知识内容前读`graph/00_start/README.md`和`PROJECT_PLAN.md`；新闻制作另读`materials/wallstreetcn/维护/ARTICLE_AUTHORING_CHARTER.md`。
- 来源原文在`materials/`维护，制作稿在`workspaces/`；按用户任务决定何时接入`graph/`。
- 评测快照与正式图谱分别维护。材料移动后更新链接及登记，不改变原始出处和证据日期。
- 修改图谱或目录后运行`python tests/check_graph.py`，文件迁移后另运行`python tests/check_layout.py`；详细目录职责见`docs/FILE_LAYOUT.md`。
- 快图与日常滚动调研的主力 worker 正式切换为 **Hydrogen（主 Agent 派生的独立 subagent）**；如仍调用 Codex 产出文本，必须另派独立 subagent 做“去 GPT 味”抽查（核查防御性尾巴、稻草人否定与过程审计日记），抽查整改后再正式入库或发布。
- **管线 B 深度研读员采用持续工作（continuous working）模式**：在同一会话内复用既有 Hydrogen 深度研读 subagent，并跨会话持久化维护 `workspaces/recent_expectations_20261202/jobs/deep_read/analyst_memory.md`（记录持续跟踪的宏观/产业长线、未决分歧与慢图审美偏好），确保逐日深读具备连贯记忆。
- **慢层节点命名审美与层级原则（2026-12-12 确认）**：对**概念、子概念与一级机制**严格要求**代表性、概括性与稳定性**——宁短勿长、宁稳勿碎（理想 2–8 字），不把具体公司/产品或临时法案工具名硬缝进抽象主题名（先立上位抽象概念如「国产算力」，具体主体如「华为/昇腾」放正文或按需拆实体子节点），不做双主题生硬拼接（避免把两条赛道拼成「A与B」）；对**子机制**则允许更贴近现实交易与传导切片的具象命名。详细准则见 `graph/00_start/NODE_SELECTION_GUIDE.md`。
