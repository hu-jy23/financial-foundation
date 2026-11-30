import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { sourceCatalog } from '../server/source-catalog.js';

test('来源清单读取实际文件，排除缺件与未取得项目，去重并实时反映新材料', t => {
  const outer = fs.mkdtempSync(path.join(os.tmpdir(), 'atlas-sources-'));
  t.after(() => fs.rmSync(outer, { recursive: true, force: true }));
  const repo = path.join(outer, 'graph');
  const write = (file, value) => { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, typeof value === 'string' ? value : JSON.stringify(value)); };
  write(path.join(repo, 'materials/textbooks/T1/book.pdf'), 'fixture');
  write(path.join(repo, 'materials/textbooks/manifest.json'), { groups: [{ id: 'T1', directory: 'T1', files: [{ file: 'book.pdf' }] }, { id: 'T3', directory: 'T3', files: [] }] });
  const eventDir = path.join(repo, 'materials/institutional');
  write(path.join(eventDir, 'original.txt'), 'original');
  const manifest = { resources: [
    { title: '政策声明', status: 'downloaded', files: [{ path: 'original.txt' }] },
    { title: '政策声明', status: 'reused_local', files: [{ path: 'original.txt' }] },
    { title: '未取得原文', status: 'unavailable', files: [{ path: 'original.txt' }] },
    { title: '文件缺失', status: 'downloaded', files: [{ path: 'missing.pdf' }] },
  ] };
  write(path.join(eventDir, 'manifest.json'), manifest);
  const platform = path.join(repo, 'materials/wallstreetcn');
  write(path.join(platform, 'SourcePost/文章/article.md'), '# 文章');
  write(path.join(platform, '维护/manifest.json'), { articles: [
    { title: '已保存的分析文章', status: 'complete', markdown_path: 'SourcePost/文章/article.md' },
    { title: '未完成文章', status: 'partial', markdown_path: 'SourcePost/文章/article.md' },
    { title: '缺失的文章', status: 'complete', markdown_path: 'missing.md' },
  ] });
  const result = sourceCatalog({ repo });
  assert.deepEqual(result.stages[1].sources, ['Macroeconomics: Institutions, Instability, and Inequality']);
  assert.deepEqual(result.stages[2].sources, ['政策声明', '已保存的分析文章']);
  write(path.join(eventDir, 'new.txt'), 'new original');
  manifest.resources.push({ title: '新取得的材料', status: 'downloaded', files: [{ path: 'new.txt' }] });
  write(path.join(eventDir, 'manifest.json'), manifest);
  assert.ok(sourceCatalog({ repo }).stages[2].sources.includes('新取得的材料'));
});
