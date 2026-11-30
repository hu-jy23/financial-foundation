# 本批33篇：制作与审阅

用户选定图片排序前63篇中尚未制作的33篇，范围见SELECTION.md；包括旧日期与旧机构限额曾跳过的文章，不重新筛掉。每篇一位继承主agent完整上下文的作者；独立审阅后交同一作者返修。主agent负责跨篇取舍、三方合并及通读复核。正式graph保持不变；只在本工作区形成可审阅成品。当前分支还有其他工作的未提交修改，禁止切分支、覆盖它们或擅自提交。

## 必读

先读仓库AGENTS.md、README.md、graph/00_start/README.md、PROJECT_PLAN.md、AUTHORING_STANDARD.md、NODE_SELECTION_GUIDE.md、CONVERSATION_MEMORY.md、形成记录、EVENT_SOURCE_GUIDE.md、REVIEW_CHECKLIST.md及相关模板；材料制作再读materials/wallstreetcn/维护/ARTICLE_AUTHORING_CHARTER.md、docs/REPORT_STANDARD.md，以及上一批workspaces/wallstreetcn_scaling/revision/GUIDE.md的审阅原则。了解现行repo与相关成品。

本批是source方向的继续制作，另一个node_depth纵深试点尚未接入，不将其草稿当正式知识。样例表达判断原则，不照抄章节模板。

## 当前知识

current_index.json是本批已采纳条目的机器目录；decisions.json是跨篇裁决。overlay/<图内相对路径>存在则读最新overlay，否则读正式graph中的同路径。查重同时搜索两处，保留已有稳定ID、其他篇贡献、旧作者与较晚证据。新材料为更早日期时在其历史位置补入，不降低整页资料截止。所有图内链接按未来graph/<相对路径>计算，不按临时draft目录计算；原文及图片直接引用materials。

## 作者第一轮：提案

通读指定article.md及metadata，亲自逐张看全部图片（推广图识别后不进入知识正文），不要只看缩略图/OCR。先列重要概念、关系、具体主体，核对现图，抓文章要解释的变化与经济过程。写articles/<ID>/proposal.json和proposal.md：重要知识及其作用、拟复用/新增/更新位置、核心解释段落、实质增量、来源、候选ID/类型/父项、图表核读重点。不要凑新节点或统一篇数。完成提案后通知主agent，等待取舍再写全文。

## 作者第二轮：全文

只写articles/<ID>/drafts/<图内相对路径>，不得覆盖overlay、正式graph或目录。先将所读待改文件完整保存articles/<ID>/base.json（路径→文本；新增文件不进base）。按主agent裁决制作完整正文、必要旧页局部更新、完整事件与Source。基本定义和作用过程需要充分解释；一个主维护位置，其他位置有有意义的短解释及定位。保留实际使用的重要数值，详细全表/校勘集中Source；事件选择支持理解的图，Source可直达所有原图。不得把有用解释删成空壳。

Source记录实际核读及补核范围，不把搜索摘要当全文，不冒称读到原报告、合同或底层；重要制度与事实必要时定向查原始来源。对新闻观点保留作者归属；不靠prior补历史事实。教材专用toy model不注册成通用知识。金融预测落到主体、信息边界与原期限，本库后补检验注明2026-11-18，给可区分解释的新观察和竞争解释，不机械为每篇安排同样的季度窗口。

交delivery.json：article_id,title,summary,files,coverage。draft_path必须相对本篇articles/<ID>/目录，例如drafts/10_concepts/名称.md。files每项path,draft_path,operation(new/update),id,type(concept/mechanism/analysis_note/source_note),entry_kind(concept/subconcept/relation/subrelation/event/source),title,why；与YAML一致的父项及关系字段亦列出。新ID采用C-WS-<ID>-<短名>或R-WS-<ID>-<短名>，由主agent批准；事件E-WS-<ID>，来源S-WS-<ID>。coverage为知识去向，单位置用path，多位置用paths数组，不能用分号拼假路径。另交review.md：具体新建/修改、图读及未核范围。保留署名，当前作者/editor真实填写；模型与档位未核则inherited_unverified。

## 审阅与返修

独立审阅者重新看原文、metadata、全部原图及交付正文，检查解释主线、主体付款和风险、重要基本知识、实际父子关系、数字单位分母窗口、图文矛盾、跨页重复、历史与后来信息及可区分解释的检验。尤其表格逐行核对并重算：总量相符仍可能有相互抵消错录。好内容保留，不凑意见。只写articles/<ID>/audit.md/json，不直接改稿或另启agent。

作者读audit后返修自身drafts及delivery，另交revision.md逐条回应；无需修改的页不机械重写。返修失败可弃稿，不建立缺口或失败任务池。主agent最后通读、合并、去重并校验。

## 报告与协调

报告相对固定baseline.json中Git提交制作正文diff：整篇新建及新增段落绿色，改写文字橙色，删除/替换前内容红色默认折叠，未改正文原色；标题不因整页有编辑就标新建。明确操作及类型，子项显示父项。知识MD不混入颜色标注、模型档位/制作过程说明。

任何agent不得自行启动subagent或改正式graph、原始材料、其他文章稿。跨篇同名/新父项/结构问题先报主agent。工作进度由主agent简记LOG.md，不堆流水线套话。

图目录等文本替换使用特异占位符（如@@FIG_DIR@@），避免全局替换ASSET之类通用词破坏C-ASSET-GOLD等稳定ID；交付校验同时覆盖事件关联ID。

新对象实际承担某逻辑的案例或条件检验时，同步该逻辑及总node_ids、可读关联入口和delivery；普通提及不机械入组。

批次完成后，交付清单的draft_path转向../../overlay/中的最终正文；移除逐篇drafts、base.json与临时合并覆盖文件。固定Git基线、贡献来源校验及审阅/返修记录保留，正式graph仍按原校验值检查。
