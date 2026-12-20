/**
 * World3DGraph — Sculpted 305-Node Dual-Layer Interactive 3D WebGL Engine
 * - Embeds cleanly inside Act 01 with 1-click Fullscreen Theater mode
 * - Dynamic Spatial Focus Bloom on click (pushes unrelated nodes to serene stardust)
 * - Curved 3D Bezier causal arcs + flowing signal pulses + Markdown edge explanations
 * - Direct 3D node dragging with elastic 1-hop spring pull
 * - IntersectionObserver auto-pause for strict 60fps performance
 */
(function (global) {
  'use strict';

  function cssVar(el, name) {
    return getComputedStyle(el || document.documentElement).getPropertyValue(name).trim();
  }

  function makeGlowTexture(innerAlpha) {
    const c = document.createElement('canvas');
    c.width = c.height = 128;
    const ctx = c.getContext('2d');
    const g = ctx.createRadialGradient(64, 64, 2, 64, 64, 64);
    g.addColorStop(0.0, `rgba(255,255,255,${innerAlpha})`);
    g.addColorStop(0.28, `rgba(255,255,255,${(innerAlpha * 0.45).toFixed(2)})`);
    g.addColorStop(0.62, `rgba(255,255,255,${(innerAlpha * 0.12).toFixed(2)})`);
    g.addColorStop(1.0, 'rgba(255,255,255,0)');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, 128, 128);
    const tex = new THREE.CanvasTexture(c);
    tex.needsUpdate = true;
    return tex;
  }

  class World3DGraph {
    constructor(options) {
      this.container = options.container;
      this.labelLayer = options.labelLayer;
      this.hoverTip = options.hoverTip;
      this.graph = options.graph;
      this.onSelect = options.onSelect || function () {};
      this.onClear = options.onClear || function () {};

      this.N = this.graph.nodes.length;
      this.E = this.graph.edges.length;
      this.edgeWhy = this.graph.edgeWhy || {};

      this.adj = Array.from({ length: this.N }, () => new Set());
      this.graph.edges.forEach(([a, b]) => {
        this.adj[a].add(b);
        this.adj[b].add(a);
      });

      this.viewMode = 'constellation';
      this.selectedIdx = -1;
      this.hop1List = [];
      this.hop2List = [];
      this.hop1Set = new Set();
      this.hop2Set = new Set();
      this.focusArc1Pairs = [];
      this.focusArc2Pairs = [];
      this.autoRotate = true;
      this.isVisible = true;
      this.dualAlpha = 0;
      this.clockT = 0;

      this.camTarget = new THREE.Vector3(0, 0, 0);
      this.desiredTarget = new THREE.Vector3(0, 0, 0);
      this.sph = { theta: 0.52, phi: 1.24, radius: 265 };
      this.desiredSph = { theta: 0.52, phi: 1.24, radius: 265 };

      this.pointerMode = 'none';
      this.draggedNodeIdx = -1;
      this.lastX = 0;
      this.lastY = 0;
      this.movedDist = 0;

      this._initThree();
      this._buildObjects();
      this._initLabels();
      this._bindEvents();
      this.applyTheme();
      this._startLoop();
    }

    _initThree() {
      const rect = this.container.getBoundingClientRect();
      this.width = Math.max(320, rect.width || 800);
      this.height = Math.max(360, rect.height || 580);

      this.scene = new THREE.Scene();
      this.camera = new THREE.PerspectiveCamera(45, this.width / this.height, 1, 1600);
      this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      this.renderer.setSize(this.width, this.height);
      this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
      this.renderer.toneMappingExposure = 1.06;
      this.container.appendChild(this.renderer.domElement);

      this.scene.add(new THREE.HemisphereLight(0xfffcf5, 0x7c766c, 0.92));
      const keyLight = new THREE.DirectionalLight(0xfff6ea, 1.05);
      keyLight.position.set(160, 220, 180);
      this.scene.add(keyLight);
      const rimLight = new THREE.DirectionalLight(0x9be2e8, 0.52);
      rimLight.position.set(-180, 90, -160);
      this.scene.add(rimLight);
      const bounceLight = new THREE.DirectionalLight(0xf3cbb0, 0.34);
      bounceLight.position.set(60, -180, -80);
      this.scene.add(bounceLight);

      // Ambient depth dust
      const dustCount = 240;
      const dustArr = new Float32Array(dustCount * 3);
      for (let i = 0; i < dustCount; i++) {
        const r = 135 + Math.random() * 210;
        const th = Math.random() * Math.PI * 2;
        const ph = Math.acos(2 * Math.random() - 1);
        dustArr[i * 3] = r * Math.sin(ph) * Math.cos(th);
        dustArr[i * 3 + 1] = r * Math.cos(ph);
        dustArr[i * 3 + 2] = r * Math.sin(ph) * Math.sin(th);
      }
      const dustGeo = new THREE.BufferGeometry();
      dustGeo.setAttribute('position', new THREE.BufferAttribute(dustArr, 3));
      this.dustMat = new THREE.PointsMaterial({ color: 0xb8b2a2, size: 1.7, transparent: true, opacity: 0.36 });
      this.dustCloud = new THREE.Points(dustGeo, this.dustMat);
      this.scene.add(this.dustCloud);

      // Dual-layer grids
      this.slowGrid = new THREE.GridHelper(270, 22, 0x999999, 0xcccccc);
      this.slowGrid.position.y = -48;
      this.slowGrid.material.transparent = true;
      this.slowGrid.material.opacity = 0;
      this.scene.add(this.slowGrid);

      this.fastGrid = new THREE.GridHelper(270, 22, 0xc96442, 0xd8cfc0);
      this.fastGrid.position.y = 48;
      this.fastGrid.material.transparent = true;
      this.fastGrid.material.opacity = 0;
      this.scene.add(this.fastGrid);
    }

    _buildObjects() {
      const glowTex = makeGlowTexture(0.9);
      const pulseTex = makeGlowTexture(1.0);

      const conceptOrbGeo = new THREE.SphereGeometry(1, 26, 20);
      const innerCoreGeo = new THREE.SphereGeometry(0.56, 14, 12);
      const thinRingGeo = new THREE.TorusGeometry(1.48, 0.048, 12, 42);
      const mechRingOuterGeo = new THREE.TorusGeometry(1.36, 0.062, 12, 38);
      const mechRingInnerGeo = new THREE.TorusGeometry(1.02, 0.048, 10, 30);
      const mechCrystalGeo = new THREE.OctahedronGeometry(0.68, 0);
      const satDotGeo = new THREE.SphereGeometry(0.22, 10, 8);
      const fastDiscGeo = new THREE.CylinderGeometry(1.35, 1.35, 0.28, 26);
      const hitGeo = new THREE.SphereGeometry(1.7, 10, 8);
      const hitMat = new THREE.MeshBasicMaterial({ visible: false });

      this.nodeGroups = [];
      this.hitProxies = [];
      this.conceptCores = [];
      this.conceptAuras = [];
      this.mechAstrolabes = [];
      this.fastOrbits = [];
      this.fastTwinGroups = [];
      this.fastNodeIndices = [];

      this.curPos = this.graph.nodes.map(n => new THREE.Vector3(n.p3[0], n.p3[1], n.p3[2]));
      this.targetPos = this.graph.nodes.map(n => new THREE.Vector3(n.p3[0], n.p3[1], n.p3[2]));
      this.curScale = this.graph.nodes.map(() => 1.0);
      this.targetScale = this.graph.nodes.map(() => 1.0);
      this.dragVel = this.graph.nodes.map(() => new THREE.Vector3());
      this.breathPhase = this.graph.nodes.map((_, i) => (i * 1.6180339) % (Math.PI * 2));

      this.graph.nodes.forEach((n, i) => {
        const isMech = n.kind === 'mechanism';
        const baseRadius = Math.min(4.2, 1.45 + Math.sqrt(n.deg) * 0.36 + (n.hasFast ? 0.5 : 0));

        const group = new THREE.Group();
        group.position.copy(this.curPos[i]);
        group.scale.setScalar(baseRadius);
        group.userData = { nodeIndex: i, baseRadius };

        const proxy = new THREE.Mesh(hitGeo, hitMat);
        proxy.userData = { nodeIndex: i };
        group.add(proxy);
        this.hitProxies.push(proxy);

        if (!isMech) {
          const orbMat = new THREE.MeshPhysicalMaterial({
            color: 0x1b5e63,
            roughness: 0.24,
            metalness: 0.08,
            clearcoat: 0.65,
            clearcoatRoughness: 0.2,
            transparent: true,
            opacity: 0.96,
          });
          group.add(new THREE.Mesh(conceptOrbGeo, orbMat));
          this.conceptCores.push({ mat: orbMat, nodeIndex: i });

          if (n.deg >= 7 || n.hasFast) {
            const spMat = new THREE.SpriteMaterial({
              map: glowTex,
              color: 0x4b9da3,
              transparent: true,
              opacity: n.hasFast ? 0.4 : 0.25,
              depthWrite: false,
            });
            const aura = new THREE.Sprite(spMat);
            aura.scale.setScalar(3.3);
            group.add(aura);
            this.conceptAuras.push({ mat: spMat, nodeIndex: i, baseOp: spMat.opacity });
          }

          if (n.deg >= 12) {
            const mMat = new THREE.MeshStandardMaterial({
              color: 0x4b9da3,
              roughness: 0.35,
              metalness: 0.45,
              transparent: true,
              opacity: 0.55,
            });
            const mRing = new THREE.Mesh(thinRingGeo, mMat);
            mRing.rotation.set(Math.PI * 0.38, (i % 6) * 0.4, 0);
            group.add(mRing);
            this.mechAstrolabes.push({ outer: mRing, inner: null, coreMat: mMat, ringMat: mMat, nodeIndex: i, isHubRing: true });
          }
        } else {
          const coreMat = new THREE.MeshPhysicalMaterial({
            color: 0xc96442,
            roughness: 0.2,
            metalness: 0.25,
            clearcoat: 0.7,
            transparent: true,
            opacity: 0.96,
          });
          const ringMat = new THREE.MeshStandardMaterial({
            color: 0xa37b4e,
            roughness: 0.32,
            metalness: 0.55,
            transparent: true,
            opacity: 0.85,
          });
          const crystal = new THREE.Mesh(mechCrystalGeo, coreMat);
          const outerRing = new THREE.Mesh(mechRingOuterGeo, ringMat);
          const innerRing = new THREE.Mesh(mechRingInnerGeo, ringMat);
          outerRing.rotation.set(Math.PI * 0.32, i * 0.5, 0);
          innerRing.rotation.set(-Math.PI * 0.28, 0, i * 0.4);
          group.add(crystal, outerRing, innerRing);
          this.mechAstrolabes.push({ outer: outerRing, inner: innerRing, crystal, coreMat, ringMat, nodeIndex: i, isHubRing: false });
        }

        if (n.hasFast) {
          this.fastNodeIndices.push(i);
          const orbitPivot = new THREE.Group();
          orbitPivot.rotation.set(Math.PI * 0.35 + (i % 5) * 0.14, (i % 7) * 0.3, 0);
          const trackMat = new THREE.MeshBasicMaterial({ color: 0xd47e28, transparent: true, opacity: 0.48 });
          const track = new THREE.Mesh(thinRingGeo, trackMat);
          track.scale.setScalar(1.16);
          orbitPivot.add(track);

          const satCount = Math.min(3, Math.max(1, Math.ceil(n.expCount / 4)));
          const satMat = new THREE.MeshBasicMaterial({ color: 0xd47e28, transparent: true, opacity: 0.95 });
          for (let s = 0; s < satCount; s++) {
            const ang = (s / satCount) * Math.PI * 2;
            const sat = new THREE.Mesh(satDotGeo, satMat);
            sat.position.set(Math.cos(ang) * 1.72, Math.sin(ang) * 1.72, 0);
            orbitPivot.add(sat);
          }
          group.add(orbitPivot);
          this.fastOrbits.push({ pivot: orbitPivot, trackMat, satMat, speed: 0.011 + (i % 4) * 0.003, nodeIndex: i });

          const twinGroup = new THREE.Group();
          const discMat = new THREE.MeshPhysicalMaterial({
            color: 0xd47e28,
            emissive: 0xc96442,
            emissiveIntensity: 0.25,
            roughness: 0.22,
            metalness: 0.2,
            clearcoat: 0.6,
            transparent: true,
            opacity: 0,
          });
          const disc = new THREE.Mesh(fastDiscGeo, discMat);
          const coreDot = new THREE.Mesh(innerCoreGeo, discMat);
          coreDot.position.y = 0.45;
          twinGroup.add(disc, coreDot);
          const fProxy = new THREE.Mesh(hitGeo, hitMat);
          fProxy.userData = { nodeIndex: i, isFastTwin: true };
          twinGroup.add(fProxy);
          this.hitProxies.push(fProxy);
          twinGroup.scale.setScalar(Math.min(2.6, 1.15 + Math.sqrt(n.expCount) * 0.36));
          twinGroup.visible = false;
          this.scene.add(twinGroup);
          this.fastTwinGroups.push({ group: twinGroup, mat: discMat, nodeIndex: i });
        }

        this.scene.add(group);
        this.nodeGroups.push(group);
      });

      // Vertical projection pillars
      this.pillarGeo = new THREE.BufferGeometry();
      this.pillarGeo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(this.fastNodeIndices.length * 6), 3));
      this.pillarMat = new THREE.LineBasicMaterial({ color: 0xc96442, transparent: true, opacity: 0 });
      this.pillarLines = new THREE.LineSegments(this.pillarGeo, this.pillarMat);
      this.pillarLines.visible = false;
      this.scene.add(this.pillarLines);

      // Base edges
      this.baseEdgeGeo = new THREE.BufferGeometry();
      this.baseEdgeGeo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(this.E * 6), 3));
      this.baseEdgeMat = new THREE.LineBasicMaterial({ color: 0xcec8b8, transparent: true, opacity: 0.26 });
      this.scene.add(new THREE.LineSegments(this.baseEdgeGeo, this.baseEdgeMat));

      // Curved 3D Bezier arcs for Focus Bloom
      this.ARC_SEGS = 20;
      this.MAX_ARC1 = 80;
      this.MAX_ARC2 = 160;
      this.arc1Arr = new Float32Array(this.MAX_ARC1 * this.ARC_SEGS * 6);
      this.arc1Geo = new THREE.BufferGeometry();
      this.arc1Geo.setAttribute('position', new THREE.BufferAttribute(this.arc1Arr, 3));
      this.arc1Geo.setDrawRange(0, 0);
      this.arc1Mat = new THREE.LineBasicMaterial({ color: 0x1b5e63, transparent: true, opacity: 0.92 });
      this.scene.add(new THREE.LineSegments(this.arc1Geo, this.arc1Mat));

      this.arc2Arr = new Float32Array(this.MAX_ARC2 * this.ARC_SEGS * 6);
      this.arc2Geo = new THREE.BufferGeometry();
      this.arc2Geo.setAttribute('position', new THREE.BufferAttribute(this.arc2Arr, 3));
      this.arc2Geo.setDrawRange(0, 0);
      this.arc2Mat = new THREE.LineBasicMaterial({ color: 0xc96442, transparent: true, opacity: 0.44 });
      this.scene.add(new THREE.LineSegments(this.arc2Geo, this.arc2Mat));

      // Flowing pulses
      this.MAX_PULSES = 120;
      this.pulseGeo = new THREE.BufferGeometry();
      this.pulseGeo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(this.MAX_PULSES * 3), 3));
      this.pulseMat = new THREE.PointsMaterial({
        map: pulseTex,
        color: 0xc96442,
        size: 7.2,
        transparent: true,
        opacity: 0.95,
        depthWrite: false,
      });
      this.pulsePoints = new THREE.Points(this.pulseGeo, this.pulseMat);
      this.pulsePoints.visible = false;
      this.scene.add(this.pulsePoints);
    }

    _initLabels() {
      this.topHubIndices = [...this.graph.nodes]
        .sort((a, b) => (b.deg + (b.hasFast ? 6 : 0)) - (a.deg + (a.hasFast ? 6 : 0)))
        .slice(0, 14)
        .map(n => n.id);

      this.labelPool = [];
      for (let i = 0; i < 42; i++) {
        const el = document.createElement('div');
        el.className = 'w3d-label';
        el.style.display = 'none';
        this.labelLayer.appendChild(el);
        this.labelPool.push(el);
      }

      this.slowPlaneLabel = document.createElement('div');
      this.slowPlaneLabel.className = 'w3d-plane-tag';
      this.slowPlaneLabel.textContent = 'SLOW LAYER · 305 慢层结构因果底座';
      this.slowPlaneLabel.style.display = 'none';
      this.labelLayer.appendChild(this.slowPlaneLabel);

      this.fastPlaneLabel = document.createElement('div');
      this.fastPlaneLabel.className = 'w3d-plane-tag';
      this.fastPlaneLabel.textContent = 'FAST LAYER · 65 节点 / 185 非日历预期';
      this.fastPlaneLabel.style.display = 'none';
      this.labelLayer.appendChild(this.fastPlaneLabel);
    }

    getEdgeExplanation(idxA, idxB) {
      const u = Math.min(idxA, idxB);
      const v = Math.max(idxA, idxB);
      return this.edgeWhy[`${u}-${v}`] || '';
    }

    applyTheme() {
      const host = this.container.closest('[data-w3d-skin]') || document.documentElement;
      const isDark = host.getAttribute('data-w3d-skin') === 'charcoal';
      const bgCol = new THREE.Color(cssVar(host, '--gl-bg') || '#F5F4ED');
      this.scene.background = bgCol;
      this.scene.fog = new THREE.FogExp2(bgCol, 0.00125);

      const cConcept = new THREE.Color(cssVar(host, '--gl-concept') || '#1B5E63');
      const cRim = new THREE.Color(cssVar(host, '--gl-concept-rim') || '#4B9DA3');
      const cMech = new THREE.Color(cssVar(host, '--gl-mech') || '#C96442');
      const cMechRing = new THREE.Color(cssVar(host, '--gl-mech-ring') || '#A37B4E');
      const cFast = new THREE.Color(cssVar(host, '--gl-fast') || '#D47E28');
      const cEdge = new THREE.Color(cssVar(host, '--gl-edge') || '#CEC8B8');
      const cArc1 = new THREE.Color(cssVar(host, '--gl-arc1') || '#1B5E63');
      const cArc2 = new THREE.Color(cssVar(host, '--gl-arc2') || '#C96442');
      const cPillar = new THREE.Color(cssVar(host, '--gl-pillar') || '#C96442');
      const cDust = new THREE.Color(cssVar(host, '--gl-dust') || '#B8B2A2');

      this.conceptCores.forEach(o => {
        o.mat.color.copy(cConcept);
        o.mat.emissive.copy(isDark ? cConcept : new THREE.Color(0x000000));
        o.mat.emissiveIntensity = isDark ? 0.34 : 0.04;
      });
      this.conceptAuras.forEach(o => {
        o.mat.color.copy(this.graph.nodes[o.nodeIndex].hasFast ? cFast : cRim);
      });
      this.mechAstrolabes.forEach(o => {
        if (o.isHubRing) {
          o.ringMat.color.copy(cRim);
        } else {
          o.coreMat.color.copy(cMech);
          o.coreMat.emissive.copy(isDark ? cMech : new THREE.Color(0x000000));
          o.coreMat.emissiveIntensity = isDark ? 0.38 : 0.05;
          o.ringMat.color.copy(cMechRing);
        }
      });
      this.fastOrbits.forEach(o => {
        o.trackMat.color.copy(cFast);
        o.satMat.color.copy(cFast);
      });
      this.fastTwinGroups.forEach(o => {
        o.mat.color.copy(cFast);
        o.mat.emissive.copy(cFast);
        o.mat.emissiveIntensity = isDark ? 0.48 : 0.16;
      });
      this.baseEdgeMat.color.copy(cEdge);
      this.arc1Mat.color.copy(cArc1);
      this.arc2Mat.color.copy(cArc2);
      this.pillarMat.color.copy(cPillar);
      this.pulseMat.color.copy(cArc2);
      this.dustMat.color.copy(cDust);
      this._updateMaterialOpacity();
    }

    _recomputeTargets() {
      if (this.selectedIdx < 0) {
        for (let i = 0; i < this.N; i++) {
          if (this.viewMode === 'duallayer') {
            this.targetPos[i].set(this.graph.nodes[i].p2[0], -48, this.graph.nodes[i].p2[1]);
          } else {
            const p = this.graph.nodes[i].p3;
            this.targetPos[i].set(p[0], p[1], p[2]);
          }
          this.targetScale[i] = 1.0;
        }
        return;
      }

      const yBase = this.viewMode === 'duallayer' ? -48 : 0;
      this.targetPos[this.selectedIdx].set(0, yBase, 0);
      this.targetScale[this.selectedIdx] = 1.55;

      const h1Count = this.hop1List.length;
      const h1Angles = new Map();
      this.hop1List.forEach((ni, idx) => {
        const ang = (idx / Math.max(1, h1Count)) * Math.PI * 2 + 0.25;
        h1Angles.set(ni, ang);
        const elev = this.viewMode === 'duallayer' ? 0 : Math.sin(idx * 2.15) * 19;
        const rad = h1Count > 14 ? 64 + (idx % 2) * 14 : 54;
        this.targetPos[ni].set(Math.cos(ang) * rad, yBase + elev, Math.sin(ang) * rad);
        this.targetScale[ni] = 1.24;
      });

      const h2Count = this.hop2List.length;
      this.hop2List.forEach((ni, idx) => {
        let sx = 0, sz = 0, cnt = 0;
        this.adj[ni].forEach(p => {
          if (h1Angles.has(p)) {
            const a = h1Angles.get(p);
            sx += Math.cos(a); sz += Math.sin(a); cnt++;
          }
        });
        const baseAng = cnt ? Math.atan2(sz, sx) : (idx / Math.max(1, h2Count)) * Math.PI * 2;
        const ang = baseAng + ((idx % 5) - 2) * 0.14;
        const elev = this.viewMode === 'duallayer' ? 0 : Math.cos(idx * 1.7) * 30;
        const rad = 106 + (idx % 3) * 10;
        this.targetPos[ni].set(Math.cos(ang) * rad, yBase + elev, Math.sin(ang) * rad);
        this.targetScale[ni] = 0.86;
      });

      for (let i = 0; i < this.N; i++) {
        if (i === this.selectedIdx || this.hop1Set.has(i) || this.hop2Set.has(i)) continue;
        const p = this.graph.nodes[i].p3;
        const v = new THREE.Vector3(p[0], p[1], p[2]);
        if (v.lengthSq() < 1) v.set(1, 0.5, 0.5);
        v.normalize().multiplyScalar(230 + (i % 7) * 14);
        if (this.viewMode === 'duallayer') v.y = -48;
        this.targetPos[i].copy(v);
        this.targetScale[i] = 0.42;
      }
    }

    _updateMaterialOpacity() {
      const focusing = this.selectedIdx >= 0;
      const alphaFor = ni => {
        if (!focusing) return 0.95;
        if (ni === this.selectedIdx) return 1.0;
        if (this.hop1Set.has(ni)) return 0.98;
        if (this.hop2Set.has(ni)) return 0.55;
        return 0.06;
      };
      this.conceptCores.forEach(o => { o.mat.opacity = alphaFor(o.nodeIndex); });
      this.conceptAuras.forEach(o => {
        const a = alphaFor(o.nodeIndex);
        o.mat.opacity = o.nodeIndex === this.selectedIdx ? 0.8 : (a > 0.5 ? o.baseOp : 0.02);
      });
      this.mechAstrolabes.forEach(o => {
        const a = alphaFor(o.nodeIndex);
        o.coreMat.opacity = a;
        o.ringMat.opacity = a * 0.9;
      });
      this.fastOrbits.forEach(o => {
        const a = alphaFor(o.nodeIndex);
        o.trackMat.opacity = a * 0.52;
        o.satMat.opacity = a;
      });
      this.baseEdgeMat.opacity = focusing ? 0.014 : 0.25;
      this.pulsePoints.visible = this.focusArc1Pairs.length > 0;
    }

    selectNode(idx) {
      if (idx < 0 || idx >= this.N) return;
      this.selectedIdx = idx;
      this.hop1Set.clear();
      this.hop2Set.clear();
      this.focusArc1Pairs = [];
      this.focusArc2Pairs = [];

      this.hop1List = Array.from(this.adj[idx]).sort((a, b) =>
        (this.graph.nodes[b].deg + (this.graph.nodes[b].hasFast ? 8 : 0)) -
        (this.graph.nodes[a].deg + (this.graph.nodes[a].hasFast ? 8 : 0))
      );
      this.hop1List.forEach(n1 => this.hop1Set.add(n1));

      const h2Cand = new Map();
      this.hop1List.forEach(n1 => {
        this.adj[n1].forEach(n2 => {
          if (n2 !== idx && !this.hop1Set.has(n2)) {
            h2Cand.set(n2, (h2Cand.get(n2) || 0) + 1);
          }
        });
      });
      this.hop2List = Array.from(h2Cand.keys())
        .sort((a, b) => (h2Cand.get(b) * 6 + this.graph.nodes[b].deg) - (h2Cand.get(a) * 6 + this.graph.nodes[a].deg))
        .slice(0, 22);
      this.hop2List.forEach(n2 => this.hop2Set.add(n2));

      this.hop1List.slice(0, this.MAX_ARC1).forEach(n1 => this.focusArc1Pairs.push([idx, n1]));
      for (const n2 of this.hop2List) {
        let linked = 0;
        for (const n1 of this.hop1List) {
          if (this.adj[n1].has(n2) && this.focusArc2Pairs.length < this.MAX_ARC2) {
            this.focusArc2Pairs.push([n1, n2]);
            linked++;
            if (linked >= 2) break;
          }
        }
      }

      this._recomputeTargets();
      this._updateMaterialOpacity();
      this.autoRotate = false;
      this.desiredTarget.set(0, this.viewMode === 'duallayer' ? -8 : 0, 0);
      this.desiredSph.phi = this.viewMode === 'duallayer' ? 1.1 : 1.18;
      this.desiredSph.radius = this.hop1List.length > 14 ? 200 : 168;

      this.onSelect({
        node: this.graph.nodes[idx],
        hop1: this.hop1List.map(ni => ({
          node: this.graph.nodes[ni],
          why: this.getEdgeExplanation(idx, ni),
        })),
        hop2Count: this.hop2List.length,
      });
    }

    focusByName(name) {
      const idx = this.graph.nodes.findIndex(n => n.name === name);
      if (idx >= 0) {
        this.selectNode(idx);
        return true;
      }
      return false;
    }

    clearSelection() {
      this.selectedIdx = -1;
      this.hop1List = [];
      this.hop2List = [];
      this.hop1Set.clear();
      this.hop2Set.clear();
      this.focusArc1Pairs = [];
      this.focusArc2Pairs = [];
      this._recomputeTargets();
      this._updateMaterialOpacity();
      this.desiredTarget.set(0, 0, 0);
      this.desiredSph.radius = this.viewMode === 'duallayer' ? 285 : 265;
      this.onClear();
    }

    setViewMode(mode) {
      this.viewMode = mode;
      this._recomputeTargets();
      if (this.selectedIdx < 0) {
        this.desiredTarget.set(0, 0, 0);
        this.desiredSph.phi = mode === 'duallayer' ? 1.12 : 1.24;
        this.desiredSph.radius = mode === 'duallayer' ? 285 : 265;
      } else {
        this.desiredTarget.set(0, mode === 'duallayer' ? -8 : 0, 0);
      }
    }

    setAutoRotate(on) {
      this.autoRotate = Boolean(on);
    }

    resetCamera() {
      this.clearSelection();
      this.desiredSph = { theta: 0.52, phi: this.viewMode === 'duallayer' ? 1.12 : 1.24, radius: this.viewMode === 'duallayer' ? 285 : 265 };
      this.autoRotate = true;
    }

    resize() {
      const rect = this.container.getBoundingClientRect();
      this.width = Math.max(320, rect.width);
      this.height = Math.max(340, rect.height);
      this.camera.aspect = this.width / this.height;
      this.camera.updateProjectionMatrix();
      this.renderer.setSize(this.width, this.height);
    }

    _bindEvents() {
      const el = this.container;
      const raycaster = new THREE.Raycaster();
      const pointerNDC = new THREE.Vector2();
      const dragPlane = new THREE.Plane();
      const dragHit = new THREE.Vector3();

      const pickAt = (clientX, clientY) => {
        const rect = el.getBoundingClientRect();
        pointerNDC.x = ((clientX - rect.left) / rect.width) * 2 - 1;
        pointerNDC.y = -((clientY - rect.top) / rect.height) * 2 + 1;
        raycaster.setFromCamera(pointerNDC, this.camera);
        const hits = raycaster.intersectObjects(this.hitProxies, false);
        for (const h of hits) {
          const idx = h.object.userData.nodeIndex;
          if (this.selectedIdx >= 0 && idx !== this.selectedIdx && !this.hop1Set.has(idx) && !this.hop2Set.has(idx)) continue;
          return idx;
        }
        return -1;
      };

      el.addEventListener('pointerdown', e => {
        this.lastX = e.clientX;
        this.lastY = e.clientY;
        this.movedDist = 0;
        el.setPointerCapture(e.pointerId);

        if (e.button === 2 || e.shiftKey) {
          this.pointerMode = 'pan';
          el.classList.add('dragging-orbit');
          return;
        }
        const hitIdx = pickAt(e.clientX, e.clientY);
        if (hitIdx >= 0) {
          this.pointerMode = 'drag-node';
          this.draggedNodeIdx = hitIdx;
          this.autoRotate = false;
          const camDir = new THREE.Vector3();
          this.camera.getWorldDirection(camDir);
          dragPlane.setFromNormalAndCoplanarPoint(camDir, this.curPos[hitIdx]);
          el.classList.add('dragging-node');
        } else {
          this.pointerMode = 'orbit';
          el.classList.add('dragging-orbit');
        }
      });

      el.addEventListener('pointermove', e => {
        const dx = e.clientX - this.lastX;
        const dy = e.clientY - this.lastY;
        this.movedDist += Math.hypot(dx, dy);
        this.lastX = e.clientX;
        this.lastY = e.clientY;

        if (this.pointerMode === 'orbit') {
          this.desiredSph.theta -= dx * 0.0066;
          this.desiredSph.phi = Math.max(0.18, Math.min(Math.PI - 0.18, this.desiredSph.phi - dy * 0.0066));
          this.autoRotate = false;
          return;
        }
        if (this.pointerMode === 'pan') {
          const ps = this.desiredSph.radius * 0.0014;
          const right = new THREE.Vector3().setFromMatrixColumn(this.camera.matrix, 0);
          const up = new THREE.Vector3().setFromMatrixColumn(this.camera.matrix, 1);
          this.desiredTarget.addScaledVector(right, -dx * ps);
          this.desiredTarget.addScaledVector(up, dy * ps);
          return;
        }
        if (this.pointerMode === 'drag-node' && this.draggedNodeIdx >= 0) {
          const rect = el.getBoundingClientRect();
          pointerNDC.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
          pointerNDC.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
          raycaster.setFromCamera(pointerNDC, this.camera);
          if (raycaster.ray.intersectPlane(dragPlane, dragHit)) {
            const delta = dragHit.clone().sub(this.curPos[this.draggedNodeIdx]);
            this.curPos[this.draggedNodeIdx].copy(dragHit);
            this.targetPos[this.draggedNodeIdx].copy(dragHit);
            this.adj[this.draggedNodeIdx].forEach(ni => {
              if (this.selectedIdx < 0 || ni === this.selectedIdx || this.hop1Set.has(ni) || this.hop2Set.has(ni)) {
                this.dragVel[ni].addScaledVector(delta, 0.22);
              }
            });
          }
          return;
        }

        const hitIdx = pickAt(e.clientX, e.clientY);
        el.classList.toggle('hovering-node', hitIdx >= 0);
        if (hitIdx >= 0 && this.hoverTip) {
          const n = this.graph.nodes[hitIdx];
          const edgeReason = (this.selectedIdx >= 0 && this.hop1Set.has(hitIdx))
            ? this.getEdgeExplanation(this.selectedIdx, hitIdx)
            : '';
          this.hoverTip.style.display = 'block';
          const rect = el.getBoundingClientRect();
          const lx = Math.min(rect.width - 295, Math.max(12, e.clientX - rect.left + 14));
          const ly = Math.min(rect.height - 135, Math.max(12, e.clientY - rect.top + 14));
          this.hoverTip.style.left = lx + 'px';
          this.hoverTip.style.top = ly + 'px';
          this.hoverTip.innerHTML = `
            <div class="w3d-tip-meta">${n.kind === 'mechanism' ? '传导机制 · 天文仪' : '概念节点 · 琉璃珠'} · ${n.group}</div>
            <div class="w3d-tip-name">${n.name}</div>
            <div class="w3d-tip-sub">1 跳 ${n.deg} · 快层预期 ${n.expCount} 条 · 点击聚焦 / 按住拖拽</div>
            ${edgeReason ? `<div class="w3d-tip-why">${edgeReason}</div>` : ''}
          `;
        } else if (this.hoverTip) {
          this.hoverTip.style.display = 'none';
        }
      });

      el.addEventListener('pointerup', () => {
        if (this.pointerMode === 'drag-node' && this.movedDist < 5 && this.draggedNodeIdx >= 0) {
          this.selectNode(this.draggedNodeIdx);
        } else if (this.pointerMode === 'orbit' && this.movedDist < 4 && this.selectedIdx >= 0) {
          this.clearSelection();
        }
        this.pointerMode = 'none';
        this.draggedNodeIdx = -1;
        el.classList.remove('dragging-orbit', 'dragging-node');
      });

      el.addEventListener('pointerleave', () => {
        if (this.hoverTip) this.hoverTip.style.display = 'none';
      });
      el.addEventListener('contextmenu', e => e.preventDefault());
      el.addEventListener('wheel', e => {
        // Only hijack wheel when in fullscreen or Ctrl pressed or actively hovering canvas with intent
        e.preventDefault();
        this.desiredSph.radius = Math.max(66, Math.min(480, this.desiredSph.radius * (1 + e.deltaY * 0.00085)));
      }, { passive: false });

      if (typeof ResizeObserver !== 'undefined') {
        new ResizeObserver(() => this.resize()).observe(el);
      } else {
        window.addEventListener('resize', () => this.resize());
      }

      new IntersectionObserver(([entry]) => {
        this.isVisible = entry.isIntersecting;
      }, { threshold: 0.05 }).observe(el);
    }

    _startLoop() {
      const projVec = new THREE.Vector3();
      const midVec = new THREE.Vector3();
      const pPrev = new THREE.Vector3();
      const pCurr = new THREE.Vector3();

      const evalArc = (pa, pb, lift, t, out) => {
        midVec.addVectors(pa, pb).multiplyScalar(0.5);
        midVec.y += lift;
        const inv = 1 - t;
        out.set(
          inv * inv * pa.x + 2 * inv * t * midVec.x + t * t * pb.x,
          inv * inv * pa.y + 2 * inv * t * midVec.y + t * t * pb.y,
          inv * inv * pa.z + 2 * inv * t * midVec.z + t * t * pb.z
        );
      };

      const writeArcs = (pairs, arr, geo, liftScale) => {
        let segCount = 0;
        for (let p = 0; p < pairs.length; p++) {
          const [a, b] = pairs[p];
          const pa = this.curPos[a], pb = this.curPos[b];
          const lift = pa.distanceTo(pb) * liftScale;
          evalArc(pa, pb, lift, 0, pPrev);
          for (let s = 1; s <= this.ARC_SEGS; s++) {
            evalArc(pa, pb, lift, s / this.ARC_SEGS, pCurr);
            const k = segCount * 6;
            arr[k] = pPrev.x; arr[k + 1] = pPrev.y; arr[k + 2] = pPrev.z;
            arr[k + 3] = pCurr.x; arr[k + 4] = pCurr.y; arr[k + 5] = pCurr.z;
            pPrev.copy(pCurr);
            segCount++;
          }
        }
        geo.setDrawRange(0, segCount * 2);
        geo.attributes.position.needsUpdate = true;
      };

      const tick = () => {
        requestAnimationFrame(tick);
        if (!this.isVisible || document.hidden) return;
        this.clockT += 0.016;

        if (this.autoRotate && this.pointerMode === 'none') {
          this.desiredSph.theta += 0.0016;
        }

        for (let i = 0; i < this.N; i++) {
          if (i !== this.draggedNodeIdx) {
            this.curPos[i].add(this.dragVel[i]);
            this.dragVel[i].multiplyScalar(0.84);
            this.curPos[i].lerp(this.targetPos[i], 0.085);
          }
          const bobAmp = this.selectedIdx >= 0 ? (i === this.selectedIdx ? 0.5 : (this.hop1Set.has(i) ? 0.8 : 0.25)) : 0.72;
          const bobY = Math.sin(this.clockT * 1.15 + this.breathPhase[i]) * bobAmp;
          this.nodeGroups[i].position.set(this.curPos[i].x, this.curPos[i].y + bobY, this.curPos[i].z);
          this.curScale[i] += (this.targetScale[i] - this.curScale[i]) * 0.1;
          this.nodeGroups[i].scale.setScalar(this.nodeGroups[i].userData.baseRadius * this.curScale[i]);
        }

        this.sph.theta += (this.desiredSph.theta - this.sph.theta) * 0.085;
        this.sph.phi += (this.desiredSph.phi - this.sph.phi) * 0.085;
        this.sph.radius += (this.desiredSph.radius - this.sph.radius) * 0.085;
        this.camTarget.lerp(this.desiredTarget, 0.085);

        this.camera.position.set(
          this.camTarget.x + this.sph.radius * Math.sin(this.sph.phi) * Math.sin(this.sph.theta),
          this.camTarget.y + this.sph.radius * Math.cos(this.sph.phi),
          this.camTarget.z + this.sph.radius * Math.sin(this.sph.phi) * Math.cos(this.sph.theta)
        );
        this.camera.lookAt(this.camTarget);

        // Edges
        const bp = this.baseEdgeGeo.attributes.position.array;
        for (let e = 0; e < this.E; e++) {
          const pa = this.curPos[this.graph.edges[e][0]], pb = this.curPos[this.graph.edges[e][1]];
          const k = e * 6;
          bp[k] = pa.x; bp[k + 1] = pa.y; bp[k + 2] = pa.z;
          bp[k + 3] = pb.x; bp[k + 4] = pb.y; bp[k + 5] = pb.z;
        }
        this.baseEdgeGeo.attributes.position.needsUpdate = true;

        if (this.selectedIdx >= 0) {
          writeArcs(this.focusArc1Pairs, this.arc1Arr, this.arc1Geo, 0.16);
          writeArcs(this.focusArc2Pairs, this.arc2Arr, this.arc2Geo, 0.12);
          const pArr = this.pulseGeo.attributes.position.array;
          let pCount = 0;
          for (let i = 0; i < this.focusArc1Pairs.length && pCount < this.MAX_PULSES; i++) {
            const [a, b] = this.focusArc1Pairs[i];
            const pa = this.curPos[a], pb = this.curPos[b];
            const lift = pa.distanceTo(pb) * 0.16;
            for (let m = 0; m < 2 && pCount < this.MAX_PULSES; m++) {
              const t = (this.clockT * 0.42 + i * 0.19 + m * 0.5) % 1;
              evalArc(pa, pb, lift, t, pCurr);
              const k = pCount * 3;
              pArr[k] = pCurr.x; pArr[k + 1] = pCurr.y; pArr[k + 2] = pCurr.z;
              pCount++;
            }
          }
          this.pulseGeo.setDrawRange(0, pCount);
          this.pulseGeo.attributes.position.needsUpdate = true;
        } else {
          this.arc1Geo.setDrawRange(0, 0);
          this.arc2Geo.setDrawRange(0, 0);
        }

        // Dual layer morph
        const wantDual = this.viewMode === 'duallayer' ? 1 : 0;
        this.dualAlpha += (wantDual - this.dualAlpha) * 0.08;
        const showDual = this.dualAlpha > 0.02;
        this.slowGrid.material.opacity = this.dualAlpha * (this.selectedIdx >= 0 ? 0.16 : 0.36);
        this.fastGrid.material.opacity = this.dualAlpha * (this.selectedIdx >= 0 ? 0.22 : 0.44);
        this.pillarLines.visible = showDual;
        this.pillarMat.opacity = this.dualAlpha * (this.selectedIdx >= 0 ? 0.45 : 0.55);

        if (showDual) {
          const pp = this.pillarGeo.attributes.position.array;
          this.fastTwinGroups.forEach((o, idx) => {
            const ni = o.nodeIndex;
            const pSlow = this.curPos[ni];
            const yFast = pSlow.y + 96 * this.dualAlpha;
            const rel = this.selectedIdx < 0 || ni === this.selectedIdx || this.hop1Set.has(ni);
            o.group.visible = rel;
            o.group.position.set(pSlow.x, yFast + Math.sin(this.clockT * 1.4 + this.breathPhase[ni]) * 1.1, pSlow.z);
            o.group.rotation.y += 0.012;
            o.mat.opacity = this.dualAlpha * (rel ? 0.96 : 0.05);
            const k = idx * 6;
            if (rel) {
              pp[k] = pSlow.x; pp[k + 1] = pSlow.y; pp[k + 2] = pSlow.z;
              pp[k + 3] = pSlow.x; pp[k + 4] = yFast; pp[k + 5] = pSlow.z;
            } else {
              pp[k] = pp[k + 1] = pp[k + 2] = pp[k + 3] = pp[k + 4] = pp[k + 5] = 0;
            }
          });
          this.pillarGeo.attributes.position.needsUpdate = true;
        } else {
          this.fastTwinGroups.forEach(o => { o.group.visible = false; });
        }

        // Living rotation
        this.mechAstrolabes.forEach(o => {
          o.outer.rotation.z += 0.008;
          if (o.inner) o.inner.rotation.x -= 0.012;
          if (o.crystal) o.crystal.rotation.y += 0.01;
        });
        this.fastOrbits.forEach(o => {
          o.pivot.visible = !showDual;
          o.pivot.rotation.z += o.speed;
        });
        this.dustCloud.rotation.y += 0.00035;

        // Projected labels with screen-space de-overlap
        const labelTargets = this.selectedIdx >= 0
          ? [this.selectedIdx, ...this.hop1List.slice(0, 20), ...this.hop2List.slice(0, 10)]
          : this.topHubIndices;

        const wHalf = this.width / 2;
        const hHalf = this.height / 2;
        const placed = [];

        for (let i = 0; i < this.labelPool.length; i++) {
          const el = this.labelPool[i];
          if (i >= labelTargets.length) { el.style.display = 'none'; continue; }
          const ni = labelTargets[i];
          const n = this.graph.nodes[ni];
          projVec.copy(this.curPos[ni]);
          projVec.y += this.nodeGroups[ni].scale.y * 1.45 + 1.5;
          projVec.project(this.camera);
          if (projVec.z > 1) { el.style.display = 'none'; continue; }
          let sx = projVec.x * wHalf + wHalf;
          let sy = -projVec.y * hHalf + hHalf;
          if (sx < 16 || sx > this.width - 16 || sy < 16 || sy > this.height - 16) {
            el.style.display = 'none';
            continue;
          }
          for (let p = 0; p < placed.length; p++) {
            const [px, py] = placed[p];
            if (Math.abs(sx - px) < 92 && Math.abs(sy - py) < 22) {
              sy += (sy >= py ? 21 : -21);
            }
          }
          placed.push([sx, sy]);
          const isSel = ni === this.selectedIdx;
          const isH1 = this.hop1Set.has(ni);
          const isH2 = this.hop2Set.has(ni);
          const dotColor = n.kind === 'mechanism' ? 'var(--gl-mech)' : (n.hasFast ? 'var(--gl-fast)' : 'var(--gl-concept)');
          el.style.display = 'block';
          el.innerHTML = (isSel ? '' : `<span class="lbl-dot" style="background:${dotColor};"></span>`) + n.name + (isH1 && n.hasFast ? ` · ${n.expCount}` : '');
          el.className = 'w3d-label' + (isSel ? ' is-selected' : isH1 ? ' is-hop1' : isH2 ? ' is-hop2' : '');
          el.style.transform = `translate3d(${sx.toFixed(1)}px, ${sy.toFixed(1)}px, 0) translate(-50%, -120%)`;
        }

        if (this.dualAlpha > 0.35) {
          [[this.slowPlaneLabel, new THREE.Vector3(-124, -48, 122)], [this.fastPlaneLabel, new THREE.Vector3(-124, 48, 122)]].forEach(([el, v]) => {
            projVec.copy(v).project(this.camera);
            if (projVec.z < 1) {
              el.style.display = 'block';
              el.style.opacity = String(this.dualAlpha.toFixed(2));
              el.style.transform = `translate3d(${(projVec.x * wHalf + wHalf).toFixed(1)}px, ${(-projVec.y * hHalf + hHalf).toFixed(1)}px, 0) translate(-10%, -50%)`;
            } else {
              el.style.display = 'none';
            }
          });
        } else {
          this.slowPlaneLabel.style.display = 'none';
          this.fastPlaneLabel.style.display = 'none';
        }

        this.renderer.render(this.scene, this.camera);
      };

      requestAnimationFrame(tick);
    }
  }

  global.World3DGraph = World3DGraph;
})(window);
