import { apiFetch as fetch, isHosted } from './api.js';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import Graph from './Graph.jsx';
import { Search, Network, LibraryBig, ArrowUpRight, ArrowRight, ChevronRight, ChevronDown, BookOpen, Bookmark, SlidersHorizontal, X, Plus, Minus, Maximize, CircleHelp, RefreshCw, Check, PanelLeftClose, PanelLeftOpen, Layers3, Clock3, Compass } from 'lucide-react';
import 'katex/dist/katex.min.css';
import './style.css';
import ProgressPage from './ProgressPage.jsx';
import HistoryPage from './HistoryPage.jsx';
import SourcesPage from './SourcesPage.jsx';

const typeName = type => ({ concept: '概念', mechanism: '机制', event: '事件分析', source: '来源记录' }[type] || '记录');
const cleanSummary = text => String(text || '').replace(/<\/?[A-Za-z][^>]*(?:>|$)/g, '').replace(/\bS-[A-Z0-9-]+\b/g, '').trim();
const initial = new URLSearchParams(location.search);
const safeStore = { read(key, fallback) { try { return JSON.parse(localStorage.getItem(key)) || fallback; } catch { return fallback; } }, write(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch {} } };

function App() {
  const [graph, setGraph] = useState(null), [error, setError] = useState(''), [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState(initial.get('node') || 'C-IR-POLICY');
  const [view, setView] = useState(['read', 'list', 'progress', 'history', 'sources'].includes(initial.get('view')) ? initial.get('view') : 'map');
  const [query, setQuery] = useState(''), [group, setGroup] = useState('all'), [filter, setFilter] = useState('all');
  const [nav, setNav] = useState('explore'), [document, setDocument] = useState(null), [docError, setDocError] = useState('');
  const [saved, setSaved] = useState(() => safeStore.read('atlas-saved', []));
  const [recent, setRecent] = useState(() => safeStore.read('atlas-recent', []));
  const [sourcePreview, setSourcePreview] = useState(null);
  const [collapsed, setCollapsed] = useState(false), [preview, setPreview] = useState(null), [help, setHelp] = useState(false);
  const searchRef = useRef(null), articleRef = useRef(null);
  const fetchGraph = async () => { setLoading(true); setError(''); try { const r = await fetch('/api/graph'); if (!r.ok) throw Error(); setGraph(await r.json()); } catch { setError('知识库加载失败，请刷新后重试。'); } finally { setLoading(false); } };
  useEffect(() => { fetchGraph(); }, []);
  useEffect(() => {
    const key = e => { if ((e.ctrlKey || e.metaKey) && e.key === 'k') { e.preventDefault(); searchRef.current?.focus(); } if (e.key === 'Escape') { setPreview(null); setSourcePreview(null); setHelp(false); } };
    window.addEventListener('keydown', key); return () => window.removeEventListener('keydown', key);
  }, []);
  useEffect(() => {
    const pop = () => { const p = new URLSearchParams(location.search); setSelected(p.get('node') || 'C-IR-POLICY'); setView(['read', 'list', 'progress', 'history', 'sources'].includes(p.get('view')) ? p.get('view') : 'map'); };
    window.addEventListener('popstate', pop); return () => window.removeEventListener('popstate', pop);
  }, []);
  useEffect(() => { safeStore.write('atlas-saved', saved); }, [saved]);
  useEffect(() => { safeStore.write('atlas-recent', recent); }, [recent]);
  useEffect(() => {
    if (!graph) return;
    const controller = new AbortController(); setDocument(null); setDocError('');
    fetch('/api/node/' + encodeURIComponent(selected), { signal: controller.signal }).then(r => { if (!r.ok) throw Error(); return r.json(); }).then(data => setDocument(data)).catch(e => { if (e.name !== 'AbortError') setDocError('条目读取失败，可能已被移动或删除。'); });
    return () => controller.abort();
  }, [selected, graph]);
  useEffect(() => {
    if (view !== 'read' || !document) return;
    setRecent(prev => [selected, ...prev.filter(id => id !== selected)].slice(0, 20));
    const anchor = new URLSearchParams(location.search).get('anchor');
    requestAnimationFrame(() => { if (anchor) window.document.getElementById(anchor)?.scrollIntoView(); else articleRef.current?.scrollTo(0, 0); });
  }, [document, view]);
  const navigate = (id, nextView = view, anchor = '', replace = false) => {
    setSelected(id); setView(nextView); setPreview(null); setSourcePreview(null);
    const url = new URL(location.href); url.search = new URLSearchParams({ node: id, view: nextView, ...(anchor ? { anchor } : {}) }); history[replace ? 'replaceState' : 'pushState']({}, '', url);
  };
  const toggleSaved = id => setSaved(prev => prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]);
  const nodes = graph?.nodes || [], edges = graph?.edges || [];
  const byId = useMemo(() => new Map([...nodes, ...(graph?.documents || [])].map(n => [n.id, n])), [nodes, graph]);
  const active = byId.get(selected);
  const neighbors = useMemo(() => edges.filter(e => e.source === selected || e.target === selected).map(e => byId.get(e.source === selected ? e.target : e.source)).filter(Boolean), [edges, selected, byId]);
  const groups = useMemo(() => { const result = new Map(); for (const n of nodes) { const key = `${n.type}:${n.group}`; if (!result.has(key)) result.set(key, { key, title: n.groupTitle, type: n.type, count: 0 }); result.get(key).count++; } return [...result.values()]; }, [nodes]);
  const filtered = useMemo(() => {
    const terms = query.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
    const pool = [...nodes, ...(graph?.documents || [])].filter(n => (nav !== 'events' || n.type === 'event') && (nav !== 'explore' || !!query || ['concept', 'mechanism'].includes(n.type)) && (filter === 'all' || n.type === filter) && (group === 'all' || `${n.type}:${n.group}` === group) && (nav !== 'saved' || saved.includes(n.id)) && (nav !== 'recent' || recent.includes(n.id)));
    const text = n => `${n.title} ${n.scope} ${n.summary} ${n.id} ${n.groupTitle}`.toLocaleLowerCase();
    let result = pool.filter(n => terms.every(q => text(n).includes(q)));
    if (!result.length && query.trim() && typeof Intl.Segmenter === 'function') {
      const stop = new Set(['如何', '怎样', '怎么', '为什么', '什么', '是否', '一个', '哪些', '有什么', '影响']);
      const words = [...new Intl.Segmenter('zh-CN', { granularity: 'word' }).segment(query.toLocaleLowerCase())].filter(s => s.isWordLike && s.segment.length > 1 && !stop.has(s.segment)).map(s => s.segment);
      if (words.length) result = pool.filter(n => words.every(q => text(n).includes(q)));
    }
    return result.sort((a, b) => nav === 'recent' ? recent.indexOf(a.id) - recent.indexOf(b.id) : query ? Number(!a.title.includes(query)) - Number(!b.title.includes(query)) : 0);
  }, [nodes, graph, query, filter, group, nav, saved, recent]);
  const displayView = ['progress', 'history', 'sources'].includes(view) ? view : query || nav !== 'explore' || group !== 'all' || filter !== 'all' ? (view === 'read' ? 'read' : 'list') : view;
  const chooseGroup = key => { setGroup(key); setNav('explore'); setView('list'); };
  const openProgress = () => { setQuery(''); setGroup('all'); setFilter('all'); setNav('explore'); navigate(selected, 'progress'); };
  const openSources = () => { setQuery(''); setGroup('all'); setFilter('all'); setNav('explore'); navigate(selected, 'sources'); };
  const openHistory = () => { setQuery(''); setGroup('all'); setFilter('all'); setNav('explore'); navigate(selected, 'history'); };
  const reset = () => { setQuery(''); setGroup('all'); setFilter('all'); setNav('explore'); navigate(nodes.some(n => n.id === selected) ? selected : 'C-IR-POLICY', 'map'); };
  const reload = async () => { try { const r = await fetch('/api/reload', { method: 'POST' }); if (!r.ok) throw Error(); await fetchGraph(); } catch { setError('重新读取失败，请检查知识库格式。'); } };
  const contentClick = e => {
    const a = e.target.closest('a'); if (!a) return;
    if (a.dataset.node) { e.preventDefault(); const p = new URL(a.href).searchParams; navigate(a.dataset.node, 'read', p.get('anchor') || ''); }
    else if (a.getAttribute('href')?.startsWith('#')) {
      e.preventDefault(); const id = decodeURIComponent(a.getAttribute('href').slice(1)); const target = window.document.getElementById(id);
      if (/^S-/.test(id) && target) { const block = target.closest('p') || target.nextElementSibling; setSourcePreview({ id, html: block?.innerHTML || target.outerHTML }); }
      else target?.scrollIntoView({ behavior: 'smooth' });
    }
  };
  const contentHover = e => { const a = e.target.closest('a[data-node]'); if (a) setPreview(byId.get(a.dataset.node)); };

  return <div className={`app ${collapsed ? 'sidebar-collapsed' : ''}`}>
    <aside className="sidebar">
      <button className="brand" onClick={reset}><span className="brand-mark"><Network size={23}/></span><span>经纬<span className="brand-sub">FINANCIAL ATLAS</span></span></button>
      <div className="workspace-label">知识空间 <span className="local-dot"/> {isHosted ? '在线' : '本地'}</div>
      <nav className="main-nav" aria-label="主要导航">
        <button className={nav === 'explore' && !['progress', 'history', 'sources'].includes(view) ? 'active' : ''} onClick={reset}><Compass size={18}/>探索地图<span className="nav-count">{nodes.length || '—'}</span></button>
        <button className={nav === 'events' ? 'active' : ''} onClick={() => { setNav('events'); setView('list'); setQuery(''); setGroup('all'); setFilter('all'); }}><Clock3 size={17}/>事件分析<span className="nav-count">{graph?.documents?.filter(n => n.type === 'event').length || '—'}</span></button>
        <button className={nav === 'saved' ? 'active' : ''} onClick={() => { setNav('saved'); setView('list'); setQuery(''); setGroup('all'); setFilter('all'); }}><Bookmark size={17}/>我的收藏<span className="nav-count">{saved.length}</span></button>
        <button className={nav === 'recent' ? 'active' : ''} onClick={() => { setNav('recent'); setView('list'); setQuery(''); setGroup('all'); setFilter('all'); }}><Clock3 size={17}/>最近阅读</button>
        <button className={view === 'progress' ? 'active' : ''} onClick={openProgress}><Layers3 size={17}/>开发进度</button>
        <button className={view === 'history' ? 'active' : ''} onClick={openHistory}><Clock3 size={17}/>历史轨迹</button>
        <button className={view === 'sources' ? 'active' : ''} onClick={openSources}><BookOpen size={17}/>Source 整合</button>
      </nav>
      <div className="sidebar-divider"/>
      <div className="nav-label">知识主题 <span>{groups.filter(g => g.type === 'concept').length}</span></div>
      <div className="topics">{groups.filter(g => g.type === 'concept').map(g => <button title={g.title} className={group === g.key ? 'selected-topic' : ''} key={g.key} onClick={() => chooseGroup(g.key)}><span className="topic-dot"/><span>{g.title}</span><small>{g.count}</small></button>)}</div>
      <div className="sidebar-bottom"><span className="seed-icon"><Layers3 size={18}/></span><div>持续生长的知识地图<small>Step 2 · 事件积累</small></div><button className="icon-button" title="使用说明" aria-label="使用说明" onClick={() => setHelp(true)}><CircleHelp size={17}/></button></div>
    </aside>

    <div className="main-shell">
      <header className="topbar">
        <div className="breadcrumb"><button className="icon-button" title="折叠导航" aria-label="切换导航" onClick={() => setCollapsed(!collapsed)}>{collapsed ? <PanelLeftOpen size={18}/> : <PanelLeftClose size={18}/>}</button><span>知识空间</span><ChevronRight size={13}/><strong>{displayView === 'sources' ? 'Source 整合' : displayView === 'history' ? '历史轨迹' : displayView === 'progress' ? '开发进度' : displayView === 'read' ? '条目阅读' : nav === 'saved' ? '我的收藏' : nav === 'recent' ? '最近阅读' : '探索地图'}</strong></div>
        <label className="search-box"><Search size={16}/><input ref={searchRef} aria-label="搜索知识库" placeholder="搜索概念、机制或一个问题…" value={query} onChange={e => { setQuery(e.target.value); setView('list'); }}/>{query ? <button aria-label="清除搜索" onClick={() => setQuery('')}><X size={14}/></button> : <kbd>Ctrl K</kbd>}</label>
        <button className="sync-button" title={isHosted ? '刷新已发布内容' : '重新读取本地知识库'} onClick={reload}><RefreshCw size={14}/><span>刷新内容</span></button>
      </header>
      <nav className="mobile-nav" aria-label="手机导航"><button className={nav === 'events' ? 'active' : ''} onClick={() => { setNav('events'); setView('list'); setQuery(''); setGroup('all'); setFilter('all'); }}><Clock3 size={14}/>事件</button><button className={nav === 'explore' && !['progress', 'history', 'sources'].includes(view) ? 'active' : ''} onClick={reset}><Compass size={14}/>探索</button><button className={nav === 'saved' ? 'active' : ''} onClick={() => { setNav('saved'); setView('list'); setQuery(''); setGroup('all'); setFilter('all'); }}><Bookmark size={14}/>收藏 {saved.length || ''}</button><button className={nav === 'recent' ? 'active' : ''} onClick={() => { setNav('recent'); setView('list'); setQuery(''); setGroup('all'); setFilter('all'); }}><Clock3 size={14}/>最近阅读</button><button className={view === 'progress' ? 'active' : ''} onClick={openProgress}><Layers3 size={14}/>进度</button><button className={view === 'history' ? 'active' : ''} onClick={openHistory}><Clock3 size={14}/>历史</button><button className={view === 'sources' ? 'active' : ''} onClick={openSources}><BookOpen size={14}/>Source</button></nav>

      {error ? <div className="error-state"><CircleHelp size={26}/><h2>{error}</h2><button className="primary-button" onClick={fetchGraph}>重试</button></div> : loading && !graph ? <div className="error-state">正在展开知识地图…</div> : <>
      {displayView === 'sources' ? <SourcesPage snapshot={graph?.manifest.loadedAt}/> : displayView === 'history' ? <HistoryPage/> : displayView === 'progress' ? <ProgressPage snapshot={graph?.manifest.loadedAt} onNavigate={id => { setNav('explore'); setQuery(''); setGroup('all'); setFilter('all'); navigate(id, 'read'); }}/> : displayView !== 'read' ? <>
        <div className="explorer-toolbar"><div className="view-tabs"><button className={displayView === 'map' ? 'selected' : ''} onClick={reset}><Network size={16}/>关系地图</button><button className={displayView === 'list' ? 'selected' : ''} onClick={() => setView('list')}><LibraryBig size={16}/>条目列表</button></div><div className="catalog-stats" aria-label="知识库统计"><span><b>{nodes.filter(n => n.type === 'concept').length}</b> 概念</span><span><b>{nodes.filter(n => n.type === 'mechanism').length}</b> 机制</span><span><b>{edges.length}</b> 关联</span></div><div className="filters"><SlidersHorizontal size={15}/><select aria-label="筛选条目类型" value={filter} onChange={e => setFilter(e.target.value)}><option value="all">全部类型</option><option value="concept">概念</option><option value="mechanism">机制</option></select><select aria-label="筛选知识主题" value={group} onChange={e => setGroup(e.target.value)}><option value="all">全部主题</option>{groups.map(g => <option key={g.key} value={g.key}>{typeName(g.type)} · {g.title}</option>)}</select></div></div>
        <div className="explorer-body">
          <main className="explorer-main">
            {displayView === 'map' ? <Graph graph={graph} selected={nodes.some(n => n.id === selected) ? selected : 'C-IR-POLICY'} onSelect={id => navigate(id, 'map')} onFocus={id => navigate(id, 'map', '', true)} onRead={id => navigate(id, 'read')}/> : <div className="list-panel"><div className="list-heading"><span>{query ? `“${query}”的搜索结果` : nav === 'events' ? '事件分析' : nav === 'saved' ? '已收藏条目' : nav === 'recent' ? '阅读记录' : group === 'all' ? '全部条目' : groups.find(g => g.key === group)?.title}</span><small>{filtered.length} 个条目</small></div>{filtered.length ? <div className="node-grid">{filtered.map(n => <button className={`node-card ${selected === n.id ? 'node-card-active' : ''}`} key={n.id} onClick={() => navigate(n.id, 'read')}><div><TypeBadge node={n}/><ArrowUpRight size={16}/></div><h3>{n.title}</h3><p>{n.scope || n.summary}</p><footer>{n.groupTitle}<span>{n.sourceCount} 个来源</span></footer></button>)}</div> : <div className="empty-state"><Search size={30}/><h3>{nav === 'saved' ? '还没有收藏' : nav === 'recent' ? '还没有阅读记录' : '没有找到匹配条目'}</h3><p>{nav === 'saved' ? '在条目详情点击书签，方便下次重访。' : nav === 'recent' ? '打开一篇条目，这里会自动记录。' : '试试“利率”“商业银行”或减少筛选条件。'}</p><button className="text-button" onClick={reset}>返回探索地图 <ArrowRight size={14}/></button></div>}</div>}
            <div className="explore-footer"><span><span className="live-dot"/> 知识库 · 内容可持续修订</span><button onClick={() => setHelp(true)}>关于这张地图 <ArrowUpRight size={12}/></button></div>
          </main>
          <aside className="context-panel">{active ? <><div className="context-heading"><span>节点详情</span><button className={`icon-button ${saved.includes(selected) ? 'is-saved' : ''}`} aria-label={saved.includes(selected) ? '取消收藏' : '收藏条目'} title="收藏条目" onClick={() => toggleSaved(selected)}><Bookmark size={17} fill={saved.includes(selected) ? 'currentColor' : 'none'}/></button></div><TypeBadge node={active}/><h2>{active.title}</h2>{active.parentIds?.length > 0 && <div className="parent-links">父项：{active.parentIds.map(id => <button className="text-button" key={id} onClick={() => navigate(id, 'read')}>{byId.get(id)?.title || id}</button>)}</div>}<p className="context-summary">{cleanSummary(active.summary)}</p><button className="primary-button full-width" onClick={() => navigate(selected, 'read')}>阅读完整条目 <ArrowUpRight size={16}/></button><div className="context-meta"><span>所属主题<strong>{active.groupTitle}</strong></span><span>来源记录<strong>{active.sourceCount} 份</strong></span></div><div className="context-section-title">相邻知识 <span>{neighbors.length}</span></div><div className="neighbor-list">{neighbors.length ? neighbors.map(n => <button key={n.id} onClick={() => navigate(n.id, 'map')}><span className={`mini-node ${n.type}`}/><span>{n.title}<small>{typeName(n.type)}</small></span><ChevronRight size={14}/></button>) : <p className="muted">暂未记录显式关联，可从分类列表继续探索。</p>}</div><div className="context-tip"><BookOpen size={17}/><p>理解一条机制，也需要理解它成立的条件。<span>打开全文，查看解释与来源。</span></p></div></> : <div className="empty-state">选择一个节点开始探索</div>}</aside>
        </div>
      </> : <div className="reading-layout"><main className="reading-main" ref={articleRef}>
        <div className="reading-tools"><button className="text-button" onClick={() => { setQuery(''); setGroup('all'); setFilter('all'); setNav('explore'); navigate(['concept', 'mechanism'].includes(document?.type) ? selected : document?.related?.find(n => ['concept', 'mechanism'].includes(n.type))?.id || 'C-IR-POLICY', 'map'); }}><Network size={15}/>在地图中查看</button><button className={`text-button ${saved.includes(selected) ? 'is-saved' : ''}`} onClick={() => toggleSaved(selected)}><Bookmark size={15} fill={saved.includes(selected) ? 'currentColor' : 'none'}/>{saved.includes(selected) ? '已收藏' : '收藏条目'}</button></div>
        {docError ? <div className="empty-state"><h2>{docError}</h2><button className="text-button" onClick={reset}>返回地图</button></div> : document ? <><div className="article-title"><TypeBadge node={document}/><h1>{document.title}</h1><div><span>{document.groupTitle}</span><span>{document.sourceCount} 份来源</span>{document.evidenceAsOf && <span>资料截至 {document.evidenceAsOf}</span>}</div>{document.evidenceScope && <p className="article-scope">{document.evidenceScope}</p>}</div>{document.parentIds?.length > 0 && <div className="parent-links">父项：{document.parentIds.map(id => <button className="text-button" key={id} onClick={() => navigate(id, 'read')}>{byId.get(id)?.title || id}</button>)}</div>}<div className="review-note"><Check size={14}/>{(document.status === 'step2_reviewed' || document.editingStatus === 'step2_reviewed') ? '包含 Step 2 已审内容；资料截止和采用范围以正文为准。' : document.status === 'step1_reviewed' ? '包含 Step 1 已审增量；复核范围以正文说明为准。' : 'Step 0 原型条目；内容与结构仍可随来源修订。'}</div><article className="prose" onClick={contentClick} onMouseOver={contentHover} dangerouslySetInnerHTML={{ __html: document.html }}/><div className="article-end"><span>继续沿关联探索</span><div>{neighbors.slice(0, 4).map(n => <button key={n.id} onClick={() => navigate(n.id, 'read')}>{n.title}<ArrowUpRight size={14}/></button>)}</div></div></> : <div className="empty-state">正在打开条目…</div>}
      </main><aside className="reading-aside"><div className="context-section-title">本页目录</div><nav aria-label="文章目录" className="toc">{document?.headings.map(h => <button className={h.level === 'h3' ? 'toc-sub' : ''} key={h.id} onClick={() => window.document.getElementById(h.id)?.scrollIntoView({ behavior: 'smooth' })}>{h.title}</button>)}</nav><div className="context-section-title">相关知识 <span>{document?.related?.length || neighbors.length}</span></div><div className="compact-neighbors">{(document?.related || neighbors).map(n => <button key={n.id} onClick={() => navigate(n.id, 'read')}><span className={`mini-node ${n.type}`}/>{n.title}<ChevronRight size={13}/></button>)}</div>{preview && <div className="preview-card"><button className="icon-button preview-close" aria-label="关闭预览" onClick={() => setPreview(null)}><X size={14}/></button><TypeBadge node={preview}/><h3>{preview.title}</h3><p>{preview.summary}</p><button className="text-button" onClick={() => navigate(preview.id, 'read')}>打开条目 <ArrowUpRight size={14}/></button></div>}</aside></div>}
      </>}
    </div>
    {sourcePreview && <section className="source-preview" role="dialog" aria-label="来源预览"><div className="source-preview-title"><BookOpen size={15}/><span>来源与覆盖范围</span><button className="icon-button" aria-label="关闭来源预览" onClick={() => setSourcePreview(null)}><X size={16}/></button></div><div className="source-preview-content prose" onClick={contentClick} dangerouslySetInnerHTML={{ __html: sourcePreview.html }}/><button className="text-button" onClick={() => { window.document.getElementById(sourcePreview.id)?.scrollIntoView({ behavior: 'smooth' }); setSourcePreview(null); }}>在正文中定位 <ArrowRight size={14}/></button></section>}
    {help && <div className="modal-backdrop" onClick={() => setHelp(false)}><section className="help-modal" role="dialog" aria-modal="true" aria-label="关于知识地图" onClick={e => e.stopPropagation()}><button className="icon-button modal-close" aria-label="关闭说明" onClick={() => setHelp(false)}><X size={19}/></button><span className="eyebrow">ABOUT THE ATLAS</span><h2>让知识相互连接。</h2><p>地图展示 Markdown 知识库的内容。圆形表示概念，菱形表示机制；连线来自条目的显式节点元数据，表示涉及或相关，不自动表示因果。</p><p>单击节点查看详情，双击阅读全文。滚轮缩放，拖动图谱将节点移入中央切换焦点；高亮层数之外再淡显一层。搜索支持标题、解释、节点 ID 和主题。</p><p>条目内容保持暂定性。来源日期、版本与复核范围请以每篇正文为准。收藏及阅读记录保存在当前浏览器。</p><div className="build-info"><span>内容快照 {graph?.manifest.inputHash.slice(0, 12)}</span><span>Git {graph?.manifest.commit?.slice(0, 8) || '未知'}{graph?.manifest.dirty ? ' · 包含未提交修改' : ''}</span><span>{graph?.issues.length || 0} 个关联检查问题</span></div></section></div>}
  </div>;
}

function TypeBadge({ node }) { return <span className={`type-badge ${node.type}`}><span className={`mini-node ${node.type}`}/>{typeName(node.type)}</span>; }

createRoot(window.document.getElementById('root')).render(<App/>);
