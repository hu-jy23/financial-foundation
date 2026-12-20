---
id: C-IR-TIPS
type: concept
title: 美国通胀保值国债TIPS
status: reviewed_seed
draft_author: "/root/full_b014"
model: gpt-6-astra
reasoning_effort: medium
reviewed_by: /root
updated: 2026-12-02
evidence_as_of: 2026-08-05
source_ids: [S-C-IR-TIPS-01, S-C-IR-TIPS-02, S-C-IR-TIPS-03, S-C-IR-TIPS-04, S-C-IR-TIPS-05, S-C-IR-TIPS-06, S-C-IR-TIPS-07, S-C-IR-TIPS-08]
---

# 美国通胀保值国债TIPS

> 执笔：`/root/full_b014`；制作日2026-10-28。发行计划资料截止2026-08-05；动态产品及数据方法页于制作日核读。未取得制作日最新可交易实际收益率。

## 概念定义

美国通胀保值国债（Treasury Inflation-Protected Securities，TIPS）是美国财政部发行的可流通国债，其本金随指定美国消费者物价指数调整，固定票息率作用于调整后的本金，因此美元利息金额也会变化。到期时，完整债券偿还调整后本金与原始面值中的较高者。财政部现行产品页列原始期限为5、10、30年，每半年付息。[S-C-IR-TIPS-01](#S-C-IR-TIPS-01)

“保值”指合同现金流与指定价格指数挂钩。TIPS仍然是[美国国债](%E7%BE%8E%E5%9B%BD%E5%9B%BD%E5%80%BA.md)，其独特之处是将未来名义现金流的不确定性转化为对参考物价指数更稳定的购买力。

## 概念详解

### 本金指数化与半年付息

设原始面值为\(F\)，时点\(t\)的参考物价指数为\(I_t\)，债券基准日的参考指数为\(I_0\)，指数比率为\(q_t\)，年票息率为\(c\)：

\[
q_t=I_t/I_0,\qquad F_t=Fq_t,\qquad C_t=(c/2)Fq_t.
\]

\(F_t\)是当日调整后本金，\(C_t\)是正常半年付息日的美元利息，\(c\)用小数表示。若起息日与原始发行日不同，基准指数依合同使用起息日；续发债沿用既有指数比率。公式描述正常半年期，首期非整半年、应计利息及结算四舍五入另按具体条款处理。[S-C-IR-TIPS-02](#S-C-IR-TIPS-02)

**假设算例：** 面值1,000美元、票息2%，基准参考指数250，某付息日参考指数275，则\(q_t=1.10\)，本金1,100美元，半年利息11美元。如果下个付息日参考指数降为272.5，本金降至1,090美元，半年利息降为10.90美元；票息率仍为2%。本金增加通常以账面本金调整的形式体现，到付息和到期日才按条款付款。

这与浮息债有根本差别。FRN改变参考短期利率所决定的票息率，TIPS保持票息率不变而改变计息本金。通胀回落时要分清“物价仍上涨但速度变慢”和“物价水平下降”：前者一般仍增加本金，只是增速减慢。

### 参考指数的滞后、插值与季节性

TIPS采用美国城市消费者、全项目、未经季节调整的CPI-U。参考CPI取自滞后的月度数据：月初使用第三个此前月份的CPI，月内按相邻月初参考CPI线性插值。例如4月1日参考1月CPI，5月1日参考2月CPI。若4月有30天，则4月第\(d\)日：

\[
I_d=I_{Apr1}+\frac{d-1}{30}(I_{May1}-I_{Apr1}).
\]

这使债券在交易时能够使用已经发布的指数确定近期现金流，也意味着对当下物价冲击存在约三个月的指数化滞后。未经季调指数还有季节模式；短期限TIPS或短期盈亏平衡通胀率尤其需要处理已知CPI和季节性。这里的插值规则核自2004年正式发行规则，现行产品页仍指向CPI指数比率；本轮未逐条重建其后所有法规修订。[S-C-IR-TIPS-02](#S-C-IR-TIPS-02)

### 到期本金下限保护什么

对完整未拆分债券，到期本金为：

\[
M_T=\max(Fq_T,F).
\]

下限保护的是**原始面值**。半年利息仍依当期调整后本金计算。[S-C-IR-TIPS-01](#S-C-IR-TIPS-01)

**假设算例：** 投资者买入面值1,000美元的老TIPS，指数比率1.20，净报价为每100面值对应105，忽略应计利息，支付约1,260美元（\(1,000\times1.20\times1.05\)）。若到期指数比率降到1.10，本金偿付为1,100美元；若降到0.95，则偿付1,000美元。两种情形的偿付都不低于原始面值，却都可能低于购买成本。最终总回报还要加期间票息并考虑税费。

下限相当于嵌入一种到期通缩保护。新券指数比率较接近1，而老券可能已有较多累计通胀，二者触及原始本金下限的距离不同。这是比较新老TIPS相对价格时需要保留的合同差别。

### 实际收益率与票息、持有期回报

市场TIPS收益率是以指数化现金流规则和交易价格计算的实际到期收益率。投资者付出足够高的价格时，实际收益率可以为负，即使票息为正。财政部产品页允许负实际收益率投标，现行票息率最低为0.125%；历史时间线曾记录早期不同票息安排，属于历史制度。[S-C-IR-TIPS-01](#S-C-IR-TIPS-01)、[S-C-IR-TIPS-05](#S-C-IR-TIPS-05)

在忽略指数滞后、税费、通缩下限和再投资差异的单期简化比较中，名义回报与实际回报满足\((1+R_N)=(1+R_R)(1+\pi)\)。例如实际回报2%、相应期间通胀3%，名义回报约5.06%。这是量纲一致的假设算例。

持有期间，若市场要求的实际收益率上升，尚未支付的实际现金流折现值下降。即使本金正在获得通胀调整，出售价格仍可能下跌。近似有\(\Delta P/P\approx-D_R\Delta y_R\)，其中\(D_R\)为实际收益率修正久期（年），\(\Delta y_R\)为年化收益率的小数变化；公式用于小幅平行移动，忽略凸性与指数调整。假设久期8年、实际收益率上升50bp，仅这一价格项约为−4%。因此“通胀高”与“TIPS基金当期赚钱”是两个命题；基金还会换券、维持期限，通常没有单只券那样的统一到期日。

### TIPS收益率的概念分解

Kim、Walsh、Wei的2019年DKW更新把TIPS收益率概念上分为未来平均实际短率、实际期限溢价，以及TIPS相对名义债的流动性成分。长期持有者仍承担实际利率变化，市场流动性差时还会要求额外补偿。各成分依赖模型估计。[S-C-IR-TIPS-03](#S-C-IR-TIPS-03)

因此，同期限名义国债收益率减TIPS收益率得到的盈亏平衡通胀率，包含预期通胀、通胀风险补偿和相对流动性影响。在该模型约定下，TIPS流动性溢价上升会提高TIPS收益率，反而压低两者差额。完整分解见[通胀补偿的定价分解](../20_mechanisms/通胀补偿的定价分解.md)；本页只说明TIPS作为被观察资产的性质。

## 观测与数据口径

首先保存具体CUSIP、结算日、原始面值、票息、基准参考CPI、当日指数比率、应计利息、剩余期限与实际收益率。市场净报价、乘上指数比率后的美元价值、含应计利息的结算金额是不同数字。

其次区分单券、平价实际收益率与拟合零息实际曲线。美联储GSW研究序列从1999年提供拟合TIPS曲线和通胀补偿，通常每周更新；它是工作人员研究产品，历史值可能随输入及方法修改。该页明确2022年7月更新曾修订此前估计。[S-C-IR-TIPS-04](#S-C-IR-TIPS-04)

税务与投资者所在地有关。TreasuryDirect指出，美国联邦税可能在每年对利息及本金变动产生影响，而本金增值当年可能不以现金支付；这会改变应税账户的现金安排。本页只保存这一产品特征，特定投资者的税后收益未计算。[S-C-IR-TIPS-01](#S-C-IR-TIPS-01)

## 本对象的历史与预期

### 1997—2010：产品建立、期限调整和负收益率

财政部历史时间线记录，1997-01-29举行首只通胀指数证券拍卖，为十年期；1997年引入五年期，1998年开始三十年期。发行期限后来多次调整：2004年引入二十年期并恢复五年期；2009年宣布停止二十年期并在2010年2月重新发行三十年期。这说明今天5／10／30年的组合是制度演进结果。[S-C-IR-TIPS-05](#S-C-IR-TIPS-05)

2010-10-25，一次**约100亿美元五年TIPS续发**首次以负中标收益率结束。财政部当日结果表列CUSIP为912828MY3、剩余期限4年6个月，最高中标实际收益率**−0.550%**，票息仍为**0.500%**；未指数调整价格为每100面值**104.749175**，按1.00725指数比率调整后为**105.508607**，应计利息另计。这是负实际收益率、正票息与溢价购买可以并存的实际例子。发行结算日为2010-10-29，到期日为2015-04-15；本轮未取得拍卖前调查。[S-C-IR-TIPS-05](#S-C-IR-TIPS-05)、[S-C-IR-TIPS-08](#S-C-IR-TIPS-08)

### 2008—2009的压力与2019年研究解释

Kim等2019年回顾认为，TIPS推出初期与2008—2009金融危机期间，相对流动性成分较高；后一期投资者更偏好流动性更好的名义国债。其更新估计用1983年1月至2018年5月的名义收益率和调查等数据。该分析提供“价差下降未必全是通胀预期下降”的竞争解释，本页未复算模型或给出危机贡献的基点数。[S-C-IR-TIPS-03](#S-C-IR-TIPS-03)

### 2025年4月：指数化债券也会遭遇交易摩擦

Perli于2025-05-09讲话称，4月初TIPS及较长期老券的指示性买卖价差迅速扩大、约翻倍，随后部分恢复；DKW模型估计的短期限TIPS流动性溢价一周内约上升**30bp**。这个30bp是特定模型中流动性成分的变化。该记录来自5月回顾。[S-C-IR-TIPS-06](#S-C-IR-TIPS-06)

### 2026年8月：发行者的计划与本库条件判断

财政部2026-08-05公告计划保持当季TIPS拍卖规模：8月三十年续发**80亿美元**，9月十年续发**190亿美元**，10月五年新发**260亿美元**。它们是不同日期、期限和新发／续发身份的计划数，各自单列。本轮未核后续三次全部拍卖结果。[S-C-IR-TIPS-07](#S-C-IR-TIPS-07)

**本库条件推演，2026-10-28整理：** 未来数月若物价指数继续上涨，条款会提高相应滞后窗口的本金；若同时实际收益率上升，长期TIPS的市价仍可能下降。若市场成交恢复而其他定价成分不变，相对流动性补偿回落可能压低TIPS收益率、抬高测得的通胀补偿，尽管真实通胀信念未变。更新判断需分别观察CPI指数比率、期限一致的实际曲线与流动性指标。上述是条件分析。

## 涉及的关系

- [通胀补偿的定价分解 R-MEAS-BEI](../20_mechanisms/通胀补偿的定价分解.md)：TIPS提供实际现金流的市场报价，其流动性与期限风险成分影响名义／实际价差的解释。
- [黄金的机会成本机制 R-GOLD-REALRATES](../20_mechanisms/黄金的机会成本机制.md)：TIPS收益率常用于观察长期实际替代回报，但其中还含有实际期限溢价与流动性成分；本对象是测量载体，机制中[实际利率](%E5%AE%9E%E9%99%85%E5%88%A9%E7%8E%87.md)承担经济变量角色。

## 来源与待补问题

- <a id="S-C-IR-TIPS-01"></a>**S-C-IR-TIPS-01**：美国财政部TreasuryDirect，[*Treasury Inflation-Protected Securities (TIPS)*](https://www.treasurydirect.gov/marketable-securities/tips/)，动态页，2026-10-28核读概述、At a Glance、Inflation保护与调整、税务说明，只作条款来源。
- <a id="S-C-IR-TIPS-02"></a>**S-C-IR-TIPS-02**：美国财政部，[*Sale and Issue of Marketable Book-Entry Treasury Bills, Notes, and Bonds—Plain Language Uniform Offering Circular; Final Rule*](https://www.treasurydirect.gov/files/laws-and-regulations/07-28-2004-final-rule.pdf)，2004-07-28，31 CFR Part 356。读Appendix B I.B.1—3、5及III指数比率／结算公式，PDF页17—18、20—21相关部分；三栏文本交错处按公式和段落补读。另读财政部[Summary of Marketable Treasury Inflation-Protected Securities](https://treasurydirect.gov/laws-and-regulations/auction-regulations-uoc/inflation-protected-securities/)全文，核CPI-U、到期下限与税务；该页回顾1997年条款。历史规则用于指数化算法；旧拍卖限额与票息设置属历史信息，现行制度只以已读条款描述。
- <a id="S-C-IR-TIPS-03"></a>**S-C-IR-TIPS-03**：Don Kim、Cait Walsh、Min Wei，[*Tips from TIPS: Update and Discussions*](https://www.federalreserve.gov/econres/notes/feds-notes/tips-from-tips-update-and-discussions-20190521.html)，2019-05-21。读§1—2、公式1—4、样本说明；未复算模型；§3相关性表按相关关系记录。
- <a id="S-C-IR-TIPS-04"></a>**S-C-IR-TIPS-04**：美联储，[*TIPS Yield Curve and Inflation Compensation*](https://www.federalreserve.gov/data/tips-yield-curve-and-inflation-compensation.htm)，方法页最后更新2022-07-29，2026-10-28核读说明、修订提示与Q&A全文；未下载当日完整曲线，也未取得实时历史版本。
- <a id="S-C-IR-TIPS-05"></a>**S-C-IR-TIPS-05**：TreasuryDirect，[*Timeline of Treasury Inflation-Protected Securities (TIPS)*](https://treasurydirect.gov/research-center/timeline/tips/)，动态历史页，2026-10-28读1997—2010全部条目。其2004年票息描述为历史制度，现行产品页另列。
- <a id="S-C-IR-TIPS-06"></a>**S-C-IR-TIPS-06**：Roberto Perli，[*Recent Developments in Treasury Market Liquidity and Funding Conditions*](https://www.newyorkfed.org/newsevents/speeches/2025/per250509)，2025-05-09；实际读市场流动性段及DKW估计、回购讨论；未取得图表及模型实时底层数据。
- <a id="S-C-IR-TIPS-07"></a>**S-C-IR-TIPS-07**：Brian Smith／美国财政部，[*Quarterly Refunding Statement*](https://home.treasury.gov/news/press-releases/sb0590)，2026-08-05；TIPS Financing及相关发行计划全文，未核其后三次拍卖结果。

- <a id="S-C-IR-TIPS-08"></a>**S-C-IR-TIPS-08**：美国财政部，[*Treasury Auction Results, 4-Year 6-Month TIPS*](https://www.treasurydirect.gov/instit/annceresult/press/preanre/2010/R_20101025_3.pdf)，2010-10-25；一页结果全文及脚注。最高中标收益率、票息、价格、指数比率与结算日期均已核，未取得事前调查。

具体缺口：未提取最新单券实际收益率及报价、2010首次负收益率拍卖的事前调查、2025压力期实时DKW版本，以及2026年8—10月计划的逐次实现数据。基础现金流可由已核条款解释；涉及当时预期与价格归因的结论应等待这些证据。
