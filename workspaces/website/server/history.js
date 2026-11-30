import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { execFileSync } from 'node:child_process';

const labels = { concept: '概念／对象', mechanism: '关系／机制' };
export function loadHistory(content, configuredRoot) {
  // Frozen historical evidence lives in Git; no old project checkout is maintained.
  const ref = 'de699d21c711f6e97c4c645311a6d7b775873046';
  const prefix = 'legacy_versions/financial_foundation_v5/';
  const configured = configuredRoot || process.env.GRAPH_HISTORY_ROOT;
  const root = configured ? fs.realpathSync(configured) : '/__history__/financial_foundation_v5_20261025-2/financial_foundation_v5';
  const files = new Map();
  if (!configured) {
    const rows = execFileSync('git', ['-C', content.repo, 'ls-tree', '-rz', ref, '--', prefix], { maxBuffer: 20e6 }).toString().split('\0').filter(Boolean).map(line => { const [meta, name] = line.split('\t'); return { hash: meta.split(' ')[2], name: name.slice(prefix.length) }; }).filter(r => /\.(md|json)$/.test(r.name));
    const blobs = execFileSync('git', ['-C', content.repo, 'cat-file', '--batch'], { input: rows.map(r => r.hash).join('\n') + '\n', maxBuffer: 30e6 });
    let offset = 0;
    for (const row of rows) { const newline = blobs.indexOf(10, offset), length = Number(blobs.subarray(offset, newline).toString().split(' ')[2]); files.set(row.name, blobs.subarray(newline + 1, newline + 1 + length).toString()); offset = newline + length + 2; }
  }
  const exists = file => configured ? fs.existsSync(file) : files.has(path.relative(root, file));
  const hash = crypto.createHash('sha256'), inputs = new Map();
  const read = relative => {
    if (!inputs.has(relative)) { const text = configured ? fs.readFileSync(path.join(root, relative), 'utf8') : files.get(relative); if (text === undefined) throw Error('Missing historical document: ' + relative); inputs.set(relative, text); hash.update(relative).update(text); }
    return inputs.get(relative);
  };
  const json = relative => JSON.parse(read(relative));
  const final = json('00_start/catalog_index.json');
  const original = json('50_reviews/history/catalog_before_v5_selection.json');
  const beforeMechanisms = json('50_reviews/history/catalog_before_mechanism_selection_20261025.json');
  const concepts = json('50_reviews/CONCEPT_SELECTION_349.json');
  const baseline = json('50_reviews/history/SELECTION_BASELINE_159.json');
  const independent = json('50_reviews/history/astra_low_independent_selection/astra_independent_decisions.json');
  const mechanisms = json('50_reviews/MECHANISM_SELECTION_177.json');
  const migration = json('50_reviews/CATALOG_MIGRATION.json');
  const naming = json('50_reviews/MECHANISM_NAME_DECISIONS.json');
  const flatten = (catalog, kind) => catalog[kind === 'concept' ? 'concepts' : 'mechanisms'].flatMap(group => group.items.map(item => ({ ...item, group: group.title, groupCode: group.code, type: kind })));
  const catalogRows = { original: { concept: flatten(original, 'concept'), mechanism: flatten(original, 'mechanism') }, final: { concept: flatten(final, 'concept'), mechanism: flatten(final, 'mechanism') } };
  const originalEntries = new Map([...catalogRows.original.concept, ...catalogRows.original.mechanism].map(r => [r.id, r]));
  const all = new Map([...flatten(original, 'concept'), ...flatten(beforeMechanisms, 'mechanism'), ...flatten(final, 'concept'), ...flatten(final, 'mechanism')].map(row => [row.id, row]));
  const brief = id => ({ id, name: all.get(id)?.name || id });

  // Only known files within this historical snapshot are rendered. There is no
  // fallback to the live graph when an old path is absent or a body is pending.
  const documents = new Map(), byFile = new Map();
  const addDocument = (relative, title, format = 'md') => {
    const file = path.resolve(root, relative);
    if (!exists(file)) return null;
    const real = configured ? fs.realpathSync(file) : file;
    if (!real.startsWith(root + path.sep)) throw new Error('历史文档路径越界');
    if (byFile.has(real)) return byFile.get(real);
    const id = crypto.createHash('sha256').update(relative).digest('hex').slice(0, 16);
    const text = read(relative);
    documents.set(id, { id, relative, title: title || text.match(/^# (.+)$/m)?.[1] || path.basename(relative), file: real, text, format }); byFile.set(real, id); return id;
  };
  const refs = {
    conceptImport: addDocument('00_start/CONCEPT_IMPORT_LIST.md', 'Concept Import List'),
    mechanismImport: addDocument('00_start/MECHANISM_IMPORT_LIST.md', 'Mechanism Import List'),
    conceptSelection: addDocument('50_reviews/CONCEPT_SELECTION_349.md', 'Concept Selection · 349 项'),
    mechanismSelection: addDocument('50_reviews/MECHANISM_SELECTION_177.md', 'Mechanism Selection · 177 项'),
    guide: addDocument('00_start/NODE_SELECTION_GUIDE.md', '节点选取与命名原则'),
    changes: addDocument('50_reviews/V5_CHANGES.md', '目录定稿记录'),
    baseline: addDocument('50_reviews/history/SELECTION_BASELINE_159.json', '159 项复审基线', 'json'),
    independent: addDocument('50_reviews/history/astra_low_independent_selection/概念对象候选_Astra独立审阅_349项_20261024.md', '独立筛选原文'),
    original: addDocument('50_reviews/history/catalog_before_v5_selection.json', '筛选前候选索引', 'json'),
    migration: addDocument('50_reviews/CATALOG_MIGRATION.json', '回补、迁移与拆分记录', 'json'),
    naming: addDocument('50_reviews/MECHANISM_NAME_DECISIONS.json', '命名决策记录', 'json'),
  };
  for (const folder of ['00_start', '50_reviews', '40_sources']) {
    const names = configured ? fs.readdirSync(path.join(root, folder)).map(n => folder + '/' + n) : [...files.keys()];
    for (const name of names) if (path.dirname(name) === folder && name.endsWith('.md')) addDocument(name);
  }
  for (const entry of [...catalogRows.final.concept, ...catalogRows.final.mechanism]) if (entry.path) entry.documentId = addDocument(path.normalize(path.join('00_start', entry.path)), entry.name);
  for (const row of [...catalogRows.original.concept, ...catalogRows.original.mechanism]) row.documentId = catalogRows.final[row.type].find(r => r.id === row.id)?.documentId || null;
  const importRow = (row, stage) => ({ id: row.id, name: row.name, originalName: row.original_catalog_name || row.previous_name || row.name, scope: row.scope || '', group: row.group, groupCode: row.groupCode, priority: row.priority, status: row.status === 'complete' ? '已完成' : row.status === 'pending' ? '待制作' : '候选', documentId: row.documentId || null, nodeIds: (row.node_ids || []).map(id => stage === 'original' ? { id, name: originalEntries.get(id)?.name || id } : brief(id)), contextTerms: row.context_terms || [], relatedMechanisms: (row.related_mechanism_ids || []).map(brief) });
  const b = new Map(baseline.rows.map(r => [r.id, r])), i = new Map(independent.map(r => [r.id, r]));
  const review = r => ({ keep: r.keep, reason: r.reason });
  const conceptRows = concepts.rows.map(row => ({
    id: row.id, index: row.number, name: row.name, originalName: row.original_name || row.name, scope: row.scope || '', group: row.group, action: row.action,
    final: review(row), baseline: review(b.get(row.id)), independent: review(i.get(row.id)),
    changed: b.get(row.id).keep !== row.keep, disagreement: i.get(row.id).keep !== row.keep,
    destinations: (row.mechanism_ids || []).map(brief), finalScope: all.get(row.id)?.scope || row.scope,
  }));
  const nameMap = new Map(naming.rows.map(r => [mechanisms.items.find(item => item.index === r.index)?.id, r]));
  const mechanismRows = mechanisms.items.map(row => ({ id: row.id, index: row.index, name: row.name, originalName: row.original_name || row.name, firstName: row.first_revised_name || nameMap.get(row.id)?.first_revised_name || row.name, group: row.group_title, groupCode: row.group_code, scope: all.get(row.id)?.scope || '', final: review(row), renamed: row.original_name !== row.name, restoredName: !!row.restored_original_name, nodeIds: (all.get(row.id)?.node_ids || []).map(brief) }));
  const changes = conceptRows.filter(r => r.changed).map(r => ({ id: r.id, name: r.name, from: r.baseline.keep, to: r.final.keep, reason: r.final.reason }));
  const moves = Object.entries(migration.moves).map(([from, to]) => ({ from: { id: from, name: concepts.rows.find(r => r.id === from)?.original_name || from }, to: brief(to) }));
  const splits = Object.entries(migration.splits).map(([from, change]) => ({ from: { id: from, name: concepts.rows.find(r => r.id === from)?.original_name || from }, object: brief(change.object_id), mechanism: brief(change.mechanism_id) }));
  const data = {
    version: 'v5 · 20261025-2', source: path.basename(path.dirname(root)) + '/' + path.basename(root), confirmedOn: '2026-10-25', provenance: { commit: ref, path: prefix },
    counts: { originalConcepts: catalogRows.original.concept.length, originalMechanisms: catalogRows.original.mechanism.length, independentKeep: independent.filter(r => r.keep).length, baselineKeep: baseline.rows.filter(r => r.keep).length, finalConcepts: catalogRows.final.concept.length, reviewedMechanisms: mechanismRows.length, finalMechanisms: catalogRows.final.mechanism.length, completed: [...catalogRows.final.concept, ...catalogRows.final.mechanism].filter(r => r.status === 'complete').length, excludedConcepts: conceptRows.filter(r => !r.final.keep).length, excludedMechanisms: mechanismRows.filter(r => !r.final.keep).length, renamed: mechanismRows.filter(r => r.renamed).length, restoredNames: mechanismRows.filter(r => r.restoredName).length, restoredConcepts: changes.filter(r => r.to).length, removedConcepts: changes.filter(r => !r.to).length, moves: moves.length, splits: splits.length },
    imports: Object.fromEntries(Object.entries(catalogRows).map(([stage, kinds]) => [stage, Object.fromEntries(Object.entries(kinds).map(([kind, rows]) => [kind, rows.map(row => importRow(row, stage))]))])),
    selections: { concept: conceptRows, mechanism: mechanismRows }, changes, moves, splits, refs,
    documents: [...documents.values()].map(({ id, relative, title }) => ({ id, relative, title })),
    milestones: [
      { title: '先列候选，建立讨论范围', metric: `${catalogRows.original.concept.length} 个概念 · ${catalogRows.original.mechanism.length} 个机制`, text: '筛选前索引保留原始分组、名称、对象边界和拟关联对象。', documentId: refs.original },
      { title: '比较两份同源审阅', metric: '独立筛选 288 · 复审基线 159', text: '两份审阅覆盖同一批 349 个概念候选。定稿沿用 159 项复审基线，再按用户意见调整；288 项结果作为独立审阅历史保存。', documentId: refs.independent },
      { title: '用户逐项校准与归属调整', metric: '159 ＋ 5 − 1 ＝ 163', text: '回补 5 项、移除 1 项，并明确 5 项转入机制、3 组拆分；其中新增 2 个机制，机制受审范围由 175 变为 177。', documentId: refs.migration },
      { title: '机制筛选与名称定稿', metric: '177 → 71 · 最终 234 个节点', text: '106 个机制退出独立建页。最终 128 项名称与原名不同，36 项在修订后恢复原名；更名与是否入选分别判断。', documentId: refs.mechanismSelection },
    ],
    principles: { concept: ['能承载有边界、非平凡且可复用的金融知识。', '是否能写长文、能否量化、是否常见，都不足以单独决定建页。', '通用测量、背景术语与具体研究对象分别处理。'], mechanism: ['解释具体对象之间值得积累的传导、反馈、约束或制度过程。', '检查是否已有对象详解或其他关系能够充分承载。', '内容价值、独立建页资格与标题质量分别判断。'] },
    note: '本入口展示指定历史快照及其中保存的早期记录。234 表示当时确认的建图范围；当时仅 4 篇正文已完成，230 篇待制作。',
  };
  data.inputHash = hash.digest('hex');
  return { data, root, readDocument(id) {
    const d = documents.get(id); if (!d) return null;
    const body = d.format === 'json' ? '```json\n' + JSON.stringify(JSON.parse(d.text), null, 2) + '\n```' : d.text.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/, '');
    const result = content.render({ id: `history-${id}`, title: d.title, content: body, file: d.file, metadata: {}, type: 'history_document' }, { resolveLink({ href, node }) {
      if (!href || href.startsWith('#') || /^[a-z][a-z\d+.-]*:/i.test(href) || href.startsWith('//')) return null;
      try {
        const [relative, anchor] = href.split('#'), candidate = path.resolve(path.dirname(node.file), decodeURIComponent(relative)), target = configured ? fs.realpathSync(candidate) : candidate;
        const documentId = byFile.get(target);
        if (documentId) return { href: '/?view=history&document=' + documentId + (anchor ? '&anchor=' + encodeURIComponent(anchor) : ''), 'data-history-doc': documentId, ...(anchor ? { 'data-history-anchor': anchor } : {}) };
      } catch {}
      return { href: '#', title: '本历史入口未收录此内容', 'data-missing': 'true' };
    } });
    return { ...result, relative: d.relative, historical: true };
  } };
}
