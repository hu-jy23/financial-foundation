import test from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import { loadContent } from '../server/content.js';

test('目录迁移后事件、来源、图片与父项仍然连通，且不改变节点计数', () => {
  const c = loadContent();
  assert.equal(c.nodes.length, 275);
  const company = c.byId.get('C-S2-COREWEAVE');
  assert.deepEqual(company.parentIds, ['C-TECH-03']);
  assert.ok(c.edges.some(e => e.kind === '继承父项' && e.source === company.id));
  const event = c.byId.get('E-WS-3784900');
  assert.equal(event.type, 'event');
  assert.ok(!c.nodes.includes(event));
  const page = c.render(event);
  assert.match(page.html, /data-node="S-WS-3784900"/);
  assert.match(page.html, /<img[^>]*src="\/api\/resource\?path=materials/);
  assert.ok(page.related.some(n => n.id === company.id));
  assert.ok(c.render(company).html.includes('data-node="E-WS-3784900"'));
  for (const [, encoded] of page.html.matchAll(/src="\/api\/resource\?path=([^"#]+)"/g)) assert.ok(c.resource(path.resolve(c.repo, decodeURIComponent(encoded))).real);
});
