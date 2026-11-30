import { apiFetch as fetch } from './api.js';
import React, { useEffect, useState } from 'react';
import './sources.css';

export default function SourcesPage({ snapshot }) {
  const [stages, setStages] = useState([]), [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController(); setError('');
    fetch('/api/sources', { signal: controller.signal })
      .then(r => { if (!r.ok) throw Error(); return r.json(); })
      .then(data => setStages(data.stages))
      .catch(e => { if (e.name !== 'AbortError') setError('来源读取失败'); });
    return () => controller.abort();
  }, [snapshot]);
  return <main className="sources-page" aria-label="Source 整合">{error || stages.map((stage, index) => <section key={stage.id}>
    <h2>Step{index}</h2>
    <ul>{stage.sources.map(title => <li key={title}>{title}</li>)}</ul>
  </section>)}</main>;
}
