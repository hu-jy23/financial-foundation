import { apiFetch as fetch } from './api.js';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowRight, ArrowUpRight, BookOpen, Check, ChevronRight, FileText, History, Maximize, Minimize, Printer, Search, X } from 'lucide-react';
import './history.css';

const parseLocation = () => {
  const p = new URLSearchParams(location.search);
  return { section: ['import', 'selection'].includes(p.get('section')) ? p.get('section') : 'overview', kind: p.get('kind') === 'mechanism' ? 'mechanism' : 'concept', snapshot: p.get('snapshot') === 'final' ? 'final' : 'original', review: ['baseline', 'independent', 'compare', 'names'].includes(p.get('review')) ? p.get('review') : 'final', query: p.get('q') || '', decision: p.get('decision') || 'all', group: p.get('group') || 'all', focus: p.get('focus') || '', document: p.get('document') || '', anchor: p.get('anchor') || '' };
};
const actionNames = { keep: '保留', exclude: '不独立建页', move_to_mechanism: '转入机制', split: '拆分', restore: '回补', remove_by_user: '移出目录' };
const Decision = ({ keep }) => <span className={`history-decision ${keep ? 'kept' : 'excluded'}`}>{keep ? <Check size={12}/> : <X size={12}/>}<span>{keep ? '保留' : '不建页'}</span></span>;

export default function HistoryPage() {
  const [data, setData] = useState(null), [error, setError] = useState(''), [state, setState] = useState(parseLocation);
  const [doc, setDoc] = useState(null), [docError, setDocError] = useState(''), [presenting, setPresenting] = useState(false);
  const dialog = useRef(null), scroll = useRef(null), tableScroll = useRef(null);
  const change = (patch, replace = false) => {
    const next = { ...state, ...patch }; setState(next);
    const p = new URLSearchParams({ view: 'history', section: next.section, kind: next.kind });
    for (const key of ['snapshot', 'review', 'decision', 'group']) if (next[key] !== ({ snapshot: 'original', review: 'final', decision: 'all', group: 'all' })[key]) p.set(key, next[key]);
    for (const [key, param] of [['query', 'q'], ['focus', 'focus'], ['document', 'document'], ['anchor', 'anchor']]) if (next[key]) p.set(param, next[key]);
    window.history[replace ? 'replaceState' : 'pushState']({}, '', '?' + p);
  };
  const switchSection = section => { change({ section, query: '', decision: 'all', group: 'all', focus: '', document: '', anchor: '' }); scroll.current?.scrollTo(0, 0); };
  const openDocument = (id, anchor = '') => change({ document: id, anchor });
  const openEntry = id => { change({ section: 'selection', kind: id.startsWith('R-') ? 'mechanism' : 'concept', query: id, review: 'final', decision: 'all', group: 'all', focus: id }); tableScroll.current?.scrollTo(0, 0); };
  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/history', { signal: controller.signal }).then(r => { if (!r.ok) throw Error(); return r.json(); }).then(setData).catch(e => { if (e.name !== 'AbortError') setError('历史版本暂时无法读取，请检查指定历史目录。'); });
    return () => controller.abort();
  }, []);
  useEffect(() => {
    const pop = () => setState(parseLocation());
    const key = e => { if (e.key === 'Escape' && !state.document) setPresenting(false); };
    window.addEventListener('popstate', pop); window.addEventListener('keydown', key);
    return () => { window.removeEventListener('popstate', pop); window.removeEventListener('keydown', key); };
  }, [state.document]);
  useEffect(() => {
    if (!state.document) { dialog.current?.close(); return; }
    if (!data) return;
    dialog.current?.showModal(); setDoc(null); setDocError('');
    const controller = new AbortController();
    fetch('/api/history/document/' + encodeURIComponent(state.document), { signal: controller.signal }).then(r => { if (!r.ok) throw Error(); return r.json(); }).then(setDoc).catch(e => { if (e.name !== 'AbortError') setDocError('这份历史记录未收录。'); });
    return () => controller.abort();
  }, [state.document, data]);
  useEffect(() => {
    if (!doc) return;
    requestAnimationFrame(() => { const target = [...dialog.current.querySelectorAll('[id]')].find(el => el.id === state.anchor); if (target) target.scrollIntoView(); else dialog.current.querySelector('.history-document-body').scrollTo(0, 0); });
  }, [doc, state.anchor]);
  const reviewKey = ['baseline', 'independent'].includes(state.review) && state.kind === 'concept' ? state.review : 'final';
  const sourceRows = data ? state.section === 'import' ? data.imports[state.snapshot][state.kind] : data.selections[state.kind] : [];
  const groups = useMemo(() => [...new Set(sourceRows.map(r => r.group))], [sourceRows]);
  const rows = useMemo(() => sourceRows.filter(row => {
    if (state.group !== 'all' && row.group !== state.group) return false;
    const terms = state.query.toLowerCase().trim().split(/\s+/).filter(Boolean);
    if (!terms.every(q => `${row.id} ${row.name} ${row.originalName} ${row.scope} ${row.group} ${row.final?.reason || ''}`.toLowerCase().includes(q))) return false;
    if (state.section === 'import') return true;
    const keep = row[reviewKey]?.keep;
    return state.decision === 'all' || state.decision === 'keep' && keep || state.decision === 'exclude' && !keep || state.decision === 'changed' && row.changed || state.decision === 'disagreement' && row.disagreement || state.decision === 'migration' && ['split', 'move_to_mechanism'].includes(row.action) || state.decision === 'renamed' && row.renamed || state.decision === 'restored' && row.restoredName;
  }), [sourceRows, state, reviewKey]);
  const selected = sourceRows.find(r => r.id === state.focus);
  const docClick = e => {
    const a = e.target.closest('a'); if (!a) return;
    if (a.dataset.historyDoc) { e.preventDefault(); openDocument(a.dataset.historyDoc, a.dataset.historyAnchor || ''); }
    else if (a.getAttribute('href')?.startsWith('#')) { e.preventDefault(); const target = a.getAttribute('href').slice(1); [...dialog.current.querySelectorAll('[id]')].find(el => el.id === target)?.scrollIntoView({ behavior: 'smooth' }); }
  };
  if (error) return <main className="empty-state"><h2>{error}</h2></main>;
  if (!data) return <main className="empty-state">正在读取历史目录与审阅记录…</main>;
  const c = data.counts, isConcept = state.kind === 'concept';
  const kept = state.section === 'selection' ? sourceRows.filter(r => r[reviewKey]?.keep).length : null;
  const evidence = id => <button className="history-record-button" onClick={() => openDocument(id)}><FileText size={12}/>查看原始记录 <ArrowUpRight size={12}/></button>;
  const linkEntry = item => <button className="history-entry-link" onClick={() => openEntry(item.id)}>{item.name}<ArrowUpRight size={12}/></button>;
  return <main ref={scroll} className={`history-page ${presenting ? 'history-presenting' : ''}`}>
    <header className="history-heading"><div><span className="history-version">历史版本 · {data.version}</span><h1>历史轨迹</h1><p>从候选目录到取舍、拆分与定稿，回看知识图谱怎样形成。</p></div><div className="history-page-actions"><button onClick={() => setPresenting(!presenting)}>{presenting ? <Minimize size={14}/> : <Maximize size={14}/>} {presenting ? '退出演示' : '演示模式'}</button><button onClick={() => window.print()}><Printer size={14}/>打印</button></div></header>
    <nav className="history-sections" aria-label="历史页面"><button className={state.section === 'overview' ? 'active' : ''} onClick={() => switchSection('overview')}><History size={15}/>发展轨迹</button><button className={state.section === 'import' ? 'active' : ''} onClick={() => switchSection('import')}><BookOpen size={15}/>Import List</button><button className={state.section === 'selection' ? 'active' : ''} onClick={() => switchSection('selection')}><Check size={15}/>Selection</button><span>确认于 {data.confirmedOn}</span></nav>
    {state.section === 'overview' ? <>
      <section className="history-metrics"><div><span>概念筛选</span><b>{c.originalConcepts}<ArrowRight size={17}/>{c.finalConcepts}</b><small>{c.excludedConcepts} 项退出独立对象目录</small></div><div><span>机制筛选</span><b>{c.reviewedMechanisms}<ArrowRight size={17}/>{c.finalMechanisms}</b><small>{c.excludedMechanisms} 项退出独立机制目录</small></div><div><span>当时的制作状态</span><b>{c.completed}<i>／{c.finalConcepts + c.finalMechanisms}</i></b><small>已完成正文／确认建图范围</small></div></section>
      <section className="history-story" aria-label="目录形成过程">{data.milestones.map((m, index) => <article key={m.title}><span className="history-step">{String(index + 1).padStart(2, '0')}</span><div><h2>{m.title}</h2><strong>{m.metric}</strong><p>{m.text}</p>{evidence(m.documentId)}</div></article>)}</section>
      <div className="history-compare-reviews"><div><h2>两份审阅怎样比较</h2><p>两份记录均保留逐项判断和理由。切换三版对照，可以看到独立筛选、159 项基线和最终确认各自的取舍。</p></div><button onClick={() => { change({ section: 'selection', kind: 'concept', review: 'compare', query: '', decision: 'all', group: 'all', focus: '' }); }}>打开三版对照 <ArrowRight size={14}/></button></div>
      <section className="history-adjustments"><article><h2>回补与移除 <span>{data.changes.length}</span></h2>{data.changes.map(row => <div className="history-change" key={row.id}><span>{row.to ? '回补' : '移除'}</span>{linkEntry(row)}</div>)}{evidence(data.refs.baseline)}</article><article><h2>对象转入机制 <span>{data.moves.length}</span></h2>{data.moves.map(row => <div className="history-pair" key={row.from.id}><span>{row.from.name}</span><ArrowRight size={12}/>{linkEntry(row.to)}</div>)}{evidence(data.refs.migration)}</article><article><h2>拆分解释职责 <span>{data.splits.length}</span></h2>{data.splits.map(row => <div className="history-split" key={row.from.id}><span>{row.from.name}</span><div>{linkEntry(row.object)}<span>＋</span>{linkEntry(row.mechanism)}</div></div>)}{evidence(data.refs.guide)}</article></section>
      <div className="history-naming"><div><h2>机制名称也经历了修订</h2><p>最终 {c.renamed} 项名称与原名不同；{c.restoredNames} 项在首次修订后恢复原名。名称恢复不改变入选结果。</p></div><button onClick={() => change({ section: 'selection', kind: 'mechanism', review: 'names', query: '', group: 'all', decision: 'all', focus: '' })}>查看命名过程 <ArrowRight size={14}/></button></div>
    </> : <>
      <div className="history-controls"><div className="history-kind"><button className={isConcept ? 'active' : ''} onClick={() => change({ kind: 'concept', query: '', decision: 'all', group: 'all', focus: '', review: 'final' })}>Concept</button><button className={!isConcept ? 'active' : ''} onClick={() => change({ kind: 'mechanism', query: '', decision: 'all', group: 'all', focus: '', review: 'final' })}>Mechanism</button></div>
        {state.section === 'import' ? <select aria-label="目录版本" value={state.snapshot} onChange={e => change({ snapshot: e.target.value, query: '', group: 'all', focus: '' })}><option value="original">筛选前候选目录</option><option value="final">最终确认目录</option></select> : <select aria-label="审阅版本" value={isConcept && state.review === 'names' ? 'final' : !isConcept && ['baseline', 'independent', 'compare'].includes(state.review) ? 'final' : state.review} onChange={e => change({ review: e.target.value, decision: 'all', focus: '' })}><option value="final">最终确认</option>{isConcept ? <><option value="baseline">159 项复审基线</option><option value="independent">288 项独立筛选</option><option value="compare">三版对照</option></> : <option value="names">命名过程</option>}</select>}
        <label className="history-search"><Search size={14}/><input aria-label="搜索历史条目" value={state.query} placeholder="名称、ID 或取舍理由" onChange={e => change({ query: e.target.value, focus: '' }, true)}/>{state.query && <button aria-label="清除历史搜索" onClick={() => change({ query: '', focus: '' }, true)}><X size={13}/></button>}</label>
        <select aria-label="历史主题分组" value={state.group} onChange={e => change({ group: e.target.value, focus: '' })}><option value="all">全部主题</option>{groups.map(g => <option key={g}>{g}</option>)}</select>
      </div>
      <div className="history-context-line"><p>{state.section === 'import' ? state.snapshot === 'original' ? `筛选前目录：${sourceRows.length} 项${isConcept ? '概念／对象' : '关系／机制'}。保留当时的候选范围和分组。` : `最终确认目录：${sourceRows.length} 项；其中 ${sourceRows.filter(r => r.status === '已完成').length} 篇正文已完成。` : `${sourceRows.length} 项受审，${kept} 项保留、${sourceRows.length - kept} 项不独立建页。点击条目查看完整理由。`}</p>{evidence(state.section === 'import' ? state.snapshot === 'original' ? data.refs.original : isConcept ? data.refs.conceptImport : data.refs.mechanismImport : isConcept ? state.review === 'independent' ? data.refs.independent : state.review === 'baseline' ? data.refs.baseline : data.refs.conceptSelection : state.review === 'names' ? data.refs.naming : data.refs.mechanismSelection)}</div>
      {state.section === 'selection' && <div className="history-decision-filters">{[['all', '全部'], ['keep', '保留'], ['exclude', '不建页'], ...(isConcept ? [['changed', `用户调整 ${data.changes.length}`], ['disagreement', '独立审阅与定稿不同'], ['migration', '迁移与拆分']] : [['renamed', `更名 ${c.renamed}`], ['restored', `恢复原名 ${c.restoredNames}`]])].map(([value, label]) => <button className={state.decision === value ? 'active' : ''} key={value} onClick={() => change({ decision: value, focus: '' })}>{label}</button>)}<span>显示 {rows.length} 项</span></div>}
      <div className="history-table-layout"><div ref={tableScroll} className="history-table-scroll"><table className="history-table"><thead><tr><th>条目</th>{state.section === 'import' ? <><th>对象边界／解释范围</th><th>当时状态</th></> : state.review === 'compare' && isConcept ? <><th>独立</th><th>基线</th><th>定稿</th><th>定稿理由</th></> : state.review === 'names' && !isConcept ? <><th>首次修订</th><th>最终名称</th><th>入选</th></> : <><th>取舍</th><th>理由</th></>}</tr></thead><tbody>{rows.map(row => <tr className={state.focus === row.id ? 'selected-history-row' : ''} key={row.id} onClick={() => change({ focus: row.id })}><td><button className="history-row-title">{state.review === 'names' && !isConcept ? row.originalName : row.name}</button><small>{row.id}</small><span className="history-row-group">{row.group}</span></td>{state.section === 'import' ? <><td><span className="history-reason">{row.scope}</span></td><td><span className="history-body-status">{row.status}</span><small>{row.priority}</small></td></> : state.review === 'compare' && isConcept ? <><td><Decision keep={row.independent.keep}/></td><td><Decision keep={row.baseline.keep}/></td><td><Decision keep={row.final.keep}/></td><td><span className="history-reason">{row.final.reason}</span></td></> : state.review === 'names' && !isConcept ? <><td>{row.firstName}</td><td>{row.name}{row.restoredName && <small>恢复原名</small>}</td><td><Decision keep={row.final.keep}/></td></> : <><td><Decision keep={row[reviewKey].keep}/>{isConcept && row.action !== 'keep' && row.action !== 'exclude' && <small>{actionNames[row.action]}</small>}</td><td><span className="history-reason">{row[reviewKey].reason}</span></td></>}</tr>)}</tbody></table>{!rows.length && <div className="empty-state">没有匹配的历史条目</div>}</div>
        <aside className="history-row-detail">{selected ? <><div className="history-detail-label">{state.section === 'import' ? '目录条目' : '取舍与演变'}<button className="icon-button" aria-label="关闭条目历史" onClick={() => change({ focus: '' })}><X size={14}/></button></div><h2>{selected.name}</h2><small className="history-id">{selected.id}</small>{selected.originalName !== selected.name && <p className="history-original-name">原名：{selected.originalName}</p>}<p className="history-detail-scope">{selected.scope}</p>
          {state.section === 'import' ? <><div className="history-detail-meta"><span>{selected.group}</span><span>{selected.priority} · {selected.status}</span></div>{selected.nodeIds?.length > 0 && <div className="history-linked-entries"><h3>当时关联的对象</h3>{selected.nodeIds.map(item => <div key={item.id}>{linkEntry(item)}</div>)}</div>}{selected.contextTerms?.length > 0 && <div className="history-context-terms"><h3>正文术语</h3><p>{selected.contextTerms.map(t => t.name).join('、')}</p></div>}{selected.documentId ? <button className="history-open-body" onClick={() => openDocument(selected.documentId)}>阅读当时的正文 <ArrowUpRight size={13}/></button> : <p className="history-pending-note">本条目在这一阶段尚无独立正文。</p>}</> : <>
            {isConcept ? [['independent', '独立筛选'], ['baseline', '159 项复审基线'], ['final', '最终确认']].map(([key, title]) => <section className="history-verdict-detail" key={key}><div><h3>{title}</h3><Decision keep={selected[key].keep}/></div><p>{selected[key].reason}</p></section>) : <><section className="history-verdict-detail"><div><h3>筛选结论</h3><Decision keep={selected.final.keep}/></div><p>{selected.final.reason}</p></section><section className="history-name-steps"><h3>命名过程</h3><p><span>原名称</span>{selected.originalName}</p><p><span>首次修订</span>{selected.firstName}</p><p><span>最终名称</span>{selected.name}</p>{selected.restoredName && <strong>用户确认恢复原名</strong>}</section></>}
            {selected.destinations?.length > 0 && <div className="history-linked-entries"><h3>对应机制</h3>{selected.destinations.map(item => <div key={item.id}>{linkEntry(item)}</div>)}</div>}
          </>}
        </> : <div className="history-select-hint"><FileText size={23}/><h2>选择一项，查看完整历史</h2><p>{state.section === 'import' ? '查看当时的范围、关联对象与正文状态。' : '展开不同审阅的取舍理由，或比较原名、首次修订与最终名称。'}</p></div>}</aside></div>
      {state.section === 'selection' && <details className="history-principles"><summary>当时的筛选原则</summary><ul>{data.principles[state.kind].map(p => <li key={p}>{p}</li>)}</ul>{evidence(data.refs.guide)}</details>}
    </>}
    <footer className="history-source-note"><p>{data.note}</p><span>来源：{data.provenance ? `Git ${data.provenance.commit.slice(0, 8)} · ${data.provenance.path}` : data.source}</span><span>快照 {data.inputHash.slice(0, 12)}</span></footer>
    <dialog ref={dialog} className="history-document" onClose={() => { if (state.document) change({ document: '', anchor: '' }, true); }} onClick={e => { if (e.target === e.currentTarget) change({ document: '', anchor: '' }, true); }}><div className="history-document-shell"><header><div><FileText size={16}/><h2>{doc?.title || '历史原始记录'}</h2></div><button className="icon-button" aria-label="关闭历史记录" onClick={() => change({ document: '', anchor: '' }, true)}><X size={18}/></button></header><div className="history-document-body">{docError ? <p>{docError}</p> : doc ? <><div className="history-document-source">{data.version} · {doc.relative}</div><article className="prose" onClick={docClick} dangerouslySetInnerHTML={{ __html: doc.html }}/></> : <p>正在读取历史原文…</p>}</div></div></dialog>
  </main>;
}
