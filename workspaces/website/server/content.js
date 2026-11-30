import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import matter from 'gray-matter';
import MarkdownIt from 'markdown-it';
import sanitize from 'sanitize-html';
import katex from 'katex';

export const defaultRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../graph');
const dateLabel = value => value instanceof Date ? value.toISOString().slice(0, 10) : value ? String(value).slice(0, 10) : null;
const inside = (root, file) => file === root || file.startsWith(root + path.sep);
export function loadContent(root = process.env.GRAPH_CONTENT_ROOT || defaultRoot) {
  root = fs.realpathSync(root);
  const repo = path.dirname(root);
  const catalogFile = path.join(root, '00_start/catalog_index.json');
  const catalogText = fs.readFileSync(catalogFile, 'utf8');
  const catalog = JSON.parse(catalogText);
  const hash = crypto.createHash('sha256').update(catalogText);
  const nodes = [], documents = [], byId = new Map(), byPath = new Map(), issues = [];
  for (const kind of ['concepts', 'mechanisms']) for (const group of catalog[kind]) for (const item of group.items) {
    const file = fs.realpathSync(path.resolve(root, '00_start', item.path));
    if (!inside(root, file)) throw new Error('条目路径越界');
    const text = fs.readFileSync(file, 'utf8'); hash.update(path.relative(root, file)).update(text);
    const { data, content } = matter(text);
    if (byId.has(item.id) || data.id !== item.id) throw new Error(`节点 ID 不一致：${item.id}`);
    const node = { id: item.id, title: item.name, scope: item.scope || '', type: kind === 'concepts' ? 'concept' : 'mechanism', group: group.code, groupTitle: group.title, updated: dateLabel(data.updated), status: data.status, sourceCount: data.source_ids?.length || 0, parentIds: data.parent_ids || [], parentRelation: data.parent_relation || '', editingStatus: data.editing_status || '', evidenceScope: data.evidence_scope || '', evidenceAsOf: dateLabel(data.evidence_as_of), file, content, metadata: data };
    const definition = content.match(/## (?:概念定义|机制定义)\s*\n([\s\S]*?)(?=\n## |$)/)?.[1] || item.scope;
    node.summary = String(definition || '').replace(/\[([^\]]+)\]\([^)]*\)/g, '$1').replace(/[#*>`]/g, '').trim();
    nodes.push(node); byId.set(node.id, node); byPath.set(file, node);
  }
  // Events and source records are readable/searchable documents, outside node counts.
  const walk = dir => fs.readdirSync(dir, { withFileTypes: true }).flatMap(e => e.isDirectory() ? walk(path.join(dir, e.name)) : e.name.endsWith('.md') ? [path.join(dir, e.name)] : []);
  for (const folder of ['30_events', '40_sources']) for (const file of walk(path.join(root, folder))) {
    const text = fs.readFileSync(file, 'utf8'), { data, content } = matter(text);
    if (!data.id || byId.has(data.id)) continue;
    hash.update(path.relative(root, file)).update(text);
    const isEvent = folder === '30_events';
    const node = { id: data.id, title: data.title || path.basename(file, '.md'), type: isEvent ? 'event' : 'source', group: isEvent ? 'EVENT' : 'SOURCE', groupTitle: isEvent ? '事件分析' : '来源记录', scope: '', summary: content.replace(/^# .*$/m, '').replace(/\[[^\]]*\]\([^)]*\)/g, '').replace(/[#*>`]/g, '').trim().slice(0, 240), sourceCount: data.source_ids?.length || 0, status: data.status, editingStatus: data.editing_status || '', updated: dateLabel(data.updated), evidenceAsOf: dateLabel(data.evidence_as_of), parentIds: [], file, content, metadata: data };
    documents.push(node); byId.set(node.id, node); byPath.set(fs.realpathSync(file), node);
  }
  const edges = [], edgeKeys = new Set();
  for (const node of nodes) {
    for (const target of [...(node.metadata.node_ids || []), ...(node.metadata.related_mechanism_ids || []), ...(node.metadata.parent_ids || [])]) {
      if (!nodes.some(n => n.id === target)) { issues.push(`${node.id} 引用了缺失节点 ${target}`); continue; }
      const key = [node.id, target].sort().join(':');
      if (node.id === target || edgeKeys.has(key)) continue;
      edgeKeys.add(key); edges.push({ source: node.id, target, kind: (node.metadata.parent_ids || []).includes(target) ? '继承父项' : byId.get(target).type === 'concept' ? '涉及概念' : '相关机制' });
    }
  }
  const related = id => { const ids = new Set(edges.filter(e => e.source === id || e.target === id).map(e => e.source === id ? e.target : e.source)); for (const [file, n] of byPath) if (n.id !== id && (byId.get(id)?.content.includes(path.basename(file)) || n.content.includes(path.basename(byId.get(id)?.file || '__none__')))) ids.add(n.id); return [...ids].map(id => byId.get(id)).filter(Boolean); };
  const publicNode = n => { const { file, content, metadata, ...rest } = n; return rest; };
  let commit = null, dirty = null;
  try { commit = execFileSync('git', ['-C', repo, 'rev-parse', 'HEAD'], { encoding: 'utf8' }).trim(); dirty = !!execFileSync('git', ['-C', repo, 'status', '--porcelain', '--untracked-files=normal'], { encoding: 'utf8', maxBuffer: 20e6 }).trim(); } catch {}
  const math = (tex, displayMode) => katex.renderToString(tex, { displayMode, throwOnError: false, strict: 'ignore', trust: false, maxSize: 20, maxExpand: 1000 });
  const md = new MarkdownIt({ html: true, linkify: true });
  md.block.ruler.before('paragraph', 'display_math', (state, start, end, silent) => {
    const startPos = state.bMarks[start] + state.tShift[start];
    const line = state.src.slice(startPos, state.eMarks[start]).trim();
    if (line !== '\\[' && line !== '$$') return false;
    const close = line === '\\[' ? '\\]' : '$$'; let last = start + 1;
    while (last < end && state.src.slice(state.bMarks[last], state.eMarks[last]).trim() !== close) last++;
    if (last === end) return false;
    if (!silent) { const t = state.push('math_block', '', 0); t.content = state.getLines(start + 1, last, 0, false); state.line = last + 1; }
    return true;
  });
  md.renderer.rules.math_block = (tokens, index, _options, env) => env.renderMath(tokens[index].content, true);
  md.inline.ruler.before('escape', 'inline_math', (state, silent) => {
    if (state.src.slice(state.pos, state.pos + 2) !== '\\(') return false;
    const end = state.src.indexOf('\\)', state.pos + 2); if (end < 0) return false;
    if (!silent) { const t = state.push('math_inline', '', 0); t.content = state.src.slice(state.pos + 2, end); }
    state.pos = end + 2; return true;
  });
  md.renderer.rules.math_inline = (tokens, i, _options, env) => env.renderMath(tokens[i].content, false);

  const resourceCache = new Map();
  const allowed = [root, path.join(repo, 'materials')].filter(p => fs.existsSync(p)).map(p => fs.realpathSync(p));
  function resource(file) {
    if (resourceCache.has(file)) return resourceCache.get(file);
    const real = fs.realpathSync(file);
    if (!allowed.some(p => inside(p, real))) throw new Error('资源路径越界');
    const rel = path.relative(repo, real);
    if (rel.split(path.sep).some(p => p.startsWith('.')) || !/\.(pdf|png|jpe?g|gif|svg|webp|md|txt)$/i.test(real)) throw new Error('不支持的资源类型');
    const result = { real, url: '/api/resource?path=' + encodeURIComponent(rel) };
    resourceCache.set(file, result); return result;
  }
  function render(node, context = {}) {
    const headings = [], sourceBlocks = [];
    const sourceNumbers = new Map((node.metadata.source_ids || []).map((id, i) => [id, i + 1]));
    // Only renderer-generated math bypasses Markdown sanitization. A fresh nonce
    // prevents source HTML from impersonating a trusted math placeholder.
    const mathNonce = crypto.randomBytes(16).toString('hex'), formulas = new Map();
    const env = { renderMath(tex, display) { const key = `ATLASMATH${mathNonce}TOKEN${formulas.size}END`; formulas.set(key, math(tex, display)); return key; } };
    const tokens = md.parse(node.content, env);
    let serial = 0;
    const rewrite = token => {
      if (token.type === 'link_open' || token.type === 'image') {
        const attr = token.type === 'image' ? 'src' : 'href', href = token.attrGet(attr);
        const custom = context.resolveLink?.({ href, node, attr });
        if (custom) { for (const [key, value] of Object.entries(custom)) token.attrSet(key, value); return; }
        if (!href || href.startsWith('#') || /^[a-z][a-z\d+.-]*:/i.test(href) || href.startsWith('//')) {
          if (token.type === 'link_open' && /^https?:/i.test(href || '')) { token.attrSet('target', '_blank'); token.attrSet('rel', 'noopener noreferrer'); }
          return;
        }
        try {
          const [raw, fragment] = href.split('#');
          const file = path.resolve(path.dirname(node.file), decodeURIComponent(raw));
          const target = byPath.get(file);
          if (target) { token.attrSet(attr, '/?node=' + encodeURIComponent(target.id) + '&view=read' + (fragment ? '&anchor=' + encodeURIComponent(fragment) : '')); token.attrSet('data-node', target.id); }
          else token.attrSet(attr, resource(file).url + (fragment ? '#' + fragment : ''));
        } catch { token.attrSet(attr, '#'); token.attrSet('title', '本地资源暂不可用'); token.attrSet('data-missing', 'true'); }
      }
      token.children?.forEach((child, i, children) => {
        const href = child.type === 'link_open' ? child.attrGet('href') : null;
        const id = href?.startsWith('#S-') ? href.slice(1) : null;
        if (id && children[i + 1]?.type === 'text' && children[i + 1].content === id) {
          if (!sourceNumbers.has(id)) sourceNumbers.set(id, sourceNumbers.size + 1);
          children[i + 1].content = `[${sourceNumbers.get(id)}]`;
          child.attrSet('data-source', id); child.attrSet('title', '查看来源与覆盖范围');
        }
        rewrite(child);
      });
    };
    for (let i = 0; i < tokens.length; i++) {
      const token = tokens[i]; rewrite(token);
      if (token.type === 'heading_open') {
        const title = tokens[i + 1]?.content || ''; const id = `section-${++serial}`; token.attrSet('id', id);
        if (token.tag === 'h2' || token.tag === 'h3') headings.push({ id, title, level: token.tag });
      }
    }
    let rawHtml = md.renderer.render(tokens, md.options, env);
    rawHtml = rawHtml.replace(/(<h1\b[^>]*>[\s\S]*?<\/h1>)\s*((?:<blockquote>[\s\S]*?<\/blockquote>\s*)+)/, (all, heading, notes) => /执笔|本次编辑|制作日|fork|制作日期/.test(notes) ? `${heading}<details class="editorial-notes"><summary>编写与复核说明</summary>${notes}</details>` : all);
    // Sanitize source HTML first. Running this over KaTeX output destroys its
    // positioning styles, SVG geometry and MathML attributes.
    let html = sanitize(rawHtml, { allowedTags: [...sanitize.defaults.allowedTags, 'img', 'span', 'div', 'details', 'summary'], allowedAttributes: { '*': ['id', 'class', 'aria-hidden'], a: ['href', 'target', 'rel', 'title', 'data-node', 'data-history-doc', 'data-history-anchor', 'data-source', 'data-missing'], img: ['src', 'alt', 'title', 'width', 'height'] }, allowedSchemes: ['http', 'https', 'mailto'] });
    for (const [key, formula] of formulas) html = html.replaceAll(key, () => formula);
    const sourceHeading = tokens.findIndex(t => t.type === 'heading_open' && /来源/.test(tokens[tokens.indexOf(t) + 1]?.content || ''));
    if (sourceHeading >= 0) sourceBlocks.push(...headings.filter(h => /来源/.test(h.title)));
    return { ...publicNode(node), html, headings, related: related(node.id).map(publicNode), sources: sourceBlocks };
  }
  return { root, repo, nodes, documents, edges, byId, issues, publicNode, render, resource, manifest: { commit, dirty, inputHash: hash.digest('hex'), loadedAt: new Date().toISOString() } };
}
