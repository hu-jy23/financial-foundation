---
id: R-MONETARY-09
type: mechanism
title: 货币基金在ONRRP与国库券之间的配置
status: reviewed_seed
draft_author: "/root/full_b054"
model: gpt-6-astra
reasoning_effort: medium
reviewed_by: /root
updated: 2026-12-02
evidence_as_of: 2025-05-22
source_ids: [S-R-MONETARY-09-01, S-R-MONETARY-09-02, S-R-MONETARY-09-03]
node_ids: [C-MONEY-14, C-MONEY-19, C-ASSET-UST, C-MONEY-10]
related_mechanism_ids: []
logic_groups:
  - anchor: logic-1
    node_ids: [C-MONEY-14, C-MONEY-19, C-ASSET-UST]
    related_mechanism_ids: []
  - anchor: logic-2
    node_ids: [C-MONEY-14, C-MONEY-19, C-MONEY-10, C-ASSET-UST]
    related_mechanism_ids: []
---

# 货币基金在ONRRP与国库券之间的配置

> 执笔：`/root/full_b054`，GPT-6-Astra，medium；2026-10-28。资料截止2025-05-22，主要持仓观察至2025年一季度；制作日实时余额未取得。

## 概念定义

美国货币市场基金在满足赎回、投资范围及风险限制的条件下，将现金配置到美联储隔夜逆回购ON RRP、国库券和私人回购等短期资产。国库券供给和相对收益变化，会使基金增加或减少ON RRP使用；私人回购又构成另一项竞争用途。这是一项基金资产选择机制。

## 概念详解

ON RRP对合资格基金提供隔夜投资机会；国库券提供较长但仍较短的固定到期现金流；私人回购让基金以证券担保向交易商等提供资金。基金在回购中是现金出借方，从基金视角是逆回购投资，新闻中常简称为“repo持仓”。政府型基金投资范围较窄，优质型基金还能配置合资格私人短期债务，因此同样的国库券供给冲击，两类基金的组合调整可能不同。[S-R-MONETARY-09-01](#S-R-MONETARY-09-01)

基金份额持有人关心净收益与取现便利，基金经理则必须把这些要求转换为资产组合。一个基金的现金总量可以因申购增加，也可以因赎回减少；在总量不变时，内部仍能从ON RRP转向短券。ON RRP是存量头寸，余额随基金现金的流入流出而变动。

<a id="logic-1"></a>
## 核心逻辑1：短券供给和相对回报改变基金的可投资集合

**关联节点／节点组**：[隔夜逆回购ONRRP C-MONEY-14](../10_concepts/隔夜逆回购ONRRP.md)、[货币市场基金 C-MONEY-19](../10_concepts/货币市场基金.md)、[美国国债 C-ASSET-UST](../10_concepts/美国国债.md)。

**时间段**：适用于现代美国货币基金与ON RRP制度；本组证据覆盖2020—2025年初。

### 详细逻辑

当财政部增加国库券净供给，基金可以买到的合资格短资产增多。若原有需求不足以按原价格吸收新增券，价格下降、到期收益率上升；基金于是可以用少续作ON RRP的方式提供购买资金。基金新增需求又会缓和短券收益率上升。这是供给、价格与需求共同调整的结果。

反过来，短券减少而基金资产仍多，基金会竞买有限证券、压低收益率；合资格基金可把剩余现金转向ON RRP。基金为满足组合收益和流动性要求而选择该设施。政府型基金缺少私人无担保债务替代品，通常更容易受到这种供给约束。

比较收益必须对齐持有期限。当日ON RRP报价未来每天可能随政策变动。可把持有短券到期的回报，与未来三个月逐日滚动隔夜投资的预期累计回报比较，再考虑提前变现成本、期限限制和现金需求。降息预期较强时，锁定短券收益可能更有吸引力；加息预期较强时，隔夜滚动的灵活性更有价值。

### 该逻辑的时间线

**2021—2022年短券供给回落。** Afonso等2023-11-29文章记录，国库券存量由2021年1月4.95万亿美元降至2022年7月3.51万亿美元。作者对2020年4月至2022年8月基金面板的估计为：月发行量减少1000亿美元，政府型基金ON RRP配置占比较优质型多增加约2.34个百分点。这里的估计针对两类基金之间的相对反应。[S-R-MONETARY-09-01](#S-R-MONETARY-09-01)

**2023年4月至2024年11月的反向配置。** Bostrom在2025-03-03报告的背景统计显示，ON RRP到2024年11月末降至1980亿美元；合资格基金同期国库券持仓增加约1.7万亿美元。金额变化同时包含基金规模和其他组合变化。[S-R-MONETARY-09-02](#S-R-MONETARY-09-02)

### 该逻辑的预期

**本库条件推演，2026-10-28以截至2025-05-22的材料整理，考察随后一个季度。** 若短券净供给重新增加，且收益相对预期隔夜滚动回报有吸引力，基金仍有从ON RRP转向短券的动机；若债务上限继续限制发行，短券稀缺可使这一渠道减弱。基金资产净流入若超过新增可投资证券，也可能使短券持仓和ON RRP同时增加。

**专业判断的边界。** 已核文章提供历史相对反应，2025年下一季度的短券需求金额和ON RRP路径预测未取得。同期逐基金期限预算、预期短率路径及投标意向也未取得，本页因而保留条件推演。

<a id="logic-2"></a>
## 核心逻辑2：私人回购和流动性约束使配置超出二选一

**关联节点／节点组**：[隔夜逆回购ONRRP C-MONEY-14](../10_concepts/隔夜逆回购ONRRP.md)、[货币市场基金 C-MONEY-19](../10_concepts/货币市场基金.md)、[回购与逆回购 C-MONEY-10](../10_concepts/回购与逆回购.md)、[美国国债 C-ASSET-UST](../10_concepts/美国国债.md)。

**时间段**：证据重点为2022年6月至2025年一季度，预期以2025年3月与5月作者信息集分别保存。

### 详细逻辑

交易商持有国债库存需要融资，会向基金支付回购利息并提供证券担保。若私人隔夜回购报价足够吸引基金，基金可减少ON RRP、增加向私人部门出借现金。国债发行因而可能通过两条路径吸收基金资金：基金直接持券，或基金为持券交易商提供回购融资。

基金向同一交易商的回购增加，受对手方额度、可取得的抵押品、内部风险要求及结算安排限制。有时基金愿意保留一部分较低收益关系交易，以维持未来交易渠道。Bostrom利用逐笔资料，按基金当日ON RRP与私人回购反向变化中的较小额识别替代；结果显示大量迁移发生在私人回购高于ON RRP约0—3个基点时。这是作者的流量识别方法及样本结果，比较的是隔夜私人回购与ON RRP的价差。[S-R-MONETARY-09-02](#S-R-MONETARY-09-02)

季度末交易商可能缩小资产负债表，减少从基金借钱；基金即使愿意接受市场报价，成交量也可能不足，于是回到ON RRP。对基金家族内部管理现金的基金，设施还提供便于调整的流动性头寸。因而ON RRP残余余额除收益差外，还受主体结构和交易容量影响。

### 该逻辑的时间线

**2025-03-03研究与当时判断。** Bostrom针对2022年6月至2024年11月的观察认为，基金不需要很大的收益补偿才愿意离开ON RRP；但后续减少仍取决于私人回购容量和对手方限额。其研究明确主要识别隔夜回购替代，未直接估计短券投资弹性。[S-R-MONETARY-09-02](#S-R-MONETARY-09-02)

**2025年一季度后来观察，5月22日发布。** OFR记录基金资产季末达7.4万亿美元；私人回购持仓增加2340亿美元至2.5万亿美元，占基金资产33%。同期基金国债敞口下降，基金ON RRP季末为3490亿美元，较2024年末下降9%。这组结果说明，基金扩大可以同时表现为国债配置下降和私人回购增加。[S-R-MONETARY-09-03](#S-R-MONETARY-09-03)

### 该逻辑的预期

**研究者判断，截至2025-03-03。** Bostrom认为，在当时或更高的私人回购相对利差下，ON RRP仍可能继续下降；非价格约束可能改变速度。**较晚、截至2025-05-22的OFR作者判断**则提醒：若政府证券与私人回购的可投资容量相对基金资产缩小，ON RRP可能回升，尤其季末。这两项判断对应不同条件。[S-R-MONETARY-09-02](#S-R-MONETARY-09-02)、[S-R-MONETARY-09-03](#S-R-MONETARY-09-03)

**本库条件推演，以上述历史信息为边界，观察随后数月。** 若私人回购需求旺盛且对手方额度未满，即使短券供给偏少，ON RRP仍能下降；若交易商缩表或基金额度用满，即使利差较高，迁移量也可能不足。需要逐基金资产规模、投资期限及对手方数据验证。2025年第二季度以后的完整配置未取得。

## 来源与覆盖说明

<a id="S-R-MONETARY-09-01"></a>
**S-R-MONETARY-09-01**｜Gara Afonso、Marco Cipriani、Catherine Huang、Gabriele La Spada、Sergio Olivas，*Treasury Bill Supply and ON RRP Investment*，纽约联储，2023-11-29。[原文](https://libertystreeteconomics.newyorkfed.org/2023/11/treasury-bill-supply-and-on-rrp-investment/)。实读基金投资范围、供给历史、政府型相对优质型回归及系数；未重估面板、未阅读全文所链Staff Report。

<a id="S-R-MONETARY-09-02"></a>
**S-R-MONETARY-09-02**｜Erik Bostrom，*Insights from MMF Portfolio Allocations amid Balance Sheet Normalization*，FEDS Notes，2025-03-03。[原文](https://www.federalreserve.gov/econres/notes/feds-notes/insights-from-mmf-portfolio-allocations-amid-balance-sheet-normalization-20250303.html)。实读I—V节，含反向变动取最小值的方法、Figure 2—5相关正文与结论；保密逐笔数据未取得，未作复现。国库券持仓统计与私人回购替代估计分开使用。

<a id="S-R-MONETARY-09-03"></a>
**S-R-MONETARY-09-03**｜Dagmar Chiella、Derrek Grunfelder-McCrank，*OFR’s MMF Monitor Shows Reduced Federal Reserve ON RRP Use*，2025-05-22。[原文](https://www.financialresearch.gov/the-ofr-blog/2025/05/22/ofr-mmfm-shows-reduced-federal-reserve-on-rrp-use/)。实读全文及Figure 3表，数据注明截至4月15日，主要比较一季度末；未下载原始N-MFP文件。所有金额均为季末数。
