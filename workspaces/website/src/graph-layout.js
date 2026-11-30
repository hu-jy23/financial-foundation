import { forceSimulation, forceLink, forceManyBody, forceCollide, forceRadial } from 'd3-force';

export function graphDistances(adjacency, center, limit = Infinity) {
  const distances = new Map([[center, 0]]), queue = [center];
  for (let i = 0; i < queue.length; i++) {
    const id = queue[i], depth = distances.get(id);
    if (depth >= limit) continue;
    for (const neighbor of adjacency.get(id) || []) if (!distances.has(neighbor)) { distances.set(neighbor, depth + 1); queue.push(neighbor); }
  }
  return distances;
}

// One world layout per graph. Focusing or panning never reruns the simulation.
export function buildGraphWorld(graph, origin) {
  const adjacency = new Map(graph.nodes.map(n => [n.id, []]));
  for (const e of graph.edges) { adjacency.get(e.source)?.push(e.target); adjacency.get(e.target)?.push(e.source); }
  const distances = graphDistances(adjacency, origin), first = adjacency.get(origin) || [];
  const rings = new Map();
  for (const n of graph.nodes) { const d = distances.get(n.id) ?? 8; if (!rings.has(d)) rings.set(d, []); rings.get(d).push(n.id); }
  const nodes = graph.nodes.map(n => {
    const depth = distances.get(n.id) ?? 8, ring = rings.get(depth), index = ring.indexOf(n.id);
    const angle = -Math.PI / 2 + 2 * Math.PI * index / ring.length;
    const radius = depth === 0 ? 0 : depth === 1 ? 210 : 210 + (depth - 1) * 240;
    const point = { ...n, x: Math.cos(angle) * radius, y: Math.sin(angle) * radius };
    if (depth <= 1) { point.fx = point.x; point.fy = point.y; }
    return point;
  });
  const edges = graph.edges.map(e => ({ ...e }));
  const simulation = forceSimulation(nodes).force('link', forceLink(edges).id(n => n.id).distance(190).strength(.25))
    .force('charge', forceManyBody().strength(-500)).force('collide', forceCollide(66).strength(.9))
    .force('rings', forceRadial(n => { const d = distances.get(n.id) ?? 8; return d === 0 ? 0 : d === 1 ? 210 : 210 + (d - 1) * 240; }, 0, 0).strength(.16)).stop();
  for (let i = 0; i < 320; i++) simulation.tick();
  // Keep contextual rings outside the initial clear ring, even when a highly
  // connected node is pulled inward by the force simulation.
  for (const n of nodes) {
    const depth = distances.get(n.id) ?? 8;
    if (depth < 2) continue;
    const radius = Math.hypot(n.x, n.y), minimum = 210 + (depth - 1) * 190;
    if (radius < minimum) { const factor = minimum / Math.max(radius, .001); n.x *= factor; n.y *= factor; }
  }
  const byId = new Map(nodes.map(n => [n.id, n]));
  return { nodes, edges, adjacency, byId, first };
}

export function nearestFocus(nodes, camera, scale, currentId) {
  let nearest = null, distance = Infinity;
  for (const n of nodes) {
    const d = Math.hypot(camera.x + n.x * scale * camera.k, camera.y + n.y * scale * camera.k);
    if (d < distance) { nearest = n; distance = d; }
  }
  const current = nodes.find(n => n.id === currentId);
  const currentDistance = current ? Math.hypot(camera.x + current.x * scale * camera.k, camera.y + current.y * scale * camera.k) : Infinity;
  // A small activation zone and hysteresis prevent focus flicker between nodes.
  return nearest && nearest.id !== currentId && distance < 58 && currentDistance - distance > 38 ? nearest.id : null;
}

// Distance is measured in the current viewport, so dragging and zooming reveal
// nearby context smoothly without changing the highlighted graph layers.
export function contextOpacity(node, camera, scale, width, height) {
  const dx = camera.x + node.x * scale * camera.k, dy = camera.y + node.y * scale * camera.k;
  const distance = Math.hypot(dx / (width / 2), dy / (height / 2));
  const t = Math.min(1, Math.max(0, (distance - .3) / 1.05));
  return .70 - .36 * t * t * (3 - 2 * t);
}
