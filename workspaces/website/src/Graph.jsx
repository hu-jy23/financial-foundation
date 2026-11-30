import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Layers3, Minus, Plus, Maximize } from 'lucide-react';
import { buildGraphWorld, graphDistances, nearestFocus, contextOpacity } from './graph-layout.js';

const typeName = type => type === 'concept' ? '概念' : '机制';
const color = n => n.type === 'mechanism' ? '#bb8156' : '#497968';

export default function Graph({ graph, selected, onSelect, onFocus, onRead }) {
  const [depth, setDepth] = useState(1), [camera, setCamera] = useState({ x: 0, y: 0, k: 1 });
  const [compact, setCompact] = useState(false), [panning, setPanning] = useState(false), [recentering, setRecentering] = useState(false);
  const origin = useRef(selected), svgRef = useRef(null), drag = useRef(null), moved = useRef(false);
  const cameraRef = useRef(camera), autoFocus = useRef(null), lastFocus = useRef(0), live = useRef(null);
  const world = useMemo(() => buildGraphWorld(graph, origin.current), [graph]);
  const width = compact ? 430 : 900, height = compact ? 440 : 540, scale = compact ? .72 : 1;
  const distances = useMemo(() => graphDistances(world.adjacency, selected, depth + 1), [world, selected, depth]);
  const nodes = world.nodes.filter(n => distances.has(n.id)).sort((a, b) => distances.get(b.id) - distances.get(a.id));
  const edges = world.edges.filter(e => distances.has(e.source.id) && distances.has(e.target.id));
  const opacities = new Map(nodes.map(n => [n.id, distances.get(n.id) > depth ? contextOpacity(n, camera, scale, width, height) : 1]));
  live.current = { selected, nodes, scale, onFocus, onSelect };
  const setViewCamera = next => { cameraRef.current = next; setCamera(next); };
  const recenter = (id, resetZoom = false, animate = true) => {
    const n = world.byId.get(id); if (!n) return;
    setRecentering(animate);
    const k = resetZoom ? 1 : cameraRef.current.k;
    setViewCamera({ x: -n.x * scale * k, y: -n.y * scale * k, k });
  };
  useEffect(() => {
    const observer = new ResizeObserver(entries => setCompact(entries[0].contentRect.width < 550));
    observer.observe(svgRef.current); return () => observer.disconnect();
  }, []);
  const previousScale = useRef(scale);
  useEffect(() => {
    if (previousScale.current !== scale) { previousScale.current = scale; autoFocus.current = null; recenter(selected, false, false); return; }
    if (autoFocus.current === selected) { autoFocus.current = null; return; }
    recenter(selected);
  }, [selected, world, scale]);
  const zoom = delta => {
    setRecentering(false);
    const c = cameraRef.current, k = Math.min(3, Math.max(.35, c.k * delta)), ratio = k / c.k;
    setViewCamera({ x: c.x * ratio, y: c.y * ratio, k });
  };
  const focusNearCenter = force => {
    if (!force && performance.now() - lastFocus.current < 120) return;
    const current = live.current, id = nearestFocus(current.nodes, cameraRef.current, current.scale, current.selected);
    if (!id) return;
    autoFocus.current = id; lastFocus.current = performance.now();
    live.current.selected = id;
    (current.onFocus || current.onSelect)(id);
  };
  const finish = e => {
    const session = drag.current;
    if (!session || session.pointerId !== e.pointerId) return;
    drag.current = null;
    if (session.dragging && e.type !== 'pointercancel') focusNearCenter(true);
    setPanning(false);
    if (svgRef.current?.hasPointerCapture(e.pointerId)) svgRef.current.releasePointerCapture(e.pointerId);
  };
  const start = e => {
    if (e.button !== 0 || drag.current) return;
    const matrix = svgRef.current?.getScreenCTM(); if (!matrix) return;
    const inverse = matrix.inverse(), point = new DOMPoint(e.clientX, e.clientY).matrixTransform(inverse);
    moved.current = false;
    drag.current = { pointerId: e.pointerId, clientX: e.clientX, clientY: e.clientY, x: point.x, y: point.y, cx: cameraRef.current.x, cy: cameraRef.current.y, inverse, dragging: false };
  };
  useEffect(() => {
    const move = e => {
      const session = drag.current, svg = svgRef.current;
      if (!session || !svg || session.pointerId !== e.pointerId) return;
      if (!(e.buttons & 1)) { finish(e); return; }
      if (!session.dragging && Math.hypot(e.clientX - session.clientX, e.clientY - session.clientY) < 4) return;
      const point = new DOMPoint(e.clientX, e.clientY).matrixTransform(session.inverse);
      const x = session.cx + point.x - session.x, y = session.cy + point.y - session.y;
      if (!Number.isFinite(x) || !Number.isFinite(y)) return;
      if (!session.dragging) setPanning(true);
      session.dragging = true; moved.current = true;
      if (!svg.hasPointerCapture(e.pointerId)) { try { svg.setPointerCapture(e.pointerId); } catch {} }
      if (e.cancelable) e.preventDefault();
      // Scalar coordinates and the live camera survive batched end events.
      setViewCamera({ ...cameraRef.current, x, y });
      focusNearCenter(false);
    };
    window.addEventListener('pointermove', move, { passive: false });
    window.addEventListener('pointerup', finish); window.addEventListener('pointercancel', finish);
    return () => {
      window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', finish); window.removeEventListener('pointercancel', finish);
      const id = drag.current?.pointerId; drag.current = null;
      if (id !== undefined && svgRef.current?.hasPointerCapture(id)) svgRef.current.releasePointerCapture(id);
    };
  }, []);
  const choose = id => { if (id === selected) recenter(id); else onSelect(id); };
  return <section className={`graph-panel ${panning ? 'is-panning' : ''} ${recentering ? 'is-recentering' : ''}`} aria-label="局部知识关系图" data-focus={selected} data-highlight-depth={depth}>
    <div className="graph-top"><div><span className="graph-live-dot"/>焦点关系图 <small>{distances.size} 个节点 · 外一层淡显</small></div><div className="highlight-switch" role="group" aria-label="高亮范围">{[1, 2].map(level => <button key={level} aria-pressed={depth === level} onClick={() => setDepth(level)}><Layers3 size={12}/>{level === 1 ? '高亮一层' : '高亮二层'}</button>)}</div></div>
    <svg ref={svgRef} className="graph-svg" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="可交互关系图，拖入中心切换焦点，外一层淡显" onWheel={e => zoom(e.deltaY > 0 ? .92 : 1.08)} onPointerDown={start}>
      <defs><pattern id="dots" width="23" height="23" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r=".7" fill="#cfc3ae"/></pattern><radialGradient id="map-glow"><stop stopColor="#eee1c9" stopOpacity=".8"/><stop offset="1" stopColor="#faf6ed" stopOpacity="0"/></radialGradient></defs>
      <rect width={width} height={height} fill="url(#dots)"/><ellipse cx={width / 2} cy={height / 2} rx={width * .4} ry={height * .45} fill="url(#map-glow)"/>
      <g className="graph-world" transform={`translate(${width / 2 + camera.x},${height / 2 + camera.y}) scale(${scale * camera.k})`}>
        {edges.map(e => { const faded = Math.max(distances.get(e.source.id), distances.get(e.target.id)) > depth; return <line className="graph-edge" key={[e.source.id, e.target.id].sort().join(':')} data-context={faded} x1={e.source.x} y1={e.source.y} x2={e.target.x} y2={e.target.y} stroke="#718f7e" strokeWidth="1.7" opacity={faded ? .12 + .24 * (Math.min(opacities.get(e.source.id), opacities.get(e.target.id)) - .34) / .36 : .8}><title>{e.kind}：{e.source.title} ↔ {e.target.title}</title></line>; })}
        {nodes.map(n => { const focused = n.id === selected, layer = distances.get(n.id), faded = layer > depth; return <g className={`graph-node ${focused ? 'focused' : ''} ${faded ? 'context-node' : 'highlight-node'}`} data-node-id={n.id} data-layer={layer} data-context={faded} opacity={opacities.get(n.id)} key={n.id} transform={`translate(${n.x},${n.y})`} role="button" tabIndex={0} aria-label={`${typeName(n.type)}：${n.title}`} onClick={() => { if (!moved.current) choose(n.id); }} onDoubleClick={() => { if (!moved.current) onRead(n.id); }} onKeyDown={e => { if (e.key === 'Enter') onRead(n.id); else if (e.key === ' ') { e.preventDefault(); choose(n.id); } }}>
          <title>{n.title} · {typeName(n.type)} · {faded ? '外圈关联' : focused ? '当前焦点' : `第${layer}层`}</title>
          <rect className="node-hit-area" x="-80" y="-35" width="160" height="105" fill="transparent"/>
          {focused && <circle r="44" fill="#e3d8c4" fillOpacity=".65" stroke="#b49d78" strokeOpacity=".35"/>}
          {n.type === 'concept' ? <circle className="node-shape" r={focused ? 30 : 22} fill={focused ? '#244e41' : '#fffaf0'} stroke={color(n)} strokeWidth="1.6"/> : <rect className="node-shape" x="-18" y="-18" width="36" height="36" rx="6" transform="rotate(45)" fill="#faf1e7" stroke={color(n)} strokeWidth="1.4"/>}
          {n.type === 'concept' ? <circle r="5" fill={focused ? '#e2eddc' : '#497968'}/> : <path d="M -6 0 L 6 0 M 2 -4 L 6 0 L 2 4" fill="none" stroke="#a56c43" strokeWidth="1.8"/>}
          <text y={focused ? 61 : 49} textAnchor="middle" fill={focused ? '#252525' : '#484848'} fontWeight={focused ? 600 : 450} fontSize="12.5" paintOrder="stroke" stroke="#faf6ed" strokeWidth="4" strokeLinejoin="round">{n.title.length > (compact ? 9 : 10) ? <><tspan x="0">{n.title.slice(0, compact ? 9 : 10)}</tspan><tspan x="0" dy="17">{n.title.slice(compact ? 9 : 10, compact ? 18 : undefined)}{compact && n.title.length > 18 ? '…' : ''}</tspan></> : n.title}</text>
        </g>; })}
      </g>
    </svg>
    {distances.size === 1 && <div className="graph-empty">该条目尚无显式关联，可从列表继续阅读。</div>}
    <div className="graph-bottom"><div className="graph-legend"><span><i className="legend-concept"/>概念</span><span><i className="legend-mechanism"/>机制</span><span className="legend-edge">— 显式关联</span></div><div className="graph-controls"><button aria-label="缩小地图" title="缩小" onClick={() => zoom(.8)}><Minus size={16}/></button><span>{Math.round(camera.k * 100)}%</span><button aria-label="放大地图" title="放大" onClick={() => zoom(1.25)}><Plus size={16}/></button><i/><button aria-label="重置地图视角" title="重置视角" onClick={() => recenter(selected, true)}><Maximize size={15}/></button></div></div>
    <div className="map-caption">拖入中央切换焦点 · 外圈可继续探索 · 双击阅读</div>
  </section>;
}
