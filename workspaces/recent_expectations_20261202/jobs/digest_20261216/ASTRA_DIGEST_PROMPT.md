请帮我在仓库 `D:\Study\投资&价值投资\小毕设\financial_foundation_20261020\wt-recent`（WSL 路径 `/mnt/d/Study/投资&价值投资/小毕设/financial_foundation_20261020/wt-recent`）中，作为 **6.3-Astra** 独立完成本次 `2026-12-14 ~ 2026-12-16` 的 **Daily Digest（管线 A + 管线 B 全量 6 份任务）**，用于与 Hydrogen 做同题盲测对比（重点比较信息保真度、防旧预期回流、一阶归属准确度与零“GPT 味”文风）。

一、严格边界（非常重要）
1. **只允许在 `workspaces/recent_expectations_20261202/jobs/digest_20261216/out_astra/` 目录内新建和写入 6 个输出文件**；
2. **严禁修改 `graph/`、`workspaces/live_eval_20261214/store/`、`out_hydrogen/` 或仓库内其他任何文件**（也不要查看 `out_hydrogen/`，保持盲测独立性！）；
3. 可以只读查看 `graph/00_start/catalog_index.json`、`graph/50_recent/nodes/*.jsonl`、`graph/50_recent/claims/*.jsonl`、`graph/50_recent/expectations/*.jsonl` 以及 `workspaces/recent_expectations_20261202/jobs/deep_read/analyst_memory.md`，用于核对 305 个合法中文节点名与防旧预期回流。

二、需要逐一完成的 6 份任务（请严格按照每份提示词文件的格式、Schema 与零 GPT 味禁令执行）
1. **管线 A（2026-12-14 ~ 2026-12-16 日更事件消化）**：
   - 读取提示词：`workspaces/recent_expectations_20261202/jobs/digest_20261216/pipeline_a/prompt.md`
   - 输出写入：`workspaces/recent_expectations_20261202/jobs/digest_20261216/out_astra/pipeline_a.md`
2. **管线 B（20 篇新 VIP 深度研报，分 5 个 4 篇小批次精读，逐批独立完成防压缩丢失）**：
   - 批次 1：读 `workspaces/recent_expectations_20261202/jobs/digest_20261216/pipeline_b/batches/batch_01_prompt.md` 及其所列 4 篇 `articles/*.md` → 写入 `workspaces/recent_expectations_20261202/jobs/digest_20261216/out_astra/pipeline_b_batch_01.md`
   - 批次 2：读 `batch_02_prompt.md` 及对应 4 篇正文 → 写入 `out_astra/pipeline_b_batch_02.md`
   - 批次 3：读 `batch_03_prompt.md` 及对应 4 篇正文 → 写入 `out_astra/pipeline_b_batch_03.md`
   - 批次 4：读 `batch_04_prompt.md` 及对应 4 篇正文 → 写入 `out_astra/pipeline_b_batch_04.md`
   - 批次 5：读 `batch_05_prompt.md` 及对应 4 篇正文 → 写入 `out_astra/pipeline_b_batch_05.md`

三、核心质量红线（评测重点）
- **零 GPT 味**：所有 JSONL 展示字段（`gist`、`node_note`、`thesis`、`expected`、`priced_in`、`condition`、`expected_impact` 等）只写自然、直接、能上财经报纸的正面中文；严禁防御性否定尾巴（`不能据此/尚不足以/不代表/不等于/不等同于/不能由此/不外推/不推定/须逐家/仍待验证/需持续观察`）、严禁过程审计语（`已打开/所开研报/不挂接/留空/未将…写成/不声称/本文/本批`）、严禁裸 URL 与 `主导：/博弈中：` 冗余前缀。口径说明一律放代码块外的「核验手记」。
- **单行合法 JSON**：每个 `jsonl:*` 代码块内每行必须是一条可 `json.loads()` 的完整单行 JSON，字段名严格匹配提示词 Schema（尤其 `EXPECTATIONS` 的 `source_date`、`source` 对象及 4 类型各自的必填字段）。
- **防旧预期回流与保真度**：先核对目标节点既有 `nodes/*.jsonl` 与 `expectations/*.jsonl`；不跨机构拼接区间端点、不把独立 OR 风险捆成 AND、不把模型假设写成成本线。

全部 6 个文件写完后，请汇报每份文件的产出条数（`SHOCKS / NODE_ENTRIES / CLAIMS / EXPECTATIONS / SLOW_UPDATES / PROPOSALS`）即可，不要执行 `commit` 或修改图谱。
