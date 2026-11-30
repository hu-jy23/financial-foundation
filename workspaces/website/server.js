import express from 'express';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import { loadContent } from './server/content.js';
import { projectProgress } from './server/progress.js';
import { loadHistory } from './server/history.js';
import { sourceCatalog } from './server/source-catalog.js';

const here = path.dirname(fileURLToPath(import.meta.url));
process.chdir(here);
let content = loadContent();
let historySnapshot;
const historical = () => historySnapshot ||= loadHistory(content);
const app = express();
app.disable('x-powered-by');
app.use('/api', (_req, res, next) => { res.set('Cache-Control', 'no-store'); next(); });
app.get('/api/graph', (_req, res) => res.json({ nodes: content.nodes.map(content.publicNode), documents: content.documents.map(content.publicNode), edges: content.edges, manifest: content.manifest, issues: content.issues }));
app.get('/api/sources', (_req, res) => res.json(sourceCatalog(content)));
app.get('/api/history', (_req, res) => res.json(historical().data));
app.get('/api/history/document/:id', (req, res) => {
  const doc = historical().readDocument(req.params.id);
  if (!doc) return res.status(404).json({ error: '历史记录未收录' });
  res.json(doc);
});
app.get('/api/project-progress', (_req, res) => res.json(projectProgress(content).data));
app.get('/api/project-progress/document/:id', (req, res) => {
  const doc = projectProgress(content).readDocument(req.params.id);
  if (!doc) return res.status(404).json({ error: '记录暂不可用' });
  res.json(doc);
});
app.get('/api/node/:id', (req, res) => { const node = content.byId.get(req.params.id); if (!node) return res.status(404).json({ error: '条目不存在' }); res.json(content.render(node)); });
app.get('/api/resource', (req, res) => {
  try { if (typeof req.query.path !== 'string') throw new Error(); const { real } = content.resource(path.resolve(content.repo, req.query.path)); res.set('X-Content-Type-Options', 'nosniff'); res.sendFile(real); }
  catch { res.status(404).json({ error: '资源不可用' }); }
});
app.post('/api/reload', (_req, res) => { try { content = loadContent(); res.json({ ok: true }); } catch (e) { res.status(500).json({ error: '读取失败，请检查知识库格式' }); } });
app.use('/api', (_req, res) => res.status(404).json({ error: '接口不存在' }));
if (process.argv.includes('--dev')) {
  const { createServer } = await import('vite'); const vite = await createServer({ server: { middlewareMode: true }, appType: 'spa' }); app.use(vite.middlewares);
} else {
  if (!fs.existsSync(path.join(here, 'dist/index.html'))) throw new Error('请先运行 npm run build');
  app.use(express.static(path.join(here, 'dist')));
  app.use((_req, res) => res.sendFile(path.join(here, 'dist/index.html')));
}
app.use((err, _req, res, _next) => { console.error(err); res.status(500).json({ error: '服务处理失败' }); });
const port = Number(process.env.PORT || 4173), host = process.env.HOST || '127.0.0.1';
app.listen(port, host, () => console.log(`Financial Atlas http://${host}:${port} · ${content.nodes.length} nodes / ${content.edges.length} relations`));
