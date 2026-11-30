import fs from 'node:fs';
import path from 'node:path';
import { sourceNames } from './progress.js';

const readManifest = file => fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : null;
const exists = file => { try { return fs.statSync(file).isFile(); } catch { return false; } };
const unique = titles => [...new Map(titles.filter(Boolean).map(title => [title.normalize('NFKC').trim(), title.trim()])).values()];

// Read acquisition records per request. This names-only collection view does
// not infer that a downloaded article has been adopted into the graph.
export function sourceCatalog({ repo }) {
  const outer = path.dirname(repo), step1 = [], step2 = [];
  const materials = path.join(repo, 'materials/textbooks');
  for (const group of readManifest(path.join(materials, 'manifest.json'))?.groups || []) {
    if (!(group.files || []).some(file => exists(path.resolve(materials, group.directory, file.file)))) continue;
    const fullTitle = sourceNames[group.id]?.[1] || group.title || group.directory;
    const title = fullTitle.includes(' · ') ? fullTitle.split(' · ').slice(1).join(' · ') : fullTitle;
    step1.push(group.id === 'D1' ? 'System of National Accounts' : title);
  }
  if (exists(path.join(repo, 'workspaces/step1_pilot/PILOT_REPORT.md'))) step1.push('The Economics of Money, Banking, and Financial Markets');

  const eventMaterials = path.join(repo, 'materials/institutional');
  for (const resource of readManifest(path.join(eventMaterials, 'manifest.json'))?.resources || []) {
    if (!['downloaded', 'reused_local', 'complete'].includes(resource.status)) continue;
    if (!(resource.files || []).some(file => file.path && exists(path.resolve(eventMaterials, file.path)))) continue;
    step2.push(resource.title);
  }
  const sourceRoot = path.join(repo, 'materials');
  if (fs.existsSync(sourceRoot)) {
    for (const folder of fs.readdirSync(sourceRoot, { withFileTypes: true }).filter(entry => entry.isDirectory()).sort((a, b) => a.name.localeCompare(b.name))) {
      const collection = path.join(sourceRoot, folder.name);
      const manifest = readManifest(path.join(collection, '维护/manifest.json')) || readManifest(path.join(collection, 'manifest.json'));
      for (const article of manifest?.articles || []) {
        if (article.status !== 'complete') continue;
        const local = article.markdown_path || article.path;
        if (local && exists(path.resolve(collection, local))) step2.push(article.title);
      }
    }
  }
  return { stages: [
    { id: 'step0', sources: ['human evaluation逐篇反馈', '实际利率与期限溢价的样例来源', '国债供给与黄金的样例来源'] },
    { id: 'step1', sources: unique(step1) },
    { id: 'step2', sources: unique(step2) },
  ] };
}
