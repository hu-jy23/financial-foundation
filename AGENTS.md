# 工作约定

- 本目录是唯一工作仓库；项目版本由Git管理，不复制整份目录创建新版本。
- 修改知识内容前读`graph/00_start/README.md`和`PROJECT_PLAN.md`；新闻制作另读`materials/wallstreetcn/维护/ARTICLE_AUTHORING_CHARTER.md`。
- 来源原文在`materials/`维护，制作稿在`workspaces/`；按用户任务决定何时接入`graph/`。
- 材料移动后更新链接及登记，不改变原始出处和证据日期。早期的图谱访问测试已移除，不再维护评测快照，说明见`tests/README.md`。
- 内容审阅报告必须在正文用颜色标出增量：新增绿色、改写橙色、删除红色；未改内容保持原色。按[报告展示约定](docs/REPORT_STANDARD.md)保存比对基线并制作。
- 修改图谱或目录后运行`python tests/check_graph.py`，文件迁移后另运行`python tests/check_layout.py`；详细目录职责见`docs/FILE_LAYOUT.md`。Windows下运行前设置`PYTHONUTF8=1`，否则中文文件读不出，检查结果不可信。

## 主线与分支

- 华尔街见闻scaling：`step2/wallstreetcn-scaling-20261116`，前63篇补齐的33篇待接入。
- 近期预期：`research/recent-expectations-20261130`，目前只有`materials/news_sets/`。
- 节点历史（CDS、次贷危机）：`research/node-depth-20261117`。
- 去GPT味：`cleanup/de-gpt-style-20261130`。

新工作从`main`开分支，一条分支只做一条线。需要同时打开多条线时用`git worktree`，不复制目录。

## Git在Windows下的注意

- 暂存后先看`git diff --cached --name-status`。曾出现`README.md`、`CATALOG.md`被误记为删除；遇到时用`git -c core.ignorecase=false`重建索引后再暂存。
- 带冒号的文件夹名在Windows下以替代字符保存，已在本地忽略，不要提交这类条目。
