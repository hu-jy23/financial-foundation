import test from 'node:test';
import assert from 'node:assert/strict';
import { buildGraphWorld, graphDistances, nearestFocus } from '../src/graph-layout.js';

const graph = { nodes: ['a', 'b', 'c', 'd', 'e'].map(id => ({ id, title: id, type: 'concept' })), edges: [['a','b'],['b','c'],['c','d']].map(([source,target]) => ({ source, target })) };
test('一层高亮保留二层上下文，二层高亮保留第三层；焦点不改变世界坐标', () => {
  const world = buildGraphWorld(graph, 'a'), coordinates = world.nodes.map(n => [n.x, n.y]);
  assert.deepEqual([...graphDistances(world.adjacency, 'a', 2)], [['a',0],['b',1],['c',2]]);
  assert.deepEqual([...graphDistances(world.adjacency, 'a', 3)], [['a',0],['b',1],['c',2],['d',3]]);
  graphDistances(world.adjacency, 'c', 2);
  assert.deepEqual(world.nodes.map(n => [n.x, n.y]), coordinates);
  assert.ok(world.nodes.every(n => Number.isFinite(n.x) && Number.isFinite(n.y)));
  assert.equal(graph.edges[0].source, 'a');
  const inner = world.byId.get('b'), outer = world.byId.get('c');
  assert.ok(Math.hypot(outer.x, outer.y) > Math.hypot(inner.x, inner.y) + 100);
});
test('中央焦点支持缩放，并以激活半径及滞回避免抖动', () => {
  const nodes = [{ id:'a',x:0,y:0 },{ id:'b',x:180,y:0 }];
  assert.equal(nearestFocus(nodes,{x:-180,y:0,k:1},1,'a'),'b');
  assert.equal(nearestFocus(nodes,{x:-360,y:0,k:2},1,'a'),'b');
  assert.equal(nearestFocus(nodes,{x:-90,y:0,k:1},1,'a'),null);
  assert.equal(nearestFocus(nodes,{x:-5000,y:0,k:1},1,'a'),null);
});
