---
id: RXV-天然气与LNG
type: recent_expectations_view
node: 天然气与LNG
node_type: 对象
as_of: 2026-12-16
generated: true
schema: v3
---

# 天然气与LNG（对象节点）：近期预期

生成文件（截点 2026-12-16），不要手改。底层数据来自单源 `shocks.jsonl` + 节点同构记录 + 活跃主线。

## 当前活跃预期主线

- **[主导] 天然气与LNG-美国库存缓冲**（截至 2026-12-11）：美国最新天然气去库少于预期且库存高于五年区间，供应缓冲充足削弱短期紧缺预期。
  - 当前锚：12月10日公布去库23 Bcf，共识29 Bcf；库存3811 Bcf，高于五年均值169 Bcf。｜反证：连续数周去库显著超过可核实共识，库存对五年均值的盈余持续快速收窄。
- **[博弈中] 天然气与LNG-欧洲寒潮与LNG缓冲**（截至 2026-12-11）：欧洲低库存维持冬季天气溢价，而美国LNG供应与亚洲需求偏软抑制欧洲气价单边上行。
  - 当前锚：11月25日TTF次日现货下跌5.4%；General Index披露11月27日欧盟储气率66.0%；ING于12月9日仍判断冬季可能重试此前高位。｜反证：持续暖冬及LNG流入令库存下降明显放缓，或新增断供使LNG缓冲失效并推动气价持续突破此前高位。

## 参考走势：欧洲TTF天然气、美国天然气期货（最近 10 个交易日）

| 日期 | 收盘 | 日变动 |
|---|---|---|
| 2026-11-30 | 85.831 | +3.2% |
| 2026-12-01 | 83.737 | -2.4% |
| 2026-12-02 | 87.529 | +4.5% |
| 2026-12-03 | 81.45 | -6.9% |
| 2026-12-04 | 80.203 | -1.5% |
| 2026-12-07 | 74.51 | -7.1% |
| 2026-12-08 | 79.44 | +6.6% |
| 2026-12-09 | 75.954 | -4.4% |
| 2026-12-10 | 78.141 | +2.9% |
| 2026-12-11 | 74.666 | -4.4% |

曲线：[天然气与LNG.svg](天然气与LNG.svg)

## 预期变化与保持时间线（最新在前，共偏离 4 / 保持 0；详情见 [天然气与LNG.full.md](天然气与LNG.full.md)）

- 12-10 23:30 BJT｜偏离▲高于预期｜数据发布｜**美气去库少于共识**：今值 -23Bcf，预测 -29Bcf，偏离 +6Bcf｜之后：库存缓冲重新扩大 169Bcf `[shock:2026-12-10-us-gas-draw-shortfall]`
- 11-26 01:00 BJT｜偏离▼低于预期｜数据发布｜**美气首轮去库超共识**：今值 -24Bcf，预测 -19Bcf，偏离 −5Bcf｜之后：去库超共识 -24Bcf `[shock:2026-11-25-us-gas-withdrawal-surprise]`
- 11-25｜偏离▼低于预期｜市场事件｜**欧洲气价寒潮涨势逆转**：欧洲TTF次日现货气价单日回落5.4%，逆转此前寒潮引发的涨势。｜之后：LNG缓冲寒潮溢价 -5.4% `[shock:2026-11-25-ttf-price-reversal]`
- 11-19 23:30 BJT｜偏离▼低于预期｜数据发布｜**美气注库低于共识**：今值 20Bcf，预测 27Bcf，偏离 −7Bcf｜之后：注库不足支撑气价 3,882Bcf `[shock:2026-11-19-us-gas-injection-miss]`

## 关联节点传导（顺慢层图谱自动投影，不重复写入本节点）

- 12-16｜来自**原油与Brent/WTI**（经「库存与便利收益、期货曲线」连至「原油与Brent/WTI」）｜伊拉克巴士拉港附近油轮遭无人机袭击（方向性偏离） `[shock:2026-12-16-iraq-basra-tanker-attack]`
- 12-15｜来自**原油与Brent/WTI**（经「库存与便利收益、期货曲线」连至「原油与Brent/WTI」）｜伊拉克基尔库克至杰伊汉输油管道泄漏停运（低于预期 -12 万桶/日） `[shock:2026-12-15-iraq-ceyhan-pipeline-leak]`
- 12-15｜来自**原油与Brent/WTI**（经「库存与便利收益、期货曲线」连至「原油与Brent/WTI」）｜霍尔木兹第六艘油轮起火伊军放话击美舰（方向性偏离） `[shock:2026-12-15-hormuz-tanker-blockade-escalation]`
- 12-14｜来自**原油与Brent/WTI**（经「库存与便利收益、期货曲线」连至「原油与Brent/WTI」）｜OPEC+月报降需求预测沙特动库稳供（低于预期 -6 万桶/日） `[shock:2026-12-14-opec-monthly-report-dec]`
- 12-14｜来自**铜与工业金属**（经「库存与便利收益、期货曲线」连至「铜与工业金属」）｜中国铜企倡议联合减产10%以上（方向性偏离） `[shock:2026-12-14-cn-copper-smelters-cut]`
- 12-12｜来自**原油与Brent/WTI**（经「库存与便利收益、期货曲线」连至「原油与Brent/WTI」）｜美石油钻井数三周首升至472（方向性偏离 2 口） `[shock:2026-12-12-us-oil-rigs-472]`
- 12-12｜来自**原油与Brent/WTI**（经「库存与便利收益、期货曲线」连至「原油与Brent/WTI」）｜油价暴跌6%触发CTA转空（低于预期 -4.96 美元/桶） `[shock:2026-12-12-oil-plunge-cta-mideast]`
- 12-11｜来自**原油与Brent/WTI**（经「库存与便利收益、期货曲线」连至「原油与Brent/WTI」）｜IEA下调供给恢复增量（低于预期 100 万桶/日） `[shock:2026-12-11-iea-supply-recovery-cut]`


## 预期时间线详情（单源冲击 + 本节点影响）

### 11-19｜偏离·低于预期｜数据发布

截至11月13日当周美国天然气库存增加20 Bcf，低于Trading Economics所列27 Bcf共识。（美国天然气库存调查参与者）

- 事前预期（共识预测，2026-11-19）：当周美国天然气库存净变动：27 Bcf｜[Trading Economics](https://tradingeconomics.com/united-states/natural-gas-stocks-change)（转述）
- 实际：当周美国天然气库存净变动：20 Bcf
- 偏离：低于预期 -7 Bcf。当周天然气注库20 Bcf低于共识提供短线偏紧信号，但库存总量仍高于五年均值。（数值核对一致）
- 之后预期（2026-11-19）：库存总量：3882 Bcf｜[Trading Economics](https://tradingeconomics.com/united-states/natural-gas-stocks-change)（转述）
- 补充口径；其他调查口径：25 Bcf（）

### 11-25｜偏离·低于预期｜市场事件

General Index记录TTF次日现货价格在11月24日达到92.73欧元/MWh后，11月25日下跌5.4%，美国出口创新高及亚洲需求偏软形成压力。（欧洲天然气现货及LNG交易者）

- 事前预期（前日定价，2026-11-24）：11月24日TTF次日现货价格：92.73 欧元/MWh｜[General Index](https://www.general-index.com/analytics-posts/november-pricing-analysis-european-natural-gas)（聚合）
- 实际：11月25日TTF次日现货价格，原文仅给出日跌幅：未取得
- 偏离：低于预期 -5.4 相对前日价格，%。美国出口与亚洲需求转弱能阶段性抵消欧洲寒潮及低库存溢价，价格方向仍存在博弈。（定性，无法按数值核对）
- 之后预期（2026-11-25）：TTF次日现货价格当日变动：-5.4 %｜[General Index](https://www.general-index.com/analytics-posts/november-pricing-analysis-european-natural-gas)（聚合）

### 11-25｜偏离·低于预期｜数据发布

截至11月20日当周美国天然气库存减少24 Bcf，Trading Economics所列共识为减少19 Bcf。（美国天然气库存调查参与者）

- 事前预期（共识预测，2026-11-25）：当周美国天然气库存净变动：-19 Bcf｜[Trading Economics](https://tradingeconomics.com/united-states/natural-gas-stocks-change)（转述）
- 实际：当周美国天然气库存净变动：-24 Bcf
- 偏离：低于预期 -5 Bcf。相对−19 Bcf调查口径，冬季去库初期比预期偏紧。（数值核对一致）
- 之后预期（2026-11-25）：当周库存净变动：-24 Bcf｜[Trading Economics](https://tradingeconomics.com/united-states/natural-gas-stocks-change)（转述）

### 12-10｜偏离·高于预期｜数据发布

EIA公布截至12月4日当周库存减少23 Bcf，Trading Economics共识为减少29 Bcf；库存总量3811 Bcf。（美国天然气库存调查参与者）

- 事前预期（共识预测，2026-12-10）：当周美国天然气库存净变动：-29 Bcf｜[Trading Economics](https://tradingeconomics.com/united-states/natural-gas-stocks-change)（转述）
- 实际：当周美国天然气库存净变动：-23 Bcf
- 偏离：高于预期 6 Bcf。去库不足且库存高于五年历史区间，削弱11月偏紧数据所支持的美国持续短缺判断。（数值核对一致）
- 之后预期（2026-12-10）：美国库存高于五年均值的数量：169 Bcf｜[美国能源信息署EIA](https://ir.eia.gov/ngs/ngs.html)（一手）
