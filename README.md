# MacroGraph

**把宏观研究做在快讯之前，AI 能更快判断市场反应吗？**

Alphabet 计划花 1,800 亿美元，超出预期多少？英伟达会受什么影响？

MacroGraph 把带日期的**市场预期**附在图谱上，用**超边**把同一经济机制涉及的多个对象连起来。快讯到达后，智能体先核对预期差，再沿传导路径寻找标题里没有提到的资产。

[![Alphabet 全年资本开支指引中值比分析师预期高约 51%。沿图谱追踪芯片订单与通胀压力。](docs/macrograph.svg)](https://financial-map-eval.zheyuanmengnai.chatgpt.site/#act1)

| [01　探索双层图谱 ↗](https://financial-map-eval.zheyuanmengnai.chatgpt.site/#act1) | [02　回放模拟交易 ↗](https://financial-map-eval.zheyuanmengnai.chatgpt.site/eval/#returns) | [03　查看运行监控 ↗](https://financial-map-eval.zheyuanmengnai.chatgpt.site/monitor/#feed) |
| --- | --- | --- |
| 216 个对象、92 条超边、242 条预期记录 | 比较同一条新闻下的作答用时与模拟收益 | 从快讯筛选追踪到模型出手、弃权和行情回填 |

## 五天实时测试

2026 年 12 月 14 日至 19 日，135 条快讯归并为 113 个事件。期末报告按同一模型、同一快讯配对比较。

- **速度**　299 组配对中，MacroGraph 每次都先于 Deep Research 作答，平均用时分别为 **30.9 秒和 150.7 秒**。联网深研使用了更高的推理强度。与混合检索（RAG）相比，图谱在 RAG 索引代码改动前平均快 6.1 秒。
- **收益**　更早作答没有带来明显更好的入场价。持有 30 分钟至 1 天的五个窗口里，MacroGraph 的平均模拟收益均低于 RAG。样本较小，未计交易成本。
- **缺口**　372 次图谱回答中，177 次提到缺少所需记录，通常缺的是事前预期。下一步将测试用原文检索补齐预期。

网页展示的是截至北京时间 12 月 24 日 00:50 的扩展快照，样本范围和收益统计口径与期末报告不同。

[图谱制作说明](graph/00_start/README.md) · [预期记录](graph/50_recent/README.md) · [传导机制示例](graph/20_mechanisms/AI资本开支与企业利润驱动的利率迟钝通胀.md) · [评测代码](workspaces/live_eval_20261214/)
