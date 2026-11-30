import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import katex from 'katex';
import { loadContent } from '../server/content.js';
import { projectProgress } from '../server/progress.js';
import { loadHistory } from '../server/history.js';

test('完整知识库的 ID、显式关联和正文都能解析', () => {
  const c = loadContent();
  assert.ok(c.nodes.length >= 240);
  assert.equal(c.byId.size, c.nodes.length + c.documents.length);
  assert.deepEqual(c.issues, []);
  assert.ok(c.edges.length > 0);
  for (const e of c.edges) { assert.ok(c.byId.has(e.source)); assert.ok(c.byId.has(e.target)); }
  for (const n of c.nodes) {
    const page = c.render(n);
    assert.ok(page.html.length > 100, n.id);
    assert.ok(!/<script[\s>]/i.test(page.html), n.id);
    assert.ok(!page.file && !page.metadata);
    for (const [, id] of page.html.matchAll(/data-node="([^"]+)"/g)) assert.ok(c.byId.has(id));
  }
  const page = c.render(c.byId.get('R-CREDIT-RATIONING'));
  assert.match(page.html, /\/api\/resource\?path=.*#page=264/);
  assert.match(page.html, /data-node="R-BANKING-01"/);
  assert.match(page.html, /data-source="S-R-CREDIT-RATIONING-T1"/);
  assert.match(page.html, /<details class="editorial-notes">/);
  assert.ok(c.manifest.inputHash.length === 64);
});

test('本地资源拒绝目录越界、Git 文件和隐藏路径', () => {
  const c = loadContent();
  for (const name of ['/etc/passwd', path.join(c.repo, '.git/config'), path.join(c.repo, 'README.md')]) assert.throws(() => c.resource(name));
  const pdf = path.join(c.repo, 'materials/textbooks/T1 宏观综合 Macroeconomics/Carlin and Soskice Macroeconomics Institutions, Instability, and Inequality 2024 FINAL.pdf');
  assert.equal(c.resource(pdf).real, fs.realpathSync(pdf));
});

test('Markdown 清理脚本、事件属性和危险链接，同时保留公式与锚点', () => {
  const c = loadContent();
  const node = { ...c.nodes[0], content: '# 示例\n\n<script>alert(1)</script>\n<img src="x" onerror="alert(1)">\n<a href="javascript:alert(1)">危险</a>\n<a id="valid-anchor"></a>\n\n\\(x^2\\)\n\n\\[\nE=mc^2\n\\]\n' };
  const page = c.render(node);
  assert.doesNotMatch(page.html, /<script|onerror=|javascript:/i);
  assert.match(page.html, /id="valid-anchor"/);
  assert.match(page.html, /katex/);
  assert.match(page.html, /katex-display/);
});

test('公式保留 KaTeX 的完整尺寸、上下标、分数线、根号 SVG 和矩阵布局', () => {
  const c = loadContent();
  const examples = ['A_r\\beta_A-L_r\\beta_L', '\\frac{1}{1+r}', '\\sqrt{x^2+y^2}', '\\hat{y}_t', '\\begin{aligned}a&=b+c\\\\d&=e\\end{aligned}'];
  const node = { ...c.nodes[0], content: examples.map(tex => `\\[\n${tex}\n\\]`).join('\n\n') + '\n\n行内：\\(x_i^2\\)。\n<script>alert(1)</script><svg onload="alert(2)"></svg>' };
  const { html } = c.render(node);
  for (const tex of examples) assert.ok(html.includes(katex.renderToString(tex, { displayMode: true, throwOnError: false, strict: 'ignore', trust: false, maxSize: 20, maxExpand: 1000 })), tex);
  assert.match(html, /class="frac-line" style="border-bottom-width:/);
  assert.match(html, /<svg[^>]*[\s\S]*?<path d=/);
  assert.doesNotMatch(html, /<script|onload=|ATLASMATH/);
});

test('阶段进度区分正式采用、试走、材料取得，并只开放指定依据文件', () => {
  const c = loadContent(), progress = projectProgress(c), d = progress.data;
  assert.equal(d.stages.length, 3);
  assert.equal(d.sources.length, 18);
  assert.equal(d.counts.concepts + d.counts.mechanisms, c.nodes.length);
  assert.deepEqual(d.sources.filter(s => s.status === '已入库').map(s => s.id), ['T1', 'T2']);
  assert.equal(d.sources.find(s => s.id === 'T6').status, '流程试走');
  assert.match(d.sources.find(s => s.id === 'T2').edition, /2021/);
  assert.match(d.stages[2].result, /30篇/);
  for (const stage of d.stages) for (const source of stage.sources) for (const id of source.documents) assert.ok(d.documents.find(doc => doc.id === id && doc.available), id);
  assert.equal(progress.readDocument('../../etc/passwd'), null);
  assert.equal(progress.readDocument('missing'), null);
  assert.match(progress.readDocument('plan').html, /Toy graph/);
  assert.match(progress.readDocument('batches').html, /2021/);
});

test('历史轨迹保持指定快照的候选、筛选、命名和正文状态', () => {
  const c = loadContent(), history = loadHistory(c), d = history.data;
  assert.equal(d.source, 'financial_foundation_v5_20261025-2/financial_foundation_v5');
  assert.equal(d.imports.original.concept.length, 349);
  assert.equal(d.imports.original.mechanism.length, 175);
  assert.equal(d.imports.final.concept.length, 163);
  assert.equal(d.imports.final.mechanism.length, 71);
  assert.equal(d.counts.completed, 4);
  assert.equal(d.counts.independentKeep, 288);
  assert.equal(d.counts.baselineKeep, 159);
  assert.equal(d.selections.concept.filter(r => r.final.keep).length, 163);
  assert.equal(d.selections.mechanism.length, 177);
  assert.equal(d.selections.mechanism.filter(r => r.final.keep).length, 71);
  assert.equal(d.counts.renamed, 128);
  assert.equal(d.counts.restoredNames, 36);
  assert.equal(d.changes.length, 6);
  assert.equal(d.moves.length, 5);
  assert.equal(d.splits.length, 3);
  assert.equal(d.imports.final.concept.find(r => r.id === 'C-IR-POLICY').status, '待制作');
  assert.ok(d.imports.final.concept.find(r => r.id === 'C-IR-REAL').documentId);
  for (const rows of Object.values(d.selections)) for (const row of rows) assert.ok(row.final.reason, row.id);
  const doc = history.readDocument(d.refs.conceptImport);
  assert.match(doc.html, /data-history-doc=/);
  assert.doesNotMatch(doc.html, /data-node=/);
  assert.match(doc.html, /161/);
  assert.equal(history.readDocument('../../etc/passwd'), null);
  assert.equal(history.readDocument('plan'), null);
  assert.equal(d.inputHash.length, 64);
});
