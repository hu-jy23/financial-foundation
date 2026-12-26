# MacroGraph

面向财经新闻分析的双层知识图谱与智能体评测框架。MacroGraph 将经济传导机制与带时间戳的市场预期分层维护，供智能体在快讯到达时核对预期差、追踪受影响的资产，并与其他检索和研究方法进行对照评测。

**[01　双层知识图谱](https://financial-map-eval.zheyuanmengnai.chatgpt.site/#act1)　·　[02　模拟收益与事件回放](https://financial-map-eval.zheyuanmengnai.chatgpt.site/eval/#returns)　·　[03　评测运行监控](https://financial-map-eval.zheyuanmengnai.chatgpt.site/monitor/#feed)**

评测与监控页面为历史快照，数据截至北京时间 2026 年 12 月 24 日 00:50。

## 架构

| 模块 | 功能 | 开发入口 |
| --- | --- | --- |
| 知识层 | 216 个对象、92 条机制超边。每条超边连接多个对象，记录传导逻辑和成立条件。 | [图谱索引](graph/00_start/catalog_index.json) · [制作规范](graph/00_start/README.md) |
| 预期层 | 按时间追加机构和市场预期，保留来源、预测期限与修订记录。 | [数据结构](graph/50_recent/SCHEMA.md) · [更新流程](graph/50_recent/README.md) |
| 评测框架 | 对同一快讯并行运行多种方法，记录作答耗时、交易或弃权决策及后续行情。 | [图谱工具](workspaces/live_eval_20261214/graph_ctx/) · [评测引擎](workspaces/live_eval_20261214/runners/) · [行情回填](workspaces/live_eval_20261214/market/) |

## 快速开始

在仓库根目录运行以下代码即可读取图谱，只需 Python 3 标准库。

```python
import json
from pathlib import Path

index = Path("graph/00_start/catalog_index.json")
graph = json.loads(index.read_text(encoding="utf-8"))
objects = {obj["id"]: obj["name"] for group in graph["concepts"] for obj in group["items"]}

for group in graph["mechanisms"]:
    for edge in group["items"]:
        print(edge["name"], [objects[node] for node in edge["node_ids"]])
```

修改图谱后，在 Python 虚拟环境中安装检查依赖并校验索引、正文与本地链接。

```bash
python3 -m pip install PyYAML markdown-it-py
python3 tests/check_graph.py
```

## 评测结果与复现范围

2026 年 12 月 14–19 日的实时测试覆盖 135 条快讯、113 个事件。在同一模型、同一快讯的 299 组配对中，MacroGraph 平均用时 **30.9 秒**，Deep Research 为 **150.7 秒**。后者启用了联网搜索和更高的推理强度。

作答提速未带来显著的入场价格改善。五个持有期内，MacroGraph 的平均模拟收益均低于混合检索（RAG）。测试未计交易成本。

仓库提供图谱、检查脚本和评测代码。完整历史运行数据未随仓库发布，在线评测需要另行配置模型与数据源。上方演示包含测试期之后的数据，收益统计口径也与上述配对分析不同。
