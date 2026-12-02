---
id: C-S2-CDX
type: concept
title: CDX信用衍生品指数
status: step2_reviewed
workspace_reviewed_by: /root
workspace_reviewed_on: 2026-11-13
updated: '2026-12-02'
evidence_as_of: '2026-11-13'
draft_author: /root/produce_ai
model: inherited_unverified
reasoning_effort: inherited_unverified
source_ids:
- S-WS-3784900
formal_integrated_on: 2026-11-16
formal_integration_batch: wallstreetcn_30_20261116
---

# CDX信用衍生品指数

> 执笔：`/root/produce_ai`；2026-11-13制作，工作区待审稿。

## 概念定义

CDX是一组可交易的信用衍生品指数，将一篮子北美企业参考实体的[CDS](信用违约互换CDS.md)信用风险组合为一个可交易工具。主要系列包括投资级CDX.NA.IG和高收益CDX.NA.HY；它们分别服务不同评级范围的信用风险交易。其标的是信用保护组合。

## 构成、换期与风险暴露

S&P的2026年2月方法书规定，IG由125个流动性较高的投资级实体组成，HY由100个高收益实体组成；实体按等权或近似等权纳入。指数每半年推出新系列，名单按规则调整。因此保存“CDX五年期”时还要说明IG／HY、系列、到期与版本；旧系列与新系列的风险集合可以不同。[方法书概览及权重页](../40_sources/S-WS-3784900.md#cdx-method)。

买保护的一方支付保费并管理组合信用风险，卖保护的一方收取保费并承担约定损失。指数合约把一组风险集中交易，单一名称合约可更精确地针对某一实体；两者的流动性、需求和具体价格可能不同。指数中的实体等权，各实体的价格风险贡献仍可不同：信用状态和价格敏感度可以有别。

<a id="concentration"></a>
## 成分占比与风险贡献

2026年10月的[AI CDS报道](../30_events/AI融资扩张中的CDS价格分化：2026年10月.md#index)转述巴克莱：十个核心AI名称占IG成分的8%，占隐含信用风险的16%。十除以125可以解释成分数量占比；16%则依赖风险度量和聚合方法。报道没有给出这套计算，故16%只能保存为机构报告中的风险集中度判断。

这种比较的研究用途是识别组合内部的主题集中：即使买入的是宽泛信用指数，也可能对少数产业安排有较强暴露。后续若要检验AI风险贡献变化，应固定或解释系列、样本、观测日与风险口径。

## 关联与来源

[信用评级与迁移](信用评级与迁移.md)说明IG／HY分类的含义；[AI相关企业CDS](AI相关企业CDS.md)维护本次专题样本及内部分化。

制度资料采用[S&P官方概览和2026年2月方法书的定义、换期、期限与权重部分](../40_sources/S-WS-3784900.md#cdx-method)。本次未取得报道所指IG／HY具体系列的成分附件，CoreWeave的指数成员身份仍按报道归属。
