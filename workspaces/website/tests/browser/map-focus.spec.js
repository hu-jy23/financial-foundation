import { test, expect } from '@playwright/test';

const point = locator => locator.evaluate(el => { const p = new DOMPoint(0,0).matrixTransform(el.getScreenCTM()); return {x:p.x,y:p.y}; });

test('默认清晰一层、淡显第二层；切换二层增加第三层且不缩小视角', async ({ page, request }) => {
  const graph = await (await request.get('/data/graph.json')).json();
  const distances = new Map([['C-IR-POLICY',0]]), queue = ['C-IR-POLICY'];
  for (let i=0;i<queue.length;i++) for (const edge of graph.edges) {
    const other = edge.source === queue[i] ? edge.target : edge.target === queue[i] ? edge.source : null;
    if (other && !distances.has(other) && distances.get(queue[i]) < 3) { distances.set(other, distances.get(queue[i])+1); queue.push(other); }
  }
  await page.goto('/');
  await expect(page.locator('.graph-node.focused')).toBeVisible();
  await expect(page.getByRole('button',{name:'高亮一层',exact:true})).toHaveAttribute('aria-pressed','true');
  const count = layer => [...distances.values()].filter(d=>d===layer).length;
  for (const layer of [0,1,2]) await expect(page.locator(`.graph-node[data-layer="${layer}"]`)).toHaveCount(count(layer));
  await expect(page.locator('.graph-node[data-layer="3"]')).toHaveCount(0);
  const dim = page.locator('.context-node').first();
  expect(Number(await dim.getAttribute('opacity'))).toBeGreaterThan(.24);
  expect(Number(await dim.getAttribute('opacity'))).toBeLessThan(1);
  const context = await page.locator('.context-node').evaluateAll(nodes => nodes.map(n => ({ opacity: Number(n.getAttribute('opacity')), radius: (() => { const p = new DOMPoint(0,0).matrixTransform(n.getScreenCTM()), b = n.ownerSVGElement.getBoundingClientRect(); return Math.hypot((p.x-b.x-b.width/2)/(b.width/2),(p.y-b.y-b.height/2)/(b.height/2)); })() })).sort((a,b)=>a.radius-b.radius));
  expect(context[0].opacity).toBeGreaterThan(context.at(-1).opacity);
  const transform = await page.locator('.graph-world').getAttribute('transform');
  const positions = await page.locator('.graph-node').evaluateAll(nodes=>Object.fromEntries(nodes.map(n=>[n.dataset.nodeId,n.getAttribute('transform')])));
  await page.screenshot({path:'artifacts/focus-one-layer.png'});
  await page.getByRole('button',{name:'高亮二层',exact:true}).click();
  await expect(page.locator('.graph-node[data-layer="3"]')).toHaveCount(count(3));
  await expect(page.locator('.graph-node[data-layer="2"]').first()).toHaveAttribute('opacity','1');
  expect(Number(await page.locator('.graph-node[data-layer="3"]').first().getAttribute('opacity'))).toBeGreaterThan(.24);
  await expect(page.locator('.graph-world')).toHaveAttribute('transform',transform);
  expect(await page.locator('.graph-node').evaluateAll(nodes=>Object.fromEntries(nodes.filter(n=>n.dataset.layer<3).map(n=>[n.dataset.nodeId,n.getAttribute('transform')])))).toEqual(positions);
  await expect(page.locator('.graph-controls')).toContainText('100%');
  await page.screenshot({path:'artifacts/focus-two-layers.png'});
});

for (const level of [1, 2]) test(`高亮${level}层：按住鼠标将就业疤痕拖入中央，焦点与缩放不跳变`, async ({ page }) => {
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto('/');
  if (level === 2) { await page.getByRole('button',{name:'高亮二层',exact:true}).click(); await page.getByRole('button',{name:'放大地图'}).click(); }
  const node=page.locator('.graph-node').filter({has:page.locator('title', {hasText:'衰退后的就业疤痕'})});
  await expect(node).toBeVisible();
  const id=await node.getAttribute('data-node-id'), position=await node.getAttribute('transform');
  const before=await point(node), box=await page.locator('.graph-svg').boundingBox();
  const target={x:box.x+box.width/2,y:box.y+box.height/2};
  await page.mouse.move(before.x,before.y);await page.mouse.down();
  await page.mouse.move(target.x,target.y,{steps:30});
  await expect(page.locator('.graph-panel')).toHaveAttribute('data-focus',id);
  await expect(page.locator('.context-panel h2')).toHaveText('衰退后的就业疤痕');
  await expect(node).toHaveAttribute('transform',position);
  const during=await page.locator('.graph-world').getAttribute('transform');
  await page.mouse.up();
  await expect(page.locator('.graph-world')).toHaveAttribute('transform',during);
  await expect.poll(async()=>Math.hypot((await point(node)).x-target.x,(await point(node)).y-target.y)).toBeLessThan(2);
  await expect(page.locator('.graph-controls')).toContainText(level === 2 ? '125%' : '100%');
  await expect(page.locator('.graph-node[data-layer="1"]').first()).toHaveAttribute('opacity','1');
  expect(Number(await page.locator(`.graph-node[data-layer="${level + 1}"]`).first().getAttribute('opacity'))).toBeGreaterThan(.24);
  await page.screenshot({path:`artifacts/focus-after-pan-${level}.png`});
  expect(errors).toEqual([]);
});

test('外圈允许裁切，缩放与手机布局保留层级语义', async ({ page }) => {
  await page.goto('/');await expect(page.locator('.context-node')).not.toHaveCount(0);
  const clipped=await page.locator('.graph-svg').evaluate(el=>{ const box=el.getBoundingClientRect();return [...el.querySelectorAll('.context-node')].some(n=>{const p=new DOMPoint(0,0).matrixTransform(n.getScreenCTM());return p.x<box.left||p.x>box.right||p.y<box.top||p.y>box.bottom;});});
  expect(clipped).toBe(true);
  await page.getByRole('button',{name:'放大地图'}).click();
  await expect(page.locator('.graph-controls')).toContainText('125%');
  await page.getByRole('button',{name:'高亮二层',exact:true}).click();
  await expect(page.locator('.graph-controls')).toContainText('125%');
  await page.setViewportSize({width:390,height:844});
  await expect(page.locator('.graph-svg')).toHaveAttribute('viewBox','0 0 430 440');
  await expect(page.locator('.graph-node[data-layer="3"]')).not.toHaveCount(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:'artifacts/focus-mobile.png',fullPage:true});
});
