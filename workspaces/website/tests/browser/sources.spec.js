import { test, expect } from '@playwright/test';

test('Source 整合列出仓库新增材料，并只展示阶段和名称', async ({ page, request }) => {
  const response = await request.get('/api/sources'); expect(response.ok()).toBe(true);
  const { stages } = await response.json();
  expect(stages[2].sources).toContain('通胀预期升温或倒逼美联储加速紧缩？');
  expect(stages[2].sources).toContain('2022年6月一级交易商调查结果');
  expect(stages[2].sources).not.toContain('2022年5月CPI初次发布');
  await page.goto('/?view=sources');
  const main = page.locator('.sources-page');
  await expect(main.locator('section')).toHaveCount(3);
  for (let i = 0; i < stages.length; i++) await expect(main.locator('section').nth(i).locator('li')).toHaveCount(stages[i].sources.length);
  await expect(main.locator('a,button,p,small')).toHaveCount(0);
  await page.screenshot({ path: 'artifacts/atlas-sources.png' });
  await page.locator('.sources-page section').nth(2).scrollIntoViewIfNeeded();
  await page.screenshot({ path: 'artifacts/atlas-sources-step2.png' });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
