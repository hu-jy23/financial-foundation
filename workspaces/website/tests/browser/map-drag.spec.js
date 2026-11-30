import { test, expect } from '@playwright/test';

test('按住节点也能连续平移，越出画布再拖回时无需重新点击', async ({ page }) => {
  await page.goto('/');
  const svg = page.locator('.graph-svg'), group = svg.locator(':scope > g');
  const core = page.locator('.graph-node.focused circle').nth(1);
  await expect(core).toBeVisible();
  const box = await svg.boundingBox(), node = await core.boundingBox();
  const start = { x: node.x + node.width / 2, y: node.y + node.height / 2 };
  const before = await group.getAttribute('transform');
  await page.mouse.move(start.x, start.y); await page.mouse.down();
  await page.mouse.move(start.x + 100, start.y + 40, { steps: 12 });
  await expect(group).not.toHaveAttribute('transform', before);
  const inside = await group.getAttribute('transform');
  await page.mouse.move(box.x + box.width + 60, start.y, { steps: 16 });
  await expect(group).not.toHaveAttribute('transform', inside);
  const outside = await group.getAttribute('transform');
  await page.mouse.move(start.x - 70, start.y - 30, { steps: 20 });
  await expect(group).not.toHaveAttribute('transform', outside);
  await page.mouse.up();
  await expect(page.locator('.context-panel h2')).toHaveText('政策利率与目标区间');
  await expect(page.locator('.topbar')).toBeVisible();
});

test('丢失指针捕获或窗口暂时失焦后，按住鼠标仍可接着拖', async ({ page }) => {
  await page.goto('/');
  const svg = page.locator('.graph-svg'), group = svg.locator(':scope > g');
  await expect(page.locator('.graph-node')).not.toHaveCount(0);
  const box = await svg.boundingBox();
  await page.mouse.move(box.x + 15, box.y + 15); await page.mouse.down();
  await page.mouse.move(box.x + 100, box.y + 70, { steps: 8 });
  await svg.evaluate(el => { if (el.hasPointerCapture(1)) el.releasePointerCapture(1); });
  const before = await group.getAttribute('transform');
  await page.mouse.move(box.x + 150, box.y + 90, { steps: 8 });
  await expect(group).not.toHaveAttribute('transform', before);
  await page.evaluate(() => window.dispatchEvent(new Event('blur')));
  const blurred = await group.getAttribute('transform');
  await page.mouse.move(box.x + 200, box.y + 120, { steps: 8 });
  await expect(group).not.toHaveAttribute('transform', blurred);
  await page.mouse.up();
});

test('地图实际移动像素与鼠标一致', async ({ page }) => {
  await page.goto('/');
  const svg = page.locator('.graph-svg'), core = page.locator('.graph-node[data-node-id="C-IR-POLICY"]');
  const center = () => core.evaluate(el => { const p = new DOMPoint(0, 0).matrixTransform(el.getScreenCTM()); return { x: p.x, y: p.y }; });
  await expect(core).toBeVisible();
  const box = await svg.boundingBox(), before = await center();
  await page.mouse.move(box.x + 15, box.y + 15); await page.mouse.down();
  await page.mouse.move(box.x + 105, box.y + 65, { steps: 15 }); await page.mouse.up();
  await expect.poll(async () => (await center()).x - before.x).toBeCloseTo(90, 0);
  await expect.poll(async () => (await center()).y - before.y).toBeCloseTo(50, 0);
});

test('缩放与手机布局下拖动仍跟手，节点双击可以打开正文', async ({ page }) => {
  await page.goto('/');
  const svg = page.locator('.graph-svg'), core = page.locator('.graph-node[data-node-id="C-IR-POLICY"]');
  const center = () => core.evaluate(el => { const p = new DOMPoint(0, 0).matrixTransform(el.getScreenCTM()); return { x: p.x, y: p.y }; });
  await expect(core).toBeVisible();
  await page.getByRole('button', { name: '放大地图' }).click();
  for (const mobile of [false, true]) {
    if (mobile) {
      await page.setViewportSize({ width: 390, height: 844 });
      await expect(svg).toHaveAttribute('viewBox', '0 0 430 440');
    }
    const box = await svg.boundingBox(), before = await center();
    await page.mouse.move(box.x + 15, box.y + 15); await page.mouse.down();
    await page.mouse.move(box.x + 70, box.y + 45, { steps: 10 }); await page.mouse.up();
    await expect.poll(async () => (await center()).x - before.x).toBeCloseTo(55, 0);
    await expect.poll(async () => (await center()).y - before.y).toBeCloseTo(30, 0);
  }
  await page.getByRole('button', { name: '重置地图视角' }).click();
  const focused = page.locator('.graph-node.focused');
  const title = (await focused.getAttribute('aria-label')).split('：').slice(1).join('：');
  await focused.dblclick();
  await expect(page.locator('.article-title h1')).toHaveText(title);
});

test('在窗口外松手后返回，悬停不会继续拖动地图', async ({ page }) => {
  await page.goto('/');
  const svg = page.locator('.graph-svg'), group = svg.locator(':scope > g');
  await expect(page.locator('.graph-node')).not.toHaveCount(0);
  const box = await svg.boundingBox();
  await page.mouse.move(box.x + 15, box.y + 15); await page.mouse.down();
  await page.mouse.move(box.x + 80, box.y + 60, { steps: 8 });
  await page.evaluate(() => window.dispatchEvent(new Event('blur')));
  const before = await group.getAttribute('transform');
  await svg.evaluate(el => el.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, pointerId: 1, pointerType: 'mouse', buttons: 0, clientX: 800, clientY: 500 })));
  await page.mouse.up();
  await page.mouse.move(box.x + 120, box.y + 80, { steps: 8 });
  await expect(group).toHaveAttribute('transform', before);
});

test('地图拖出可视区并快速松手后页面与重置按钮仍然可用', async ({ page }) => {
  const errors = []; page.on('pageerror', e => errors.push(e.message));
  await page.goto('/');
  const svg = page.locator('.graph-svg'); await expect(svg).toBeVisible();
  await expect(page.locator('.graph-node')).not.toHaveCount(0);
  const box = await svg.boundingBox();
  await page.mouse.move(box.x + 15, box.y + 15); await page.mouse.down();
  // Batch moves and release, as happens when the pointer leaves the viewport
  // or several input events arrive before React commits its next render.
  await svg.evaluate(el => {
    const box = el.getBoundingClientRect();
    for (let i = 1; i <= 4; i++) el.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, pointerId: 1, pointerType: 'mouse', buttons: 1, clientX: box.right + i * 300, clientY: box.bottom + i * 200 }));
    el.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, pointerId: 1, pointerType: 'mouse', buttons: 0 }));
  });
  await page.mouse.up();
  await expect(page.locator('.topbar')).toBeVisible();
  await expect(svg).toBeVisible();
  expect(errors).toEqual([]);
  await page.getByRole('button', { name: '重置地图视角' }).click();
  await expect(page.locator('.graph-node.focused')).toBeInViewport();
  const neighbor = page.locator('.graph-node[data-layer="1"]').first(); const title = (await neighbor.getAttribute('aria-label')).split('：').slice(1).join('：');
  await neighbor.click();
  await expect(page.locator('.context-panel h2')).toHaveText(title);
});

for (const ending of ['pointercancel', 'lostpointercapture', 'blur']) {
  test(`地图拖动被 ${ending} 中断后可以继续操作`, async ({ page }) => {
    const errors = []; page.on('pageerror', e => errors.push(e.message));
    await page.goto('/');
    const svg = page.locator('.graph-svg'); await expect(svg).toBeVisible();
    await expect(page.locator('.graph-node')).not.toHaveCount(0);
    const box = await svg.boundingBox();
    await page.mouse.move(box.x + 15, box.y + 15); await page.mouse.down();
    await svg.evaluate((el, ending) => {
      for (let i = 1; i <= 3; i++) el.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, pointerId: 1, buttons: 1, clientX: -300 * i, clientY: -200 * i }));
      if (ending === 'blur') window.dispatchEvent(new Event('blur'));
      else el.dispatchEvent(new PointerEvent(ending, { bubbles: true, pointerId: 1 }));
    }, ending);
    await page.mouse.up();
    await expect(page.locator('.topbar')).toBeVisible();
    await page.getByRole('button', { name: '重置地图视角' }).click();
    await expect(page.locator('.graph-node.focused')).toBeInViewport();
    // A new real drag must still move the graph after the interrupted gesture.
    const before = await svg.locator(':scope > g').getAttribute('transform');
    await page.mouse.move(box.x + 15, box.y + 15); await page.mouse.down();
    await page.mouse.move(box.x + 90, box.y + 70, { steps: 8 }); await page.mouse.up();
    await expect(svg.locator(':scope > g')).not.toHaveAttribute('transform', before);
    expect(errors).toEqual([]);
  });
}
