# MacroGraph

面向财经新闻分析的双层知识图谱与智能体评测框架。MacroGraph 将经济传导机制与带时间戳的市场预期分层维护，供智能体在快讯到达时核对预期差、追踪受影响的资产，并与其他检索和研究方法进行对照评测。

| 在线演示 | 界面预览 |
| --- | --- |
| **[01　双层知识图谱](https://financial-map-eval.zheyuanmengnai.chatgpt.site/#act1)**<br><br>选中一个节点，沿连线查看传导机制和近期预期。 | [<img src="docs/graph.png" width="550" alt="政策利率节点、关联网络与预期记录">](https://financial-map-eval.zheyuanmengnai.chatgpt.site/#act1) |
| **[02　模拟收益与事件回放](https://financial-map-eval.zheyuanmengnai.chatgpt.site/eval/#returns)**<br><br>切换持有期和模型，比较模拟收益与胜率，回看单条新闻下的决策。 | [<img src="docs/returns.png" width="550" alt="不同研究方法的交易统计与模拟收益">](https://financial-map-eval.zheyuanmengnai.chatgpt.site/eval/#returns) |
| **[03　评测运行监控](https://financial-map-eval.zheyuanmengnai.chatgpt.site/monitor/#feed)**<br><br>查看快讯接收与分流，再追踪模型作答和行情回填。 | [<img src="docs/monitor.png" width="550" alt="Watcher 消息分流统计和快讯列表">](https://financial-map-eval.zheyuanmengnai.chatgpt.site/monitor/#feed) |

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

## 评测结果

![答辩评测结果。左图比较平均响应时间，右图比较不同持有期的平均模拟收益。](docs/evaluation.svg)

图中，MacroGraph 的平均响应时间最短。收益曲线沿用答辩口径，各方法独立取样、事件等权，未扣交易成本。期末报告按同一模型、同一快讯配对比较，未发现图谱带来收益优势。

### 复现范围

仓库提供图谱、检查脚本和评测代码。完整历史运行数据未随仓库发布，在线评测需要另行配置模型与数据源。上方演示还包含答辩测试期之后的数据。
