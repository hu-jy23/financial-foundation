import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';
import { loadContent } from '../server/content.js';
import { projectProgress } from '../server/progress.js';
import { loadHistory } from '../server/history.js';
import { sourceCatalog } from '../server/source-catalog.js';

const work = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
process.chdir(work);
const target = work;
fs.mkdirSync(target, { recursive: true });
// Only replace generated content. Retain Site identity and its source repository.
const publicDir = path.join(target, 'public');
fs.rmSync(publicDir, { recursive: true, force: true });
fs.mkdirSync(publicDir, { recursive: true });
const content = loadContent(), progress = projectProgress(content), history = loadHistory(content);
let images = 0, omitted = 0;
const resourceCache = new Map();
function resourceUrl(encoded) {
  if (resourceCache.has(encoded)) return resourceCache.get(encoded);
  let url = '/reference.html';
  try {
    const rel = decodeURIComponent(encoded), { real } = content.resource(path.resolve(content.repo, rel));
    if (/\.(png|jpe?g|gif|svg|webp)$/i.test(real)) {
      const basename = crypto.createHash('sha256').update(fs.readFileSync(real)).digest('hex').slice(0, 24) + path.extname(real).toLowerCase();
      fs.mkdirSync(path.join(publicDir, 'resources'), { recursive: true });
      fs.copyFileSync(real, path.join(publicDir, 'resources', basename));
      url = '/resources/' + basename; images++;
    } else omitted++;
  } catch { omitted++; }
  resourceCache.set(encoded, url); return url;
}
function rewrite(value) {
  if (typeof value === 'string') return value.replace(/\/api\/resource\?path=([^\s"'<>#&]+)/g, (_all, encoded) => resourceUrl(encoded));
  if (Array.isArray(value)) return value.map(rewrite);
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, rewrite(v)]));
  return value;
}
function json(route, value) {
  const file = path.join(publicDir, 'data', route + '.json');
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(rewrite(value)));
}
json('graph', { nodes: content.nodes.map(content.publicNode), documents: content.documents.map(content.publicNode), edges: content.edges, manifest: content.manifest, issues: content.issues });
for (const node of [...content.nodes, ...content.documents]) json('node/' + node.id, content.render(node));
json('project-progress', progress.data);
for (const doc of progress.data.documents.filter(d => d.available)) json('project-progress/document/' + doc.id, progress.readDocument(doc.id));
json('history', history.data);
for (const doc of history.data.documents) json('history/document/' + doc.id, history.readDocument(doc.id));
json('sources', sourceCatalog(content));
fs.writeFileSync(path.join(publicDir, 'reference.html'), '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>来源原文</title><body style="background:#f6f1e8;color:#292724;font:18px/1.8 sans-serif;max-width:640px;margin:12vh auto;padding:24px"><h1>来源原文</h1><p>此链接指向本地材料库中的原文文件。在线版保留条目中的来源信息和外部网址，教材等完整文件请通过原始出版渠道查阅。</p><a href="javascript:history.back()">返回</a></body></html>');
execFileSync(path.join(work, 'node_modules/.bin/vite'), ['build', '--configLoader', 'runner', '--outDir', path.join(target, 'dist')], { cwd: target, stdio: 'inherit', env: { ...process.env, VITE_STATIC_EXPORT: '1' } });
console.log(JSON.stringify({ nodes: content.nodes.length, relations: content.edges.length, documents: content.documents.length, historicalDocuments: history.data.documents.length, images, localReferences: omitted, output: target }));
