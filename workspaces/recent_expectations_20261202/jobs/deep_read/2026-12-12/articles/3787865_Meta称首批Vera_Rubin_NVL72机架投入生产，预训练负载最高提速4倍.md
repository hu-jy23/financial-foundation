# Meta称首批Vera Rubin NVL72机架投入生产，预训练负载最高提速4倍

- ID: `3787865`｜时间: `2026-12-11 10:26 BJT`｜类型: [免费]｜频道: `shares, enterprise, tmt`｜字数: 1412
- 链接: https://wallstreetcn.com/articles/3787865

Meta表示其首批英伟达Vera Rubin NVL72机架已投入生产，并在模拟预训练负载上测得最高4倍的吞吐提升。

12月10日，Meta在社交平台X发文称，其首批英伟达 Vera Rubin NVL72机架已投入生产。

Meta表示，公司与英伟达合作，
利用PyTorch原生训练平台TorchTitan针对Vera Rubin优化PyTorch，使模拟Muse Spark Open预训练的负载提速4倍。

在推理侧，Meta援引SemiAnalysis AgentX的数据称，
单个Vera Rubin NVL72机架在Muse Spark Open上达到每秒1000万token
。英伟达官方X账号随后转发了旗下AI基础设施账号对Meta的祝贺。

4倍提速拆分：一半来自GB300软件优化

根据Meta与英伟达联合发布的PyTorch博客，上述4倍提速以英伟达 GB300 NVL72上的初始MXFP8基线为起点。

双方团队针对Muse Spark Open预训练负载协同优化TorchTitan后，
先使GB300 NVL72本身的吞吐翻倍（2倍），随后在Vera Rubin NVL72上进行的进一步优化再带来2倍提升，两者叠加形成合计4倍的加速。

从测试条件看，该基准并非纯粹的硬件同口径对比。
PyTorch博客显示，测试在单机架64颗GPU上进行，序列长度为32K，每步约210万token，测量的是短时基准运行的稳态吞吐。

不同精度下的表现也存在差异。
在MXFP8精度下，单机架Vera Rubin NVL72上的TorchTitan每GPU训练吞吐最高达到GB300 NVL72初始基线的4倍；而在BF16精度下，这一比例约为3倍。

双方在博客中表示，目前公布的仍属早期结果，后续软件优化还将继续提升性能。

硬件互联与单机架8160亿参数容量

在系统架构层面，PyTorch博客披露，Vera Rubin NVL72通过NVLink 6在单一NVLink域内连接72颗Rubin GPU和36颗Vera CPU，单颗GPU带宽达3.6TB/s，整机架总带宽达260TB/s。

针对混合专家（MoE）模型对通信带宽的高要求，
高带宽互联有助于减少专家调度对关键路径的制约。

此外，Vera Rubin NVL72通过NVLink-C2C连接Vera CPU与GPU，使优化器状态能够卸载至CPU内存，从而让一个8160亿参数的模型完整放入单个机架中。

生态开放方面，Meta与英伟达表示，PyTorch和TorchTitan的相关改进已经合并至上游代码，模型权重与训练代码均已开放。

Meta PyTorch工程总监Jana van Greunen在博客中称，
与英伟达合作将Muse Spark Open预训练方案引入Vera Rubin，表明开放技术栈已为下一代AI基础设施做好准备。

英伟达AI及HPC框架与库副总裁Ujval Kapasi则表示，开放模型需要能够跟上最新硬件步伐的开放工具，这些早期结果只是开始。

风险提示及免责条款

          

            市场有风险，投资需谨慎。本文不构成个人投资建议，也未考虑到个别用户特殊的投资目标、财务状况或需要。用户应考虑本文中的任何意见、观点或结论是否符合其特定状况。据此投资，责任自负。
