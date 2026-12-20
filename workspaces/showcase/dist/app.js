/**
 * Unified 4-Act Editorial Research Showcase Controller
 * Connects seamlessly to live server (/api/*) OR offline static snapshot (window.__STATIC_BOOTSTRAP__).
 */
(function () {
  'use strict';

  let BOOT = null;
  let world3d = null;
  let currentDossier = null;
  let currentDossierTab = 'overview';
  let currentExpType = 'ALL';
  let expShownLimit = 12;
  let currentArenaDs = 'live';
  let currentEventId = null;
  let isStaticMode = false;

  const CASE_DETAILS = {
    g3: {
      badge: 'tag-success',
      badgeText: 'G3 状态化双层图谱 · 胜出',
      title: '精准命中 12-07「>105 亿」现行锚，顺图 1 跳召回戴尔与甲骨文',
      latency: '10.7s (DeepSeek) / 34.3s (6-Luna) / 41.7s (Hydrogen)',
      verdict: '低于最新预期 → CoreWeave 看空，二阶传导看空 戴尔 / 甲骨文',
      analysis: '快层显式维护预期生命周期，11-20 的 90 亿旧卡已被标记为「已上修 (superseded)」退居历史，活跃层仅展示 12-07 的 >105 亿最新锚；同时慢层《AI循环融资逆转》直接引导 Agent 召回新闻原文未提及的戴尔与甲骨文。'
    },
    g2: {
      badge: 'tag-g2',
      badgeText: 'G2 同源 Hybrid RAG · 状态漂移踩坑',
      title: '语料 100% 同源，但被高相似度旧研报带偏，反向做多',
      latency: '18.5s (DeepSeek) / 32.6s (Hydrogen) / 42.4s (6-Luna)',
      verdict: '误判高于预期 → 反向做多 CoreWeave 及债券',
      analysis: '即使检索与图谱完全一致的 VIP 研报库（智谱向量 + FTS5 + RRF），11-20 长文因详述 90 亿预付款而语义相关性极高。无状态文档切片无法识别该数字已在 12-07 被管理层覆盖，导致反方向判断。'
    },
    g4: {
      badge: 'tag-g4',
      badgeText: 'G4 在线 Deep Research · 慢 5.5–6.0×',
      title: '多轮联网耗时 3–4 分钟，首波事件行情窗口已流失',
      latency: '187.4s (6-Luna) / 250.4s (Hydrogen · 4分10秒)',
      verdict: '虽最终趋近同方向，但入场成本价被迫滞后数分钟',
      analysis: '在线多轮搜网在事件发生瞬间从零拼装世界模型，在真实盘口以 t_done + 1m Open 锁价时承受显著滑点，错失首波 30 分钟核心事件窗口。'
    }
  };

  function esc(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  function fmtPct(val) {
    if (val === null || val === undefined || Number.isNaN(val)) return '—';
    return (val >= 0 ? '+' : '') + Number(val).toFixed(3) + '%';
  }

  function modeTagClass(mode) {
    const m = String(mode || '').toLowerCase();
    return ['g1', 'g2', 'g3', 'g4', 'g5'].includes(m) ? 'tag-' + m : 'tag-g1';
  }

  function modeColorVar(mode) {
    const m = String(mode || '').toLowerCase();
    return ['g1', 'g2', 'g3', 'g4', 'g5'].includes(m) ? `var(--${m})` : 'var(--g1)';
  }

  /* ==========================================================================
     Bootstrap & Live Hydration
     ========================================================================== */
  async function init() {
    initVisualEffects();
    pickCase('g3', document.querySelector('.case-tab'));

    if (window.__STATIC_BOOTSTRAP__) {
      isStaticMode = true;
      BOOT = window.__STATIC_BOOTSTRAP__;
    } else {
      try {
        const res = await fetch('/api/bootstrap', { cache: 'no-store' });
        BOOT = await res.json();
      } catch (err) {
        document.getElementById('livePillText').textContent = 'OFFLINE';
        return;
      }
    }

    hydrateOverview();
    hydrate3DWorld();
    hydrateExpectations();
    hydrateArena();
    hydrateOps(BOOT.ops);

    if (!isStaticMode) {
      setInterval(async () => {
        try {
          const r = await fetch('/api/ops', { cache: 'no-store' });
          if (r.ok) hydrateOps(await r.json());
        } catch (_) {}
      }, 30000);
    }
  }

  function hydrateOverview() {
    const st = BOOT.stats;
    const liveEval = BOOT.eval.live || {};
    const bm = liveEval.by_mode || {};
    const g3 = bm.G3 || {};
    const g4 = bm.G4 || {};
    const g2 = bm.G2 || {};

    document.getElementById('fnNodes').textContent = st.nodes;
    document.getElementById('fnEdges').textContent = st.edges.toLocaleString();
    document.getElementById('fnExps').textContent = st.totalExps;
    document.getElementById('fnRaces').textContent = liveEval.event_count || 0;

    const speedup = (g3.avg_lat && g4.avg_lat) ? (g4.avg_lat / g3.avg_lat).toFixed(1) + '×' : '5.1×';
    animateCount(document.getElementById('cntNodes'), st.nodes, 0, '');
    animateCount(document.getElementById('cntExps'), st.totalExps, 0, '');
    document.getElementById('cntSpeed').textContent = speedup;
    animateCount(document.getElementById('cntRaces'), liveEval.event_count || 0, 0, ' 场');

    document.getElementById('cntNodesSub').textContent = `慢层世界模型节点（${st.concepts} 概念 + ${st.mechanisms} 机制）`;
    document.getElementById('cntExpsSub').textContent = `离线编译非日历预期（覆盖 ${st.fastNodes} 节点 · ${st.totalShocks} 冲击）`;

    const g3r30 = g3.perf && g3.perf['30m'] ? fmtPct(g3.perf['30m'].ret) : '—';
    const g4r30 = g4.perf && g4.perf['30m'] ? fmtPct(g4.perf['30m'].ret) : '—';
    const g2r30 = g2.perf && g2.perf['30m'] ? fmtPct(g2.perf['30m'].ret) : '—';

    if (g3.avg_lat && g4.avg_lat) {
      document.getElementById('swapLiveTag').textContent = `${liveEval.event_count} 场实盘实时统计`;
      document.getElementById('swapSpeedTitle').textContent = `${g3.avg_lat}s vs ${g4.avg_lat}s：${speedup} 速度红利`;
      document.getElementById('swapSpeedBody').innerHTML =
        `按交卷后下一分钟 <code>1m Open</code> 实盘锁价：G3 均值 <strong>${g3.avg_lat}s</strong> 完赛（快于 G2 RAG ${g2.avg_lat || '—'}s），+30m 收益 <strong>${g3r30}</strong>；G2 为 ${g2r30}，G4 Deep Research 为 <strong>${g4r30}</strong>。`;
    }
  }

  function animateCount(el, end, decimals, suffix) {
    if (!el) return;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      el.textContent = Number(end).toFixed(decimals) + suffix;
      return;
    }
    const startTs = performance.now();
    function step(now) {
      const p = Math.min(1, (now - startTs) / 950);
      const ease = 1 - Math.pow(1 - p, 3);
      el.textContent = (end * ease).toFixed(decimals) + suffix;
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  /* ==========================================================================
     Act 01 · Sculpted 3D World Model Integration + Edge Causal Explanations
     ========================================================================== */
  function hydrate3DWorld() {
    if (typeof World3DGraph === 'undefined' || !BOOT.graph) return;
    world3d = new World3DGraph({
      container: document.getElementById('world3dMount'),
      labelLayer: document.getElementById('world3dLabels'),
      hoverTip: document.getElementById('world3dHoverTip'),
      graph: BOOT.graph,
      onSelect: payload => {
        currentDossier = payload;
        renderDossier();
      },
      onClear: () => {
        currentDossier = null;
        document.getElementById('w3dClearBtn').style.display = 'none';
        document.getElementById('w3dSubtabs').style.display = 'none';
        document.getElementById('w3dDossierTags').innerHTML = '<span class="tag tag-g3">3D 双层联动档案</span>';
        document.getElementById('w3dDossierTitle').textContent = '已还原全景星系（305 节点）';
        document.getElementById('w3dDossierSub').textContent = '点击任意节点动态清场展开 1–2 跳弧线星座';
        document.getElementById('w3dDossierBody').innerHTML =
          '<p style="font-size:0.88rem; color:var(--text-secondary); margin-top:10px;">尝试点击左下角书签，或切换顶部 <strong>双层记忆分层</strong> 俯瞰慢层因果骨架与快层预期平面的垂直同构投影。</p>';
      }
    });

    const wSearch = document.getElementById('worldSearchInput');
    wSearch.addEventListener('keydown', e => {
      if (e.key === 'Enter') {
        const q = wSearch.value.trim().toLowerCase();
        if (!q) return;
        const found = BOOT.graph.nodes.find(n => n.name.toLowerCase() === q)
          || BOOT.graph.nodes.find(n => n.name.toLowerCase().includes(q));
        if (found) world3d.selectNode(found.id);
      }
    });

    document.getElementById('btnW3dFullscreen').addEventListener('click', () => toggleW3dFullscreen(true));
  }

  function renderDossier() {
    if (!currentDossier) return;
    const { node, hop1, hop2Count } = currentDossier;
    document.getElementById('w3dClearBtn').style.display = 'inline-flex';
    document.getElementById('w3dSubtabs').style.display = 'flex';
    document.getElementById('w3dDossierTags').innerHTML = `
      <span class="tag ${node.kind === 'mechanism' ? 'tag-g2' : 'tag-g3'}">${node.kind === 'mechanism' ? '慢层传导机制 · 天文仪' : '慢层概念 · 琉璃珠'}</span>
      ${node.hasFast ? `<span class="tag tag-accent">${node.expCount} 条非日历预期</span>` : ''}
    `;
    document.getElementById('w3dDossierTitle').textContent = node.name;
    document.getElementById('w3dDossierSub').textContent = `领域：${node.group} · 1 跳 ${hop1.length} 节点 · 2 跳精选 ${hop2Count}`;

    const bodyEl = document.getElementById('w3dDossierBody');
    if (currentDossierTab === 'overview') {
      const expsHtml = node.exps.length
        ? node.exps.map(e => `
            <div class="exp-card-mini ${e.superseded ? 'superseded' : ''}">
              <div style="display:flex; justify-content:space-between; font-family:var(--font-mono); font-size:0.72rem; color:var(--text-tertiary); margin-bottom:4px;">
                <span>${esc(e.type)} · ${esc(e.status)}</span><span>${esc(e.date)}</span>
              </div>
              ${e.head ? `<div style="font-weight:600; margin-bottom:3px;">${esc(e.head)}</div>` : ''}
              <div>${esc(e.body)}</div>
              ${e.holder ? `<div style="font-size:0.74rem; color:var(--text-tertiary); margin-top:4px;">归属：${esc(e.holder)}</div>` : ''}
            </div>
          `).join('')
        : '<div style="font-size:0.84rem; color:var(--text-tertiary); padding:6px 0;">该节点当前以慢层稳定机理为主，尚未挂载非日历预期卡。</div>';

      bodyEl.innerHTML = `
        <div style="font-family:var(--font-mono); font-size:0.72rem; color:var(--text-tertiary); margin:4px 0 6px;">SLOW LAYER · 慢层结构定义</div>
        <p style="margin:0 0 14px; font-size:0.88rem; color:var(--text-secondary); line-height:1.75;">${esc(node.excerpt)}</p>
        <div style="font-family:var(--font-mono); font-size:0.72rem; color:var(--text-tertiary); margin:8px 0 8px;">FAST LAYER · 快层非日历预期 (${node.expCount})</div>
        ${expsHtml}
      `;
    } else if (currentDossierTab === 'why') {
      bodyEl.innerHTML = `
        <div style="font-size:0.82rem; color:var(--text-tertiary); margin-bottom:10px;">
          以下每条连线均自动抽自慢层 Markdown 原文句子，点击任意条目可直接 3D 飞镜切换中心：
        </div>
        ${hop1.map(h => `
          <div class="why-edge-row" onclick="window._select3dIdx(${h.node.id})">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:3px;">
              <strong style="font-size:0.88rem; color:var(--g3);">↗ ${esc(h.node.name)}</strong>
              <span class="mono-num" style="font-size:0.71rem; color:var(--text-tertiary);">${h.node.kind === 'mechanism' ? '机制' : '概念'} · ${h.node.expCount}预期</span>
            </div>
            <div style="font-size:0.81rem; color:var(--text-secondary); line-height:1.6;">${esc(h.why || '双向结构关联节点')}</div>
          </div>
        `).join('')}
      `;
    } else {
      const claimsHtml = node.claims.length
        ? node.claims.map(c => `
            <div class="exp-card-mini" style="border-left-color:var(--accent);">
              <div style="display:flex; justify-content:space-between; font-family:var(--font-mono); font-size:0.72rem; color:var(--text-tertiary); margin-bottom:3px;">
                <span>${esc(c.status)}</span><span>${esc(c.as_of)}</span>
              </div>
              <div style="font-weight:600; margin-bottom:3px;">${esc(c.id)}</div>
              <div>${esc(c.thesis)}</div>
            </div>
          `).join('')
        : '<div style="font-size:0.84rem; color:var(--text-tertiary);">暂无活跃主线记录。</div>';

      const relEvents = (BOOT.eval.clean.events || []).filter(ev =>
        (ev.g3_nodes || []).includes(node.name) || (ev.title || '').includes(node.name)
      ).slice(0, 6);
      const evHtml = relEvents.length
        ? relEvents.map(ev => `
            <div class="why-edge-row" onclick="window._jumpToRace('${esc(ev.event_id)}')">
              <div class="mono-num" style="font-size:0.71rem; color:var(--text-tertiary);">${esc(ev.published_at.slice(5, 16))}</div>
              <div style="font-size:0.84rem; font-weight:500;">${esc(ev.title)}</div>
              <div style="font-family:var(--font-mono); font-size:0.72rem; color:var(--g3); margin-top:3px;">跳转 03 实时竞技场检视赛跑 →</div>
            </div>
          `).join('')
        : '<div style="font-size:0.84rem; color:var(--text-tertiary);">近期实盘事件中暂未直接点名此节点。</div>';

      bodyEl.innerHTML = `
        <div style="font-family:var(--font-mono); font-size:0.72rem; color:var(--text-tertiary); margin:4px 0 8px;">ACTIVE CLAIMS · 活跃主线 (${node.claimCount})</div>
        ${claimsHtml}
        <div style="font-family:var(--font-mono); font-size:0.72rem; color:var(--text-tertiary); margin:14px 0 8px;">RELATED LIVE RACES · 关联实盘赛跑 (${relEvents.length})</div>
        ${evHtml}
      `;
    }
  }

  window._select3dIdx = idx => { if (world3d) world3d.selectNode(idx); };
  window.setDossierTab = (tab, btn) => {
    currentDossierTab = tab;
    document.querySelectorAll('#w3dSubtabs .subtab').forEach(b => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
    renderDossier();
  };
  window.setW3dMode = (m, btn) => {
    document.querySelectorAll('[data-wmode]').forEach(b => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
    if (world3d) world3d.setViewMode(m);
  };
  window.setW3dSkin = (skin, btn) => {
    document.getElementById('w3dShell').setAttribute('data-w3d-skin', skin);
    document.querySelectorAll('[data-wskin]').forEach(b => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
    if (world3d) world3d.applyTheme();
  };
  window.toggleW3dAuto = () => {
    if (!world3d) return;
    world3d.setAutoRotate(!world3d.autoRotate);
    document.getElementById('w3dAutoBtn').textContent = '微旋: ' + (world3d.autoRotate ? '开' : '关');
  };
  window.resetW3d = () => { if (world3d) world3d.resetCamera(); };
  window.clearW3dSelection = () => { if (world3d) world3d.clearSelection(); };
  window.focusNode3D = name => {
    if (!world3d) return;
    document.getElementById('act1').scrollIntoView({ behavior: 'smooth' });
    setTimeout(() => world3d.focusByName(name), 220);
  };
  window.toggleW3dFullscreen = on => {
    const shell = document.getElementById('w3dShell');
    shell.classList.toggle('fullscreen', on);
    document.getElementById('w3dExitFsBtn').style.display = on ? 'inline-block' : 'none';
    document.body.style.overflow = on ? 'hidden' : '';
    if (world3d) setTimeout(() => world3d.resize(), 60);
  };

  /* ==========================================================================
     Act 02 · Full 185-Expectation Filterable Radar
     ========================================================================== */
  function hydrateExpectations() {
    const types = BOOT.stats.expTypes || {};
    document.getElementById('expTypeSummary').innerHTML = Object.entries(types)
      .map(([k, v]) => `<span class="tag tag-g3">${esc(k)} · ${v}</span>`).join('');
    document.getElementById('expSearchInput').addEventListener('input', () => {
      expShownLimit = 12;
      renderExpectations();
    });
    renderExpectations();
  }

  window.setExpType = (t, btn) => {
    currentExpType = t;
    expShownLimit = 12;
    document.querySelectorAll('#expTypeFilters .seg-btn').forEach(b => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
    renderExpectations();
  };

  window.loadMoreExps = () => {
    expShownLimit += 18;
    renderExpectations();
  };

  function renderExpectations() {
    const q = (document.getElementById('expSearchInput').value || '').trim().toLowerCase();
    const list = (BOOT.expectations || []).filter(e => {
      if (currentExpType !== 'ALL' && e.type !== currentExpType) return false;
      if (!q) return true;
      return (e.node + ' ' + e.head + ' ' + e.body + ' ' + e.holder + ' ' + e.src_title).toLowerCase().includes(q);
    });
    document.getElementById('expMatchCount').textContent = `命中 ${list.length} / ${BOOT.expectations.length} 条`;

    const slice = list.slice(0, expShownLimit);
    document.getElementById('expRadarGrid').innerHTML = slice.map(e => `
      <article class="exp-radar-card ${e.superseded ? 'superseded' : ''}">
        <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
          <button class="node-jump" style="margin:0;" onclick="focusNode3D('${esc(e.node)}')">↗ ${esc(e.node)}</button>
          <span class="tag ${e.superseded ? 'tag-g1' : (e.type === '情景阈值' ? 'tag-accent' : e.type === '市场隐含' ? 'tag-g2' : 'tag-g3')}">${esc(e.type)} · ${esc(e.status)}</span>
        </div>
        ${e.head ? `<div style="font-weight:600; font-size:0.9rem; color:var(--text);">${esc(e.head)}</div>` : ''}
        <div class="exp-radar-body" style="font-size:0.89rem; color:var(--text-secondary); line-height:1.7;">${esc(e.body)}</div>
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px; padding-top:8px; border-top:1px solid var(--border-subtle); font-family:var(--font-mono); font-size:0.73rem; color:var(--text-tertiary);">
          <span>原判 ${esc(e.date || e.as_of)} ${e.holder ? '· ' + esc(e.holder) : ''}</span>
          ${e.src_title ? `<span title="${esc(e.src_title)}">源：${esc(e.src_title.slice(0, 26))}${e.src_title.length > 26 ? '…' : ''}</span>` : ''}
        </div>
      </article>
    `).join('') || '<div style="grid-column:span 2; text-align:center; padding:32px; color:var(--text-tertiary);">未匹配到预期条目</div>';

    const moreBtn = document.getElementById('expLoadMoreBtn');
    moreBtn.style.display = list.length > expShownLimit ? 'inline-flex' : 'none';
    moreBtn.textContent = `展开更多预期卡（剩余 ${list.length - expShownLimit} 条）`;
  }

  /* ==========================================================================
     Act 03 · Real Live Eval Arena (All 91+ Races + RAG Provenance + 3D Jump)
     ========================================================================== */
  function hydrateArena() {
    document.getElementById('eventSearchInput').addEventListener('input', renderArenaEventList);
    renderArenaSummary();
    renderArenaEventList();
    const firstEv = (BOOT.eval[currentArenaDs].events || [])[0];
    if (firstEv) selectArenaEvent(firstEv.event_id);
  }

  window.switchArenaDs = (ds, btn) => {
    currentArenaDs = ds;
    document.querySelectorAll('[data-ds]').forEach(b => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
    renderArenaSummary();
    renderArenaEventList();
    const firstEv = (BOOT.eval[ds].events || [])[0];
    if (firstEv) selectArenaEvent(firstEv.event_id);
  };

  window.renderArenaSummary = function renderArenaSummary() {
    const dsObj = BOOT.eval[currentArenaDs] || {};
    const focusW = document.getElementById('windowSelect').value || '30m';
    const dsNames = { live: '实盘 v2 (剔除 12-14 早盘旧水文)', clean: '洁净合并 (实盘 v2 + 7 场零泄漏重放)', replay: '离线严格零泄漏重放 (store_replay_v2)' };
    document.getElementById('arenaSummaryCaption').textContent = `${dsNames[currentArenaDs]} · 共 ${dsObj.event_count || 0} 场 · t_done + 1m Open 锁价`;

    const modes = ['G1', 'G2', 'G3', 'G4', 'G5'].filter(m => dsObj.by_mode && dsObj.by_mode[m]);
    const labels = { G1: 'G1 裸 LLM', G2: 'G2 同源 RAG', G3: 'G3 双层图谱', G4: 'G4 Deep Research', G5: 'G5 图谱+深联' };
    document.getElementById('arenaSummaryTable').innerHTML = `
      <thead><tr>
        <th>测试路线</th><th>完赛 Runs</th><th>均值耗时</th><th>均值工具轮</th><th>空仓率</th>
        <th>${focusW} 均值收益 (胜率 · n)</th><th>+1h 收益</th><th>+1d 收益</th>
      </tr></thead>
      <tbody>
        ${modes.map(m => {
          const r = dsObj.by_mode[m];
          const pf = (r.perf && r.perf[focusW]) || {};
          const p1h = (r.perf && r.perf['1h']) || {};
          const p1d = (r.perf && r.perf['1d']) || {};
          return `<tr class="${m === 'G3' ? 'row-g3' : ''}">
            <td><span class="tag ${modeTagClass(m)}">${labels[m]}</span></td>
            <td class="mono-num">${r.ok}/${r.runs} (${r.valid_rate}%)</td>
            <td class="mono-num">${r.avg_lat != null ? r.avg_lat + 's' : '—'}</td>
            <td class="mono-num">${r.avg_tools != null ? r.avg_tools : '—'}</td>
            <td class="mono-num">${r.abstain_rate}%</td>
            <td class="mono-num ${pf.ret > 0 ? 'num-pos' : pf.ret < 0 ? 'num-neg' : ''}">${fmtPct(pf.ret)} <span style="color:var(--text-tertiary); font-weight:400;">(${pf.hit != null ? pf.hit + '%' : '—'} · n=${pf.n || 0})</span></td>
            <td class="mono-num ${p1h.ret > 0 ? 'num-pos' : p1h.ret < 0 ? 'num-neg' : ''}">${fmtPct(p1h.ret)}</td>
            <td class="mono-num ${p1d.ret > 0 ? 'num-pos' : p1d.ret < 0 ? 'num-neg' : ''}">${fmtPct(p1d.ret)}</td>
          </tr>`;
        }).join('')}
      </tbody>
    `;
  };

  function renderArenaEventList() {
    const q = (document.getElementById('eventSearchInput').value || '').trim().toLowerCase();
    const events = (BOOT.eval[currentArenaDs].events || []).filter(ev =>
      !q || (ev.title + ' ' + ev.event_id + ' ' + (ev.g3_nodes || []).join(' ')).toLowerCase().includes(q)
    );
    document.getElementById('arenaEventList').innerHTML = events.map(ev => `
      <button class="event-row ${ev.event_id === currentEventId ? 'active' : ''}" onclick="window._pickArenaEvent('${esc(ev.event_id)}')">
        <div style="display:flex; justify-content:space-between; font-family:var(--font-mono); font-size:0.72rem; color:var(--text-tertiary); margin-bottom:4px;">
          <span>${esc((ev.published_at || '').slice(5, 16).replace('T', ' '))}</span>
          <span style="color:var(--g3);">${ev.ok_count}/${ev.entrants_count} 完赛</span>
        </div>
        <div style="font-weight:500; font-size:0.86rem; color:var(--text); line-height:1.45;">${esc(ev.title)}</div>
      </button>
    `).join('') || '<div style="padding:20px; text-align:center; color:var(--text-tertiary);">未匹配到实盘事件</div>';
  }

  async function selectArenaEvent(eventId) {
    currentEventId = eventId;
    renderArenaEventList();
    const detailEl = document.getElementById('arenaEventDetail');
    detailEl.innerHTML = '<div style="padding:24px 0; color:var(--text-tertiary);">正在加载单场 13 选手实盘明细与收益窗口…</div>';

    let race = null;
    if (isStaticMode && window.__STATIC_RACES__ && window.__STATIC_RACES__[eventId]) {
      race = window.__STATIC_RACES__[eventId];
    } else if (!isStaticMode) {
      try {
        const res = await fetch('/api/race/' + encodeURIComponent(eventId), { cache: 'no-store' });
        if (res.ok) race = await res.json();
      } catch (_) {}
    }

    if (!race) {
      detailEl.innerHTML = '<div style="padding:24px 0; color:var(--text-tertiary);">离线静态包仅内嵌前 25 场详单；启动本地 <code>server.py</code> 可实时查看全部历史与新事件详情。</div>';
      return;
    }

    const ev = race.event || {};
    const runs = (race.runs || []).slice().sort((a, b) => (a.latency_sec || 999) - (b.latency_sec || 999));
    const maxLat = Math.max(30, ...runs.map(r => r.latency_sec || 0));
    const focusW = document.getElementById('windowSelect').value || '30m';

    const allG3Nodes = [];
    runs.forEach(r => (r.graph_nodes || []).forEach(n => { if (!allG3Nodes.includes(n)) allG3Nodes.push(n); }));

    detailEl.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:10px; margin-bottom:10px;">
        <div>
          <div class="mono-num" style="font-size:0.74rem; color:var(--text-tertiary);">${esc(race.event_id)} · 截点 ${esc((race.cutoff_ts || '').slice(0, 19).replace('T', ' '))}</div>
          <h3 style="font-family:var(--font-serif); font-size:1.28rem; font-weight:500; margin:4px 0 0;">${esc(ev.title || race.event_id)}</h3>
        </div>
        <span class="tag tag-g3">${race.ok_count}/${race.entrants_count} 完赛</span>
      </div>
      ${ev.body && ev.body !== ev.title ? `<p style="margin:0 0 14px; font-size:0.86rem; color:var(--text-secondary); line-height:1.68;">${esc(ev.body.slice(0, 260))}${ev.body.length > 260 ? '…' : ''}</p>` : ''}

      <div style="font-family:var(--font-mono); font-size:0.73rem; color:var(--text-tertiary); margin-bottom:8px;">赛跑耗时时间轴（Gantt · t₀ 起跑至交卷）</div>
      <div style="margin-bottom:14px;">
        ${runs.map(r => `
          <div class="gantt-item">
            <span style="font-weight:${r.mode === 'G3' ? '600' : '400'}; color:${r.mode === 'G3' ? 'var(--g3)' : 'var(--text-secondary)'};">${esc(r.model_family)} · ${esc(r.mode)}</span>
            <div class="gantt-track"><div class="gantt-fill" style="width:${Math.min(100, ((r.latency_sec || 0) / maxLat) * 100)}%; background:${modeColorVar(r.mode)};"></div></div>
            <span class="mono-num" style="text-align:right;">${r.latency_sec != null ? r.latency_sec.toFixed(1) + 's' : 'ERR'}</span>
          </div>
        `).join('')}
      </div>

      ${allG3Nodes.length ? `
        <div style="padding:10px 14px; border-radius:10px; background:var(--bg); border:1px solid var(--border); margin-bottom:14px;">
          <span class="mono-num" style="font-size:0.73rem; color:var(--text-tertiary);">G3 / G5 本场翻阅图谱节点（点击直飞 Act 01 的 3D 世界模型清场聚焦）：</span><br/>
          ${allG3Nodes.slice(0, 12).map(n => `<button class="node-jump" onclick="focusNode3D('${esc(n)}')">↗ ${esc(n)}</button>`).join('')}
        </div>
      ` : ''}

      <div class="runner-cards-grid">
        ${runs.map(r => {
          const pred = r.prediction || {};
          const assets = (r.assets || []).filter(a => a.direction === 'bullish' || a.direction === 'bearish');
          const assetPills = assets.length
            ? assets.slice(0, 4).map(a => {
                const wd = (a.windows || {})[focusW] || {};
                const retStr = wd.status === 'filled' && wd.signed_ret != null ? ` ${fmtPct(wd.signed_ret * 100)}` : '';
                return `<span class="tag ${a.direction === 'bullish' ? 'tag-success' : 'tag-g4'}" style="margin:3px 4px 0 0;">${esc(a.asset || a.ticker)} ${a.direction === 'bullish' ? '多' : '空'}${retStr}</span>`;
              }).join('')
            : '<span class="tag tag-g1" style="margin-top:4px;">诚实空仓 []</span>';
          const pid = 'rprov_' + esc(r.run_id).replace(/[^a-zA-Z0-9_]/g, '_');
          return `
            <div class="runner-card ${r.mode === 'G3' ? 'is-g3' : ''}">
              <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; margin-bottom:6px;">
                <span><span class="tag ${modeTagClass(r.mode)}">${esc(r.mode)}</span> <strong style="font-size:0.84rem; margin-left:4px;">${esc(r.model_family)}</strong></span>
                <span class="mono-num" style="font-size:0.76rem; color:var(--text-tertiary);">${r.latency_sec != null ? r.latency_sec.toFixed(1) + 's' : '—'} · ${r.tool_calls || 0}轮</span>
              </div>
              <div style="font-size:0.83rem; font-weight:600; margin-bottom:4px;">判定：${esc(pred.surprise_verdict || r.status)}</div>
              <div style="font-size:0.8rem; color:var(--text-secondary); line-height:1.58; margin-bottom:6px;">
                <strong>事前锚：</strong>${esc((pred.prior_expectation_anchor || '—').slice(0, 120))}
              </div>
              <div style="margin-bottom:8px;">${assetPills}</div>
              ${!isStaticMode && (r.refs_count > 0 || r.mode !== 'G1') ? `<button class="prov-toggle" onclick="window._loadRunProv('${esc(race.event_id)}','${esc(r.run_id)}','${pid}')">透视过程与引用 (${r.refs_count || 0})</button><div id="${pid}" style="display:none; margin-top:8px; font-size:0.78rem; color:var(--text-secondary);"></div>` : ''}
            </div>
          `;
        }).join('')}
      </div>
    `;
  }

  window._pickArenaEvent = id => selectArenaEvent(id);
  window._jumpToRace = id => {
    document.getElementById('act3').scrollIntoView({ behavior: 'smooth' });
    selectArenaEvent(id);
  };
  window._loadRunProv = async (eventId, runId, targetId) => {
    const box = document.getElementById(targetId);
    if (!box) return;
    if (box.dataset.loaded) {
      box.style.display = box.style.display === 'none' ? 'block' : 'none';
      return;
    }
    box.style.display = 'block';
    box.textContent = '正在只读反查引用来源（rag.sqlite / 图谱 / URL）…';
    try {
      const res = await fetch(`/api/run/${encodeURIComponent(eventId)}/${encodeURIComponent(runId)}`, { cache: 'no-store' });
      const d = await res.json();
      const srcs = d.sources || [];
      box.dataset.loaded = '1';
      box.innerHTML = srcs.length
        ? srcs.slice(0, 8).map(s => {
            if (s.kind === 'rag_doc') {
              return `<div style="padding:6px 8px; margin-bottom:5px; border-radius:7px; background:var(--surface-pure); border:1px solid var(--border);">
                <div class="mono-num" style="font-size:0.71rem; color:var(--g2);">RAG 命中 · 发布于 ${esc((s.published_at || '').slice(0, 16))}</div>
                <div style="font-weight:600;">${esc(s.title || s.ref)}</div>
              </div>`;
            }
            if (s.kind === 'graph_node') {
              return `<button class="node-jump" onclick="focusNode3D('${esc(s.node)}')">↗ ${esc(s.node)}</button>`;
            }
            return `<div style="margin-bottom:3px;"><a href="${esc(s.url)}" target="_blank" rel="noopener" style="color:var(--g3); word-break:break-all;">${esc(s.url)}</a></div>`;
          }).join('')
        : '<div>本轮未记录外部检索引用。</div>';
    } catch (_) {
      box.textContent = '读取引用失败。';
    }
  };

  /* ==========================================================================
     Live Ops Drawer (Green Dot) & Ctrl+K Global Command Palette
     ========================================================================== */
  function hydrateOps(ops) {
    if (!ops) return;
    const hb = ops.heartbeat || {};
    const dot = document.getElementById('liveDot');
    const pill = document.getElementById('livePillText');
    const racesN = (BOOT && BOOT.eval && BOOT.eval.live) ? BOOT.eval.live.event_count : (hb.races_finished || 0);
    dot.classList.toggle('offline', !ops.online);
    pill.textContent = (ops.online ? 'LIVE' : 'SNAPSHOT') + ` · ${racesN} 场`;

    const qStr = Object.entries(ops.queue || {}).map(([k, v]) => `${k}: ${v}`).join(' · ') || '无积压';
    document.getElementById('opsDrawerContent').innerHTML = `
      <div class="ops-row"><span>守护进程</span><span class="mono-num" style="color:${ops.online ? 'var(--success)' : 'var(--warning)'}; font-weight:600;">${ops.online ? 'RUNNING' : 'IDLE/SNAPSHOT'} · PID ${esc(hb.pid || '—')}</span></div>
      <div class="ops-row"><span>最新心跳</span><span class="mono-num">${esc((hb.updated_at || '—').slice(0, 19).replace('T', ' '))} ${ops.age_sec != null ? `(${ops.age_sec}s前)` : ''}</span></div>
      <div class="ops-row"><span>运行模型</span><span class="mono-num">${esc(hb.models || '—')}</span></div>
      <div class="ops-row"><span>运行模式</span><span class="mono-num">${esc(hb.modes || '—')}</span></div>
      <div class="ops-row"><span>实时语料流</span><span class="mono-num">${(ops.corpus_count || 0).toLocaleString()} 条</span></div>
      <div class="ops-row"><span>演化队列</span><span class="mono-num">${esc(qStr)}</span></div>
      <div class="ops-row"><span>3h 健康巡检</span><span class="mono-num">WSL · Codex 守望</span></div>
      <div style="margin-top:14px; font-family:var(--font-mono); font-size:0.72rem; color:var(--text-tertiary);">近期守护进程日志尾部</div>
      <div style="margin-top:6px; padding:12px; border-radius:10px; background:var(--bg); border:1px solid var(--border); font-family:var(--font-mono); font-size:0.71rem; line-height:1.6; max-height:240px; overflow-y:auto; color:var(--text-secondary);">
        ${(ops.log_tail || []).slice(-18).map(l => esc(l)).join('<br/>') || '暂无日志'}
      </div>
    `;
  }

  /* ==========================================================================
     Visual Effects (Hero Canvas + Scramble + CardSwap + Magnet + Spotlight + Ctrl+K)
     ========================================================================== */
  function initVisualEffects() {
    // 1. Hero Canvas
    const canvas = document.getElementById('heroCanvas');
    if (canvas && !window.matchMedia('(prefers-reduced-motion: reduce)').matches && window.innerWidth > 600) {
      const ctx = canvas.getContext('2d');
      const st = getComputedStyle(document.documentElement);
      const tealRgb = st.getPropertyValue('--g3-rgb').trim() || '27, 94, 99';
      const accRgb = st.getPropertyValue('--accent-rgb').trim() || '201, 100, 66';
      let w = 0, h = 0, rafId = null, vis = true;
      const pts = Array.from({ length: 22 }, (_, i) => ({
        x: Math.random(), y: Math.random(),
        vx: (Math.random() - 0.5) * 0.00026, vy: (Math.random() - 0.5) * 0.00026, acc: i % 5 === 0
      }));
      function resize() {
        const r = canvas.getBoundingClientRect();
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        w = r.width; h = r.height;
        canvas.width = w * dpr; canvas.height = h * dpr;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }
      resize();
      window.addEventListener('resize', resize, { passive: true });
      function draw() {
        if (!vis) { rafId = null; return; }
        ctx.clearRect(0, 0, w, h);
        for (const p of pts) {
          p.x += p.vx; p.y += p.vy;
          if (p.x < 0 || p.x > 1) p.vx *= -1;
          if (p.y < 0 || p.y > 1) p.vy *= -1;
        }
        for (let i = 0; i < pts.length; i++) {
          const a = pts[i], ax = a.x * w, ay = a.y * h;
          for (let j = i + 1; j < pts.length; j++) {
            const b = pts[j], bx = b.x * w, by = b.y * h;
            const d = Math.hypot(ax - bx, ay - by);
            if (d < 175) {
              ctx.strokeStyle = `rgba(${a.acc || b.acc ? accRgb : tealRgb}, ${((1 - d / 175) * 0.14).toFixed(3)})`;
              ctx.lineWidth = 1;
              ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
            }
          }
          ctx.fillStyle = `rgba(${a.acc ? accRgb : tealRgb}, 0.24)`;
          ctx.beginPath(); ctx.arc(ax, ay, a.acc ? 2.5 : 1.9, 0, Math.PI * 2); ctx.fill();
        }
        rafId = requestAnimationFrame(draw);
      }
      new IntersectionObserver(([e]) => { vis = e.isIntersecting; if (vis && !rafId) rafId = requestAnimationFrame(draw); }, { threshold: 0.05 }).observe(canvas);
      rafId = requestAnimationFrame(draw);
    }

    // 2. Scramble eyebrow
    const scr = document.getElementById('scrambleEyebrow');
    if (scr && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      const target = scr.dataset.final;
      const chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789·';
      let f = 0;
      const tm = setInterval(() => {
        f += 2;
        scr.textContent = target.split('').map((c, idx) => c === ' ' ? ' ' : idx < f ? c : chars[Math.floor(Math.random() * chars.length)]).join('');
        if (f >= target.length) { scr.textContent = target; clearInterval(tm); }
      }, 24);
    }

    // 3. Scroll reveal
    const revObs = new IntersectionObserver(entries => {
      entries.forEach(e => { if (e.isIntersecting) { e.target.classList.add('in-view'); revObs.unobserve(e.target); } });
    }, { threshold: 0.1 });
    document.querySelectorAll('.reveal').forEach(el => revObs.observe(el));

    // 4. Magnet & Spotlight (rAF throttled)
    if (window.matchMedia('(hover: hover)').matches && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      document.querySelectorAll('.magnetic').forEach(btn => {
        let raf = 0;
        btn.addEventListener('pointermove', e => {
          if (raf) return;
          raf = requestAnimationFrame(() => {
            const r = btn.getBoundingClientRect();
            btn.style.transform = `translate3d(${((e.clientX - r.left - r.width / 2) * 0.16).toFixed(1)}px, ${((e.clientY - r.top - r.height / 2) * 0.16).toFixed(1)}px, 0)`;
            raf = 0;
          });
        });
        btn.addEventListener('pointerleave', () => { btn.style.transform = ''; });
      });
      document.querySelectorAll('.spotlight-card').forEach(card => {
        let raf = 0;
        card.addEventListener('pointermove', e => {
          if (raf) return;
          raf = requestAnimationFrame(() => {
            const r = card.getBoundingClientRect();
            card.style.setProperty('--mx', `${e.clientX - r.left}px`);
            card.style.setProperty('--my', `${e.clientY - r.top}px`);
            raf = 0;
          });
        });
      });
    }

    // 5. Nav scroll spy + progress bar
    const nav = document.getElementById('siteNav');
    const prog = document.getElementById('scrollProgress');
    const links = Array.from(document.querySelectorAll('.nav-link'));
    const secs = ['act0', 'act1', 'act2', 'act3'].map(id => document.getElementById(id));
    window.addEventListener('scroll', () => {
      const y = window.scrollY;
      nav.classList.toggle('scrolled', y > 36);
      const maxS = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      prog.style.transform = `scaleX(${Math.min(1, y / maxS)})`;
      let act = 'act0';
      for (const s of secs) if (s && s.getBoundingClientRect().top <= 165) act = s.id;
      links.forEach(a => a.classList.toggle('active', a.getAttribute('href') === '#' + act));
    }, { passive: true });
  }

  // CardSwap
  let swapIdx = 0;
  const swapCards = Array.from(document.querySelectorAll('.swap-card'));
  const swapDots = Array.from(document.querySelectorAll('.swap-dot'));
  window.setSwap = idx => {
    swapIdx = idx % swapCards.length;
    swapCards.forEach((c, i) => { c.dataset.pos = String((i - swapIdx + swapCards.length) % swapCards.length); });
    swapDots.forEach((d, i) => d.classList.toggle('active', i === swapIdx));
  };
  window.cycleSwap = () => window.setSwap(swapIdx + 1);
  let swapTimer = setInterval(window.cycleSwap, 6500);
  const swapStage = document.getElementById('cardSwapStage');
  swapStage.addEventListener('mouseenter', () => clearInterval(swapTimer));
  swapStage.addEventListener('mouseleave', () => { swapTimer = setInterval(window.cycleSwap, 6500); });

  // CoreWeave Dark Case Switcher
  window.pickCase = (key, btn) => {
    document.querySelectorAll('.case-tab').forEach(b => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
    const d = CASE_DETAILS[key];
    document.getElementById('caseDetailPanel').innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:12px;">
        <span class="tag ${d.badge}">${d.badgeText}</span>
        <span class="mono-num" style="font-size:0.76rem; color:var(--dark-text-tertiary);">${d.latency}</span>
      </div>
      <h3 style="font-family:var(--font-serif); font-size:1.34rem; font-weight:500; margin:0 0 10px; color:var(--dark-text);">${d.title}</h3>
      <div class="case-outcome-box">
        <div style="font-family:var(--font-mono); font-size:0.72rem; color:var(--accent-light); margin-bottom:5px; letter-spacing:0.08em;">实弹输出判定</div>
        <div style="font-size:0.94rem; font-weight:600; color:var(--dark-text); margin-bottom:8px;">${d.verdict}</div>
        <p style="margin:0; font-size:0.88rem; color:var(--dark-text-secondary); line-height:1.72;">${d.analysis}</p>
      </div>
    `;
  };

  // Overlays & Ctrl+K
  const backdrop = document.getElementById('backdrop');
  const opsDrawer = document.getElementById('opsDrawer');
  const mobileDrawer = document.getElementById('mobileDrawer');
  const cmdModal = document.getElementById('cmdModal');
  const cmdInput = document.getElementById('cmdInput');
  const cmdResults = document.getElementById('cmdResults');
  const metaSwatchGrid = document.getElementById('metaSwatchGrid');

  window.closeAllOverlays = () => {
    backdrop.classList.remove('open');
    opsDrawer.classList.remove('open');
    mobileDrawer.classList.remove('open');
    cmdModal.classList.remove('open');
    metaSwatchGrid.classList.remove('open');
  };
  backdrop.addEventListener('click', window.closeAllOverlays);

  document.getElementById('openOpsBtn').addEventListener('click', () => {
    window.closeAllOverlays();
    backdrop.classList.add('open');
    opsDrawer.classList.add('open');
  });
  document.getElementById('mobileMenuBtn').addEventListener('click', () => {
    window.closeAllOverlays();
    backdrop.classList.add('open');
    mobileDrawer.classList.add('open');
  });

  function renderCmd(q) {
    const kw = (q || '').trim().toLowerCase();
    const entries = [
      { label: '00 · 叙事总览与 3D 卡片栈', tag: '章节', act: () => document.getElementById('act0').scrollIntoView({ behavior: 'smooth' }) },
      { label: '01 · 3D 精雕双层世界模型（305 节点）', tag: '章节', act: () => document.getElementById('act1').scrollIntoView({ behavior: 'smooth' }) },
      { label: '02 · 动态预期与离线编译雷达', tag: '章节', act: () => document.getElementById('act2').scrollIntoView({ behavior: 'smooth' }) },
      { label: '03 · 实时评测竞技场', tag: '章节', act: () => document.getElementById('act3').scrollIntoView({ behavior: 'smooth' }) },
      { label: '彩蛋 · 检视本页 DESIGN.md 色板与规范 (design)', tag: 'Meta', act: () => { metaSwatchGrid.classList.toggle('open'); return true; } }
    ];
    if (BOOT && BOOT.graph) {
      const matchedNodes = BOOT.graph.nodes
        .filter(n => !kw ? n.hasFast : (n.name + ' ' + n.group).toLowerCase().includes(kw))
        .slice(0, kw ? 10 : 5);
      matchedNodes.forEach(n => entries.push({
        label: `3D 节点 · ${n.name} (${n.group})`,
        tag: n.hasFast ? `${n.expCount} 预期` : `${n.deg} 边`,
        act: () => window.focusNode3D(n.name)
      }));
    }
    if (BOOT && BOOT.eval && BOOT.eval.live && kw) {
      (BOOT.eval.live.events || []).filter(ev => (ev.title || '').toLowerCase().includes(kw)).slice(0, 6).forEach(ev => {
        entries.push({ label: `实盘 · ${ev.title.slice(0, 42)}`, tag: '赛跑', act: () => window._jumpToRace(ev.event_id) });
      });
    }
    const filtered = entries.filter(it => !kw || it.label.toLowerCase().includes(kw) || it.tag.toLowerCase().includes(kw));
    cmdResults.innerHTML = filtered.map((it, idx) => `
      <button class="cmd-item" data-cidx="${idx}">
        <span>${esc(it.label)}</span>
        <span class="tag tag-g1">${esc(it.tag)}</span>
      </button>
    `).join('') || '<div style="padding:16px; color:var(--text-tertiary); text-align:center;">未匹配到条目</div>';
    cmdResults.querySelectorAll('.cmd-item').forEach((btn, i) => {
      btn.addEventListener('click', () => {
        const keep = filtered[i].act();
        if (!keep) window.closeAllOverlays();
      });
    });
  }

  function openCmd() {
    window.closeAllOverlays();
    backdrop.classList.add('open');
    cmdModal.classList.add('open');
    cmdInput.value = '';
    renderCmd('');
    setTimeout(() => cmdInput.focus(), 30);
  }
  document.getElementById('openCmdBtn').addEventListener('click', openCmd);
  cmdInput.addEventListener('input', () => renderCmd(cmdInput.value));
  window.addEventListener('keydown', e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); openCmd(); }
    if (e.key === 'Escape') {
      if (document.getElementById('w3dShell').classList.contains('fullscreen')) {
        window.toggleW3dFullscreen(false);
      } else {
        window.closeAllOverlays();
      }
    }
  });

  document.addEventListener('DOMContentLoaded', init);
})();
