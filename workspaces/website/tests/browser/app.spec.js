import { test, expect } from '@playwright/test';

test('探索、节点选择、搜索、阅读、来源及收藏', async ({ page }) => {
  const errors = []; page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  await expect(page.getByRole('button', { name: '关系地图', exact: true })).toBeVisible();
  await expect(page.locator('.graph-node')).not.toHaveCount(0);
  await page.screenshot({ path: 'artifacts/atlas-desktop.png', fullPage: true });
  const neighbor = page.locator('.graph-node[data-layer="1"]').first();
  const label = await neighbor.getAttribute('aria-label');
  await neighbor.click();
  await expect(page.locator('.context-panel h2')).toHaveText(label.split('：').slice(1).join('：'));
  await page.getByRole('button', { name: '高亮二层', exact: true }).click();
  await expect(page.getByRole('button', { name: '高亮二层', exact: true })).toHaveAttribute('aria-pressed', 'true');
  await page.getByLabel('搜索知识库').fill('信贷配给');
  await expect(page.locator('.node-card h3').first()).toHaveText('信贷配给');
  await page.locator('.node-card').filter({ has: page.getByRole('heading', { name: '信贷配给', exact: true }) }).click();
  await expect(page.locator('.article-title h1')).toHaveText('信贷配给');
  await expect(page.locator('.prose')).toContainText('逆向选择');
  await page.locator('.prose a[data-source]').first().click();
  await expect(page.getByRole('dialog', { name: '来源预览' })).toContainText('PDF263');
  await page.screenshot({ path: 'artifacts/atlas-source-preview.png', fullPage: true });
  await page.getByLabel('关闭来源预览').click();
  const source = page.locator('.prose a[href*="#page=264"]').first();
  await expect(source).toHaveAttribute('href', /#page=264/);
  const apiDocument = await (await page.request.get('/api/node/R-CREDIT-RATIONING')).json();
  const pdfUrl = apiDocument.html.match(/href="([^"]*\/api\/resource[^"]*)#page=264"/)[1];
  const pdfResponse = await page.request.get(pdfUrl, { headers: { Range: 'bytes=0-31' } });
  expect(pdfResponse.status()).toBe(206); expect(pdfResponse.headers()['content-type']).toContain('pdf');
  await page.screenshot({ path: 'artifacts/atlas-reading.png', fullPage: true });
  await page.locator('.reading-tools').getByRole('button', { name: '收藏条目', exact: true }).click();
  await page.getByRole('button', { name: /我的收藏/ }).click();
  await expect(page.locator('.node-card h3')).toContainText(['信贷配给']);
  await page.reload();
  await page.getByRole('button', { name: /我的收藏/ }).click();
  await expect(page.locator('.node-card h3')).toContainText(['信贷配给']);
  await page.getByRole('button', { name: '最近阅读', exact: true }).click();
  await expect(page.locator('.node-card h3')).toContainText(['信贷配给']);
  expect(errors).toEqual([]);
});

test('主题筛选、空结果、内部链接与浏览器返回', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: '银行、信用与金融稳定', exact: false }).click();
  await expect(page.locator('.node-card')).not.toHaveCount(0);
  await page.getByLabel('搜索知识库').fill('zzzz无结果');
  await expect(page.getByText('没有找到匹配条目')).toBeVisible();
  await page.getByRole('button', { name: '返回探索地图' }).click();
  await page.getByLabel('搜索知识库').fill('加息如何影响银行');
  await expect(page.locator('.node-card h3').filter({ hasText: '银行负债成本' })).toBeVisible();
  await page.goto('/?node=R-CREDIT-RATIONING&view=read');
  await page.locator('.prose a[data-node="R-BANKING-01"]').first().click();
  await expect(page.locator('.article-title h1')).toHaveText('银行信贷的资本约束');
  await page.goBack();
  await expect(page.locator('.article-title h1')).toHaveText('信贷配给');
});

test('资源 API 拒绝越界且缺失节点返回 404', async ({ request }) => {
  for (const file of ['../../../../etc/passwd', '.git/config', 'README.md']) expect((await request.get('/api/resource', { params: { path: file } })).status()).toBe(404);
  expect((await request.get('/api/node/MISSING')).status()).toBe(404);
});

test('手机布局与深链接阅读', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await expect(page.locator('.graph-panel')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: 'artifacts/atlas-mobile.png', fullPage: true });
  await page.goto('/?node=R-BANKING-02&view=read');
  await expect(page.locator('.article-title h1')).toContainText('息差');
  await expect(page.locator('.katex-display').first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: 'artifacts/atlas-mobile-reading.png', fullPage: true });
});

test('实际条目的分数、根号和上下标保留布局样式', async ({ page }) => {
  for (const id of ['R-BANKING-02', 'C-VOL-IVRV']) {
    await page.goto(`/?node=${id}&view=read`);
    const formula = page.locator('.katex-display').first();
    await formula.scrollIntoViewIfNeeded();
    await expect(formula.locator('[style]').first()).toHaveAttribute('style', /height:/);
    expect(await page.locator('.katex-error').count()).toBe(0);
    if (id === 'C-VOL-IVRV') {
      await expect(page.locator('.prose .katex svg path').first()).toBeAttached();
      const line = page.locator('.prose .frac-line').first();
      expect(await line.evaluate(e => parseFloat(getComputedStyle(e).borderBottomWidth))).toBeGreaterThan(0);
    }
    await page.screenshot({ path: `artifacts/formula-${id}.png` });
  }
});

test('地图辅助文字和节点摘要具有可读对比度', async ({ page }) => {
  await page.goto('/');
  await expect(page.locator('.context-summary')).toBeVisible();
  const ratios = await page.evaluate(() => {
    const luminance = rgb => rgb.map(c => c / 255).map(c => c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4).reduce((sum, c, i) => sum + c * [.2126, .7152, .0722][i], 0);
    return ['.context-summary', '.map-caption', '.catalog-stats', '.graph-legend', '.topics small'].map(selector => {
      const el = document.querySelector(selector); const foreground = getComputedStyle(el).color.match(/[\d.]+/g).slice(0, 3).map(Number);
      let ancestor = el, background;
      while (ancestor) { const value = getComputedStyle(ancestor).backgroundColor; const parts = value.match(/[\d.]+/g).map(Number); if (parts.length === 3 || parts[3] === 1) { background = parts.slice(0, 3); break; } ancestor = ancestor.parentElement; }
      const fg = luminance(foreground), bg = luminance(background || [255, 255, 255]); return { selector, ratio: (Math.max(fg, bg) + .05) / (Math.min(fg, bg) + .05) };
    });
  });
  for (const { selector, ratio } of ratios) expect(ratio, selector).toBeGreaterThanOrEqual(4.5);
});

test('开发进度展示三阶段设计、来源状态和可阅读的依据记录', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('button', { name: '开发进度', exact: true }).click();
  await expect(page).toHaveURL(/view=progress/);
  await expect(page.locator('.progress-header h1')).toHaveText('开发进度');
  await expect(page.locator('#stage-title')).toContainText('Step 2');
  await expect(page.locator('.stage-result')).toContainText('30篇');
  await page.locator('.stage-tab').filter({ hasText: '以高质量材料校正基础' }).click();
  await expect(page.locator('.stage-result')).toContainText('6 个新增');
  await page.locator('.stage-sources').getByRole('button', { name: 'Macroeconomics: Institutions, Instability, and Inequality', exact: true }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await expect(page.locator('.project-document-body')).toContainText('ISBN9781260571363');
  await page.getByLabel('关闭项目记录').click();
  await page.locator('.stage-tab').filter({ hasText: '原型与思想对齐' }).click();
  await expect(page.locator('.stage-result')).toContainText('234');
  await expect(page.locator('.stage-sources')).toContainText('human evaluation逐篇反馈');
  await page.locator('.stage-tab').filter({ hasText: '时间线与具体预期' }).click();
  await expect(page.locator('.stage-sources')).toContainText('华尔街见闻');
  await expect(page.locator('.stage-result')).toContainText('新增35个节点');
  await page.locator('.stage-tab').filter({ hasText: '以高质量材料校正基础' }).click();
  await page.screenshot({ path: 'artifacts/atlas-progress.png' });
  await page.locator('.progress-inventory>summary').click();
  await expect(page.locator('.inventory-card')).toHaveCount(18);
  await page.getByLabel('筛选材料使用状态').selectOption('已入库');
  await expect(page.locator('.inventory-card')).toHaveCount(2);
  await expect(page.locator('.inventory-card').filter({ hasText: 'T2 ·' })).toContainText('©2021');
  await page.reload();
  await expect(page.locator('.progress-header h1')).toHaveText('开发进度');
  expect((await page.request.get('/api/project-progress/document/unknown')).status()).toBe(404);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator('.progress-header h1')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: 'artifacts/atlas-progress-mobile.png' });
  await page.getByRole('button', { name: '探索', exact: true }).click();
  await expect(page.locator('.graph-panel')).toBeVisible();
});

test('历史目录、三版取舍、命名和原文保持在历史版本内', async ({ page }) => {
  const errors = []; page.on('pageerror', e => errors.push(e.message));
  await page.goto('/');
  await page.getByRole('button', { name: '历史轨迹', exact: true }).click();
  await expect(page.locator('.history-heading h1')).toHaveText('历史轨迹');
  await expect(page.locator('.history-metrics')).toContainText('349');
  await expect(page.locator('.history-metrics')).toContainText('177');
  await page.screenshot({ path: 'artifacts/atlas-history.png' });
  await page.getByRole('button', { name: 'Import List', exact: true }).click();
  await expect(page.locator('.history-table tbody tr')).toHaveCount(349);
  await page.getByLabel('目录版本').selectOption('final');
  await expect(page.locator('.history-table tbody tr')).toHaveCount(163);
  await page.getByLabel('搜索历史条目').fill('C-IR-POLICY');
  await page.locator('.history-row-title').click();
  await expect(page.locator('.history-row-detail')).toContainText('待制作');
  await page.getByLabel('搜索历史条目').fill('C-IR-REAL');
  await page.locator('.history-row-title').click();
  await page.getByRole('button', { name: '阅读当时的正文' }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await expect(page.locator('.history-document-source')).toContainText('v5 · 20261025-2');
  await page.getByLabel('关闭历史记录').click();
  await page.getByLabel('清除历史搜索').click();
  await page.screenshot({ path: 'artifacts/atlas-history-import.png' });
  await page.getByRole('button', { name: 'Selection', exact: true }).click();
  await page.getByLabel('审阅版本').selectOption('compare');
  await page.getByRole('button', { name: '用户调整 6', exact: true }).click();
  await expect(page.locator('.history-table tbody tr')).toHaveCount(6);
  await page.locator('.history-row-title').filter({ hasText: '净息差' }).click();
  await expect(page.locator('.history-row-detail')).toContainText('用户指定回补');
  await page.screenshot({ path: 'artifacts/atlas-history-selection.png' });
  await page.getByRole('button', { name: 'Mechanism', exact: true }).click();
  await page.getByLabel('审阅版本').selectOption('names');
  await page.getByRole('button', { name: '恢复原名 36', exact: true }).click();
  await expect(page.locator('.history-table tbody tr')).toHaveCount(36);
  await page.reload();
  await expect(page.locator('.history-table tbody tr')).toHaveCount(36);
  await page.getByRole('button', { name: '演示模式', exact: true }).click();
  await expect(page.locator('.history-page')).toHaveClass(/history-presenting/);
  await page.keyboard.press('Escape');
  await expect(page.locator('.history-page')).not.toHaveClass(/history-presenting/);
  expect((await page.request.get('/api/history/document/not-registered')).status()).toBe(404);
  await page.goto('/?view=history&section=selection&kind=concept&review=independent');
  await expect(page.locator('.history-context-line')).toContainText('288');
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: 'artifacts/atlas-history-mobile.png' });
  await page.getByRole('button', { name: '探索', exact: true }).click();
  await expect(page.locator('.graph-panel')).toBeVisible();
  expect(errors).toEqual([]);
});
