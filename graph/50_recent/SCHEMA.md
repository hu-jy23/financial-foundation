# 快图数据结构说明（v3：单源冲击 + 慢图同构节点 + 活跃主线）

快图（`graph/50_recent/`）与慢层图谱（`10_concepts/` 对象节点、`20_mechanisms/` 关系节点）保持 **1:1 拓扑同构**。对象节点与关系节点平等承载预期变化与状态更新。

**核心原则：**
1. **客观冲击单源存放（`shocks.jsonl`）**：同一宏观数据、政策决议或公司事件全局只存 1 条，彻底消除多节点口径分裂。
2. **节点同构落盘（`nodes/<中文节点名>.jsonl`）**：每个节点只记本节点的预期变化或保持，通过 `shock_id` 引用 `shocks.jsonl`，不再重复抄写事前基准与实际数值。
3. **轻量活跃主线（`claims/<中文节点名>.jsonl`）**：每个节点维护 2–3 条当前活跃预期主线，按 `as_of` 只追加记录，支持确定性时间回放。
4. **严格按 `--as-of YYYY-MM-DD` 切片**：所有视图（`views/`）由 `render_v3.py` 确定性生成，只读取 `date <= as_of` 的记录，杜绝未来信息泄漏。

---

## 目录布局

```text
graph/50_recent/
├── SCHEMA.md                      # 本说明
├── shocks.jsonl                   # 全库唯一：客观冲击事实（事前基准、实际、偏离、来源）
├── nodes/
│   └── <中文节点名>.jsonl          # 慢图同构：该节点受冲击驱动的预期变化/保持记录
├── claims/
│   └── <中文节点名>.jsonl          # 该节点当前活跃预期主线（按日期追加，视图取各主线最新一条）
├── series/*.csv                   # 各节点锚定标的日频行情序列
└── views/                         # 自动生成，不手改（支持 --as-of 切片）
    ├── index.html                 # 节点总览页（走势图 + 当前主线 + 预期变化/保持时间线）
    ├── <中文节点名>.svg            # 锚定标的参考走势图
    ├── <中文节点名>.md             # Agent 紧凑状态卡（~3KB）
    └── <中文节点名>.full.md        # 完整详情与附录
```

---

## 字段定义

### 1. `shocks.jsonl`（全局客观冲击）
```json
{
  "shock_id": "2026-11-06-us-nfp",
  "date": "2026-11-06",
  "kind": "数据发布|政策决议|官员表态|公司业绩或指引|地缘事件|市场事件",
  "title": "美国10月新增非农就业",
  "event": "一句话客观事实",
  "baseline": {
    "type": "共识预测|市场隐含|此前指引|前日定价",
    "what": "被预期的是什么",
    "value": 65000,
    "unit": "人",
    "as_of": "2026-11-06",
    "source": {"title": "", "publisher": "", "url": "", "opened": true}
  },
  "alt_baselines": [{"value": 59000, "unit": "人", "note": "Kiplinger/Dow Jones口径"}],
  "actual": {"what": "实际公布值", "value": 165000, "unit": "人"},
  "deviation": {"direction": "高于预期|低于预期|符合预期|方向性偏离", "size": 100000, "unit": "人"},
  "gist": "无数值时的一句话概括",
  "source_level": "一手|转述|聚合",
  "source_backed": true
}
```

### 2. `nodes/<中文节点名>.jsonl`（节点预期变化/保持）
```json
{
  "entry_id": "2026-11-06-黄金-01",
  "date": "2026-11-06",
  "node": "黄金",
  "node_type": "对象|关系",
  "shock_id": "2026-11-06-us-nfp",
  "status": "偏离|保持",
  "holder": "受影响的预期持有者",
  "after_label": "不超过14字的之后预期标签",
  "after": {
    "what": "偏离之后的预期",
    "value": 81,
    "unit": "%",
    "as_of": "2026-11-06",
    "source": {"title": "", "publisher": "", "url": "", "opened": true},
    "level": "转述",
    "backed": true
  },
  "node_note": "一句话：本次冲击对该节点预期意味着什么",
  "gist": "可选：覆盖或补充该节点视角的一句话概括"
}
```

### 3. `claims/<中文节点名>.jsonl`（节点活跃预期主线，只追加）
```json
{
  "claim_id": "黄金-利率机会成本",
  "as_of": "2026-12-03",
  "opened_date": "2026-11-03",
  "node": "黄金",
  "node_type": "对象|关系",
  "thesis": "一句话主线：美国就业与通胀接连超预期推升12月加息定价，边际压制无息黄金，但配置买盘形成缓冲",
  "status": "主导|博弈中|边缘化|已证伪",
  "key_anchor": "COMEX金期 3686.7美元/盎司；12月加息25bp概率 ~91%",
  "latest_shock_id": "2026-12-01-us-jolts",
  "falsifier": "若后续通胀或就业转弱导致12月加息定价回落，压制解除"
}
```
