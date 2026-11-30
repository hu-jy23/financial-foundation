import fs from 'node:fs';
import path from 'node:path';

export const sourceNames = {
  T1: ['综合宏观', 'Carlin & Soskice · Macroeconomics: Institutions, Instability, and Inequality', '2024 选定版'],
  T2: ['货币、银行与金融市场', 'Cecchetti & Schoenholtz · Money, Banking and Financial Markets', '实际使用：第 6 版 ISE，©2021'],
  T3: ['公司金融', 'Berk & DeMarzo · Corporate Finance', '选定：第 6 版，©2024'],
  T4: ['固定收益', 'Tuckman & Serrat · Fixed Income Securities', '选定：第 4 版，2022'],
  T5: ['资产定价', 'John Y. Campbell · Financial Decisions and Markets', '选定：2018'],
  T6: ['国际宏观', 'Schmitt-Grohé、Uribe、Woodford · International Macroeconomics: A Modern Approach', '2022 · 已取得第 1–15 章 Slides'],
  T7: ['中国经济', 'Barry Naughton · The Chinese Economy: Adaptation and Growth', '选定：第 2 版，2018'],
  I1: ['制度配读', 'Bindseil & Fotia · Introduction to Central Banking', '2021 · 附第 3 章官方勘误'],
  I2: ['制度配读', 'Amstad、Sun、Xiong 编 · The Handbook of China’s Financial System', '2020 · 部分章节'],
  D1: ['官方校准', '2025 SNA、BPM7 与目标数据系列的方法说明', '标准版本与实际数据采用口径分别记录'],
  D2: ['官方校准', '美欧货币政策与美元利率市场制度', 'Fed、NY Fed、ECB 原文组合'],
  D3: ['官方校准', '中国货币、财政与地产融资制度', '央行、财政部、开发贷规则与 IMF 参照'],
  R1: ['机制专题', 'Claudio Borio · The financial cycle and macroeconomics', '选定：2014 正式版；已取得 2012 BIS 工作稿'],
  R2: ['机制专题', 'Richard Koo · The world in balance sheet recession', '2011 · 19 页文章'],
  R3: ['机制专题', 'Avdjiev、Bruno、Koch、Shin · The Dollar Exchange Rate as a Global Risk Factor', '选定：2019 正式版；已取得 2018 BIS 工作稿'],
  R4: ['机制专题', 'Bernanke & Blanchard · What Caused the US Pandemic-Era Inflation?', '选定：2025 正式版；已取得 2023 会议稿'],
  R5: ['机制专题', 'John H. Cochrane · The Fiscal Theory of the Price Level', '2023 · 已取得公开选章、附录与勘误'],
  R6: ['机制专题', 'Klein & Pettis · Trade Wars Are Class Wars', '2020；2021 平装'],
};

// A reviewed progress snapshot, distinct from live catalog totals and acquisition files.
// Update these phase judgements when a new production batch is actually accepted.
export function projectProgress(content) {
  const { root, repo } = content, outer = path.dirname(repo);
  const definitions = {
    plan: ['整体规划与研究思想', path.join(root, '00_start/PROJECT_PLAN.md')],
    concepts: ['概念样例来源登记', path.join(root, '40_sources/SOURCES_CONCEPTS.md')],
    fiscal: ['国债供给来源登记', path.join(root, '40_sources/SOURCES_FISCAL.md')],
    gold: ['黄金来源登记', path.join(root, '40_sources/SOURCES_GOLD.md')],
    course: ['宏观课程课件阅读记录', path.join(root, '40_sources/S-COURSE-MACRO-20250330.md')],
    batches: ['T1／T2 正式接入记录', path.join(root, '40_sources/STEP1_T1_T2.md')],
    shortlist: ['旧材料清单与历史预期路线', path.join(root, '40_sources/ACQUISITION_SHORTLIST.md')],
    list: ['新 LIST：选定教材与配读路线', path.join(root, '40_sources/新LIST.md')],
    acquisition: ['材料取得范围', path.join(repo, 'materials/textbooks/README.md')],
    pilot: ['A1／A3／A6 试点报告', path.join(repo, 'workspaces/step1_pilot/PILOT_REPORT.md')],
    ppt: ['T6 Slides 流程试走', path.join(repo, 'workspaces/step1_books/ppt_pipeline_probe/FINDINGS.md')],
    pipeline: ['当前制作流程', path.join(repo, 'workspaces/step1_books/PIPELINE_REVIEW.md')],
    step2: ['Step2正式采用范围', path.join(root, '40_sources/STEP2_WALLSTREET_30.md')],
    step2log: ['Step2进度日志', path.join(repo, 'docs/STEP2_LOG.md')],
    charter: ['新闻制作纲领', path.join(repo, 'materials/wallstreetcn/维护/ARTICLE_AUTHORING_CHARTER.md')],
    log: ['Step1 进度日志', path.join(repo, 'docs/STEP1_LOG.md')],
  };
  const documents = Object.entries(definitions).map(([id, [title, file]]) => ({ id, title, available: fs.existsSync(file) }));
  const manifestPath = path.join(repo, 'materials/textbooks/manifest.json');
  const manifest = fs.existsSync(manifestPath) ? JSON.parse(fs.readFileSync(manifestPath, 'utf8')) : { groups: [] };
  const sources = manifest.groups.map(group => {
    const [category, fullTitle, edition] = sourceNames[group.id] || ['其他', group.directory, ''];
    const title = fullTitle.includes(' · ') ? fullTitle.split(' · ').slice(1).join(' · ') : fullTitle;
    const status = group.id === 'T1' || group.id === 'T2' ? '已入库' : group.id === 'T6' ? '流程试走' : group.id === 'I1' ? '局部试点' : group.files.length ? '已收集' : '待取得';
    const scope = group.id === 'T1' ? '导言及第 1–18 章、章内附录和章末材料；15 个阅读单元。印刷 1–924／PDF 37–960。'
      : group.id === 'T2' ? '第 1–23 章及章内附录、专栏和章末材料；21 个阅读单元。印刷 1–672／PDF 36–707。未使用清单中的 2024 Release。'
      : group.id === 'T6' ? '2026-11-04 浏览 15 讲、797 页文字预览，重点回读并核看 4 张图；尚未正式制作或接入条目。'
      : group.id === 'I1' ? '早期以旧编号 A1 第 3 章及勘误，配合旧 A6 试验跨教材整合；临时试点未计入 T1／T2 入库成果。'
      : '尚未开展本轮系统阅读与批量接入；此前抽读、版本核查等范围以原始记录为准。';
    const files = group.files.map(entry => {
      let url = null;
      try { url = content.resource(path.join(repo, 'materials/textbooks', group.directory, entry.file)).url; } catch {}
      return { name: entry.file, scope: entry.scope || '', pages: entry.pages || null, url };
    });
    return { id: group.id, category, title, edition, status, scope, acquisition: group.status || '', files, documents: ['T1', 'T2'].includes(group.id) ? ['batches'] : group.id === 'T6' ? ['ppt'] : group.id === 'I1' ? ['pilot'] : ['list', 'acquisition'] };
  });
  const stages = [
    { id: 'step0', number: '00', title: '原型与思想对齐', status: '已完成', aim: '从 GPT prior 出发，经用户细调样例，把知识组织方式和判断原则具象化，再扩展为能够承接教材的 toy graph。',
      design: ['精调 1–2 篇样例，明确对象页与机制页各自承担什么解释职责。', '将样例中的判断原则写入说明系统，供后续 agent 理解和迁移。', '适度扩展为原型；后续材料可以纠正、拆分、合并或重组其内容与结构。'],
      result: '完成 163 个 Concept、71 个 Mechanism，共 234 个原型节点；样例、筛选过程和制作原则已保存。',
      boundary: '这一阶段以 prior 与对话校准起步，包含局部外部查证；教材层面的系统校正由 Step1 继续承担。',
      sources: [
        { title: 'human evaluation逐篇反馈', usage: '确定项目目的、知识单位、解释深度与写作判断。', status: '已使用', documents: ['plan'] },
        { title: '实际利率与期限溢价的样例来源', usage: 'TreasuryDirect、FRED／H.15、美联储研究、期限溢价模型等；具体已读位置见登记。', status: '已使用', documents: ['concepts'] },
        { title: '国债供给与黄金的样例来源', usage: '财政部与 FOMC 公告、美联储研究、Chicago Fed、黄金研究与需求报告等，服务历史、机制和预期校准。', status: '已使用', documents: ['fiscal', 'gold'] },
      ], documents: ['plan', 'concepts', 'fiscal', 'gold', 'course'] },
    { id: 'step1', number: '01', title: '以高质量材料校正基础', status: '进行中', aim: '连续阅读教材、系统课程和高质量长文，检验原型，并按真实增量修订基础认识和结构。',
      design: ['先确认材料版本、取得范围和章节依赖，再划分完整阅读单元；篇幅不决定产量。', '教材每单元先交两份最优候选，筛选后写全文；PPT 流程试走后改为按实质价值提交，不固定两份。', '制作与筛选审阅分别负责，均读取 Step0 思想文件；比较现有全库后判断新增、更新、纠错或结构调整。', '优先保留贴近现实的定性解释；教材特有的 toy model 默认排除，例外按三名完整上下文 agent 讨论。', '通过者入库并同步目录、索引与引用。必要返修一次；不合格弃掉，不保留缺口队列、逐章阅读地图或弃稿档案。'],
      result: 'T1／T2 本轮：36 个阅读单元、72 份候选、29 份保留、43 份弃用；整合为 23 个目标页，其中 6 个新增、17 个更新。T6 已进行流程试走，尚未正式入库。',
      boundary: 'T1／T2 本轮完成不代表整个 Step1 结束；教材引用的原始论文未逐篇独立复核，既有页的旧来源也未全部重新验证。',
      sources: [
        { title: 'Macroeconomics: Institutions, Instability, and Inequality', usage: '导言与第 1–18 章，15 个单元；已筛选、审阅并正式接入。', status: '已入库', documents: ['batches'] },
        { title: 'Money, Banking and Financial Markets', usage: '第 1–23 章，21 个单元；实际使用版本与新 LIST 的 2024 Release 分别记录。', status: '已入库', documents: ['batches'] },
        { title: 'Introduction to Central Banking', status: '临时试点', documents: ['pilot'] },
        { title: 'The Economics of Money, Banking, and Financial Markets', status: '临时试点', documents: ['pilot'] },
        { title: 'International Macroeconomics: A Modern Approach（课件）', usage: '旧 A3 在新清单中对应 T6。15 讲文字预览及重点图文试走，用于调整 PPT 制作规则。', status: '流程试走', documents: ['ppt'] },
      ], documents: ['batches', 'pipeline', 'ppt', 'pilot', 'list', 'acquisition', 'log'] },
    { id: 'step2', number: '02', title: '时间线与具体预期', status: '首批30篇已接入', aim: '把新闻、事件、署名分析、调查和原始公告接到概念与机制上，形成可以回看和修正判断的时间维度。',
      design: ['确定具体主体、对象、形成时点、公开时点、预测期限和成立条件。', '在当时可知信息下记录判断与所用机制；新信息和后来结果按日期追加。', '比较此前判断、新信息和修正，保留成功、失败、方向正确但解释错误的案例。', '区分历史主体判断、市场隐含量、模型估计与本库条件推演；调查预测的期限和结果口径保持一致。', '与 Step1 交叉推进：教材案例可以进入时间线，事件研究也可以触发基础知识重组。'],
      result: '30篇新闻完成制作、独立审阅及返修，新增35个节点、更新45个原有节点，接入30篇事件分析和30份来源记录。现行194个对象、81个机制，共275节点。',
      boundary: '首批接入不代表Step2完成。事件中的机构判断、证据截止和后来补充分别保留；两轮早期评测仍使用240节点固定快照，未重跑。',
      sources: [{ title: '华尔街见闻', status: '已采用30篇', documents: ['step2'] }], documents: ['step2', 'step2log', 'charter', 'plan'] },
  ];
  return {
    data: { reviewedOn: '2026-11-16', current: 'Step2 · 30篇新闻完成审阅并接入，现行275节点', counts: { concepts: content.nodes.filter(n => n.type === 'concept').length, mechanisms: content.nodes.filter(n => n.type === 'mechanism').length, relations: content.edges.length, events: content.documents.filter(n => n.type === 'event').length, newNodes: 35, updatedNodes: 45 }, stages, sources, documents,
      principles: ['Toy graph 暂定，教材可以改写内容与结构。', 'Alignment 保存目的与判断原则，样例用于具象化与校准。', '按实际增量选材，下载、抽读、精读与正式接入分别记录。'],
      next: ['继续按文章开展知识增量制作、独立审阅与跨篇整合。', '积累同一主体的后续观察，比较历史判断、新信息与后来结果。', 'Step1继续按材料依赖校正基础，Step3教师PPT测试另行开展。'],
      later: 'Step3：用教师 PPT 检验覆盖、解释与事件分析能力；此前已用的课件部分需单独注明。',
      note: '阶段判断是截至复核日的人工进度记录；节点总量随当前知识库读取，文件取得状态读取材料登记。旧 A／B／C／D 编号与新 T／I／D／R 编号分属不同清单。Step0 来源列出主要样例登记，其余条目的实际引用见各页正文。' },
    readDocument(id) {
      const record = definitions[id];
      if (!record || !fs.existsSync(record[1])) return null;
      const [title, file] = record;
      return content.render({ id: `project-${id}`, title, file, content: fs.readFileSync(file, 'utf8').replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/, ''), metadata: {}, type: 'project_document', summary: '', scope: '' });
    },
  };
}
