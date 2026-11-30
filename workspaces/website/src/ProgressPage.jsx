import { apiFetch as fetch } from './api.js';
import React, { useEffect, useRef, useState } from 'react';
import { ArrowUpRight, BookOpen, Check, ChevronDown, ChevronRight, ExternalLink, FileText, LoaderCircle, Search, X } from 'lucide-react';
import './progress.css';

export default function ProgressPage({ onNavigate, snapshot }) {
  const [data, setData] = useState(null), [error, setError] = useState('');
  const [stageId, setStageId] = useState('step2'), [sourceFilter, setSourceFilter] = useState('all'), [query, setQuery] = useState('');
  const [docId, setDocId] = useState(null), [doc, setDoc] = useState(null), [docError, setDocError] = useState('');
  const dialog = useRef(null);
  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/project-progress', { signal: controller.signal }).then(r => { if (!r.ok) throw Error(); return r.json(); }).then(setData).catch(e => { if (e.name !== 'AbortError') setError('进度记录暂时无法读取，请刷新重试。'); });
    return () => controller.abort();
  }, [snapshot]);
  useEffect(() => {
    if (!docId) { dialog.current?.close(); return; }
    dialog.current?.showModal(); setDoc(null); setDocError('');
    const controller = new AbortController();
    fetch('/api/project-progress/document/' + encodeURIComponent(docId), { signal: controller.signal }).then(r => { if (!r.ok) throw Error(); return r.json(); }).then(setDoc).catch(e => { if (e.name !== 'AbortError') setDocError('这份记录当前不可用。'); });
    return () => controller.abort();
  }, [docId]);
  if (error) return <main className="empty-state"><h2>{error}</h2></main>;
  if (!data) return <main className="empty-state"><LoaderCircle size={22}/><p>正在读取阶段与来源记录…</p></main>;
  const stage = data.stages.find(s => s.id === stageId);
  const documentMap = new Map(data.documents.map(d => [d.id, d]));
  const refs = ids => <div className="record-links">{ids.map(id => { const d = documentMap.get(id); return d && <button key={id} disabled={!d.available} onClick={() => setDocId(id)}><FileText size={12}/>{d.title}<ArrowUpRight size={12}/></button>; })}</div>;
  const filtered = data.sources.filter(s => (sourceFilter === 'all' || s.status === sourceFilter) && `${s.id} ${s.category} ${s.title} ${s.edition}`.toLowerCase().includes(query.toLowerCase().trim()));
  const docClick = e => {
    const a = e.target.closest('a');
    if (a?.dataset.node) { e.preventDefault(); setDocId(null); onNavigate(a.dataset.node); }
    else if (a?.getAttribute('href')?.startsWith('#')) { e.preventDefault(); const id = decodeURIComponent(a.getAttribute('href').slice(1)); [...dialog.current.querySelectorAll('[id]')].find(el => el.id === id)?.scrollIntoView({ behavior: 'smooth' }); }
  };
  return <main className="progress-page">
    <header className="progress-header"><div><h1>开发进度</h1><p>{data.current}</p></div><span>阶段记录核对至 {data.reviewedOn}</span></header>
    <div className="progress-totals"><span><b>{data.counts.concepts + data.counts.mechanisms}</b> 当前节点</span><span>{data.counts.concepts} 概念 · {data.counts.mechanisms} 机制</span><span><b>{data.counts.events}</b> 事件记录</span><span>{data.counts.newNodes} 新增 · {data.counts.updatedNodes} 更新</span><button onClick={() => setDocId('plan')}>查看整体规划 <ArrowUpRight size={13}/></button></div>
    <nav className="stage-switcher" aria-label="开发阶段">{data.stages.map(s => <button key={s.id} className={`stage-tab ${stageId === s.id ? 'current-stage' : ''}`} aria-pressed={stageId === s.id} onClick={() => setStageId(s.id)}><div><span className="stage-number">Step {s.number.replace(/^0/, '') || '0'}</span><span className="progress-status">{s.status}</span></div><h2>{s.title}</h2><span className="stage-detail-link">设计、成果与来源 <ChevronRight size={14}/></span></button>)}</nav>
    <section className="stage-detail" aria-labelledby="stage-title">
      <div className="stage-section-heading"><h2 id="stage-title">Step {Number(stage.number)} · {stage.title}</h2><span className="progress-status">{stage.status}</span></div>
      <p className="stage-aim">{stage.aim}</p>
      <div className="stage-columns"><div className="stage-plan"><h3>怎么做</h3><ol>{stage.design.map((text, i) => <li key={text}><span>{String(i + 1).padStart(2, '0')}</span><p>{text}</p></li>)}</ol><div className="stage-result"><span><Check size={14}/>当前成果</span><p>{stage.result}</p></div><p className="stage-boundary">{stage.boundary}</p></div>
        <div className="stage-sources"><h3>这一阶段用了什么来源</h3><ul className="phase-source-list">{stage.sources.map(s => <li key={s.title}><BookOpen size={14}/><button onClick={() => setDocId(s.documents[0])}>{s.title}</button></li>)}</ul></div></div>
      <details className="stage-records"><summary>阶段依据与完整记录 <ChevronDown size={14}/></summary>{refs(stage.documents)}</details>
    </section>
    <section className="progress-principles"><h2>贯穿三个阶段的原则</h2><div>{data.principles.map((p, i) => <p key={p}><span>0{i + 1}</span>{p}</p>)}</div></section>
    <details className="progress-inventory"><summary><div><h2>Step1 材料库</h2><span>{data.sources.length} 组材料 · 正式接入、流程试点与取得状态</span></div><ChevronDown size={17}/></summary>
      <div className="inventory-controls"><label><Search size={14}/><input aria-label="搜索材料" value={query} onChange={e => setQuery(e.target.value)} placeholder="搜索编号、书名或领域"/></label><select aria-label="筛选材料使用状态" value={sourceFilter} onChange={e => setSourceFilter(e.target.value)}><option value="all">全部状态</option>{['已入库', '流程试走', '局部试点', '已收集', '待取得'].map(s => <option key={s}>{s}</option>)}</select><span>{filtered.length} 组</span></div>
      <div className="inventory-grid">{filtered.map(s => <article className="inventory-card" key={s.id}><div className="inventory-meta"><span>{s.id} · {s.category}</span><span className="progress-status">{s.status}</span></div><h3>{s.title}</h3><p>{s.scope}</p><details className="source-acquisition"><summary>取得范围与文件 · {s.files.length} 份 <ChevronDown size={12}/></summary><p className="source-edition">{s.edition}</p><p>{s.acquisition || '取得范围尚未登记。'}</p>{s.files.map(f => <div className="acquired-file" key={f.name}>{f.url ? <a href={f.url} target="_blank" rel="noopener noreferrer">{f.name}<ExternalLink size={11}/></a> : <span>{f.name}</span>}{f.scope && <small>{f.scope}</small>}</div>)}</details>{refs(s.documents)}</article>)}</div>{!filtered.length && <p className="muted">没有匹配的材料。</p>}
    </details>
    <section className="progress-next"><h2>下一步</h2><ol>{data.next.map(n => <li key={n}>{n}</li>)}</ol><p>{data.later}</p></section>
    <footer className="progress-footnote">{data.note}</footer>
    <dialog ref={dialog} className="project-document" onClose={() => setDocId(null)} onClick={e => { if (e.target === e.currentTarget) setDocId(null); }}><div className="project-document-shell"><header><div><FileText size={17}/><h2>{documentMap.get(docId)?.title || '项目记录'}</h2></div><button className="icon-button" aria-label="关闭项目记录" onClick={() => setDocId(null)}><X size={19}/></button></header><div className="project-document-body">{docError ? <p>{docError}</p> : doc ? <article className="prose" onClick={docClick} dangerouslySetInnerHTML={{ __html: doc.html }}/> : <p>正在打开记录…</p>}</div></div></dialog>
  </main>;
}
