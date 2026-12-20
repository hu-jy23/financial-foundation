"""Build a refined 305-node interactive 3D WebGL Financial World Model.

Upgrades v2:
- Sculpted 3D artifacts instead of raw polyhedra:
  * Concept nodes: glossy ceramic/glass core + soft procedural radial aura + subtle meridian ring on hubs
  * Mechanism nodes: miniature gyroscopic astrolabe (inner luminous crystal + dual fine counter-rotating rings)
  * Fast-layer expectation nodes: fine orbital track with orbiting belief-satellite sparks
- Dynamic Spatial Focus Bloom on click:
  * Clicking any node smoothly pushes unrelated background nodes far outward into faint stardust
  * Selected node glides to clean center stage while 1-hop & 2-hop causal neighbors bloom into
    uncluttered, well-spaced 3D orbits connected by graceful 3D curved Bezier arcs + flowing signal pulses
  * Clicking blank space or Close smoothly restores the full 305-node constellation
- Living ambient micro-motion (gentle harmonic breathing & orbital rotation) + 2D screen-space label de-overlap
"""
from __future__ import annotations

import json
import pathlib
import re
from collections import Counter, defaultdict

import numpy as np

SHOWCASE_DIR = pathlib.Path(__file__).resolve().parent
WT_RECENT_ROOT = SHOWCASE_DIR.parents[1]
GRAPH_ROOT = WT_RECENT_ROOT / "graph"
OUT_HTML = SHOWCASE_DIR / "prototypes" / "graph_3d_interactive.html"

LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+\.md)\)")


def extract_clean_excerpt(md_text: str, max_len: int = 240) -> str:
    lines = md_text.splitlines()
    start = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                start = i + 1
                break
    paras, buf = [], []
    for line in lines[start:]:
        s = line.strip()
        if not s:
            if buf:
                paras.append(" ".join(buf))
                buf = []
            continue
        if s.startswith("#") or s.startswith("|") or s.startswith(">") or s.startswith("---"):
            if buf:
                paras.append(" ".join(buf))
                buf = []
            continue
        if s.startswith("- ") or s.startswith("* "):
            s = s[2:].strip()
        buf.append(s)
    if buf:
        paras.append(" ".join(buf))

    for p in paras:
        clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", p)
        clean = re.sub(r"[`*_]", "", clean)
        clean = re.sub(r"\s+", " ", clean).strip()
        if len(clean) >= 28 and not clean.startswith("定位：") and not clean.startswith("参见"):
            return clean[:max_len] + ("…" if len(clean) > max_len else "")
    return "慢层结构节点（包含跨周期定义、传导路径与关联边界）。"


def format_expectation(e: dict) -> dict:
    etype = e.get("type", "预期")
    status = e.get("status", "活跃")
    sdate = e.get("source_date") or e.get("as_of") or ""
    holder = e.get("holder") or ""
    src = e.get("source")
    src_title = src.get("title", "") if isinstance(src, dict) else str(src or "")

    if etype == "共识与目标":
        head = " · ".join(x for x in (e.get("horizon"), e.get("scope"), e.get("metric")) if x)
        body = e.get("expected") or ""
    elif etype == "市场隐含":
        head = " · ".join(x for x in (e.get("market_venue"), e.get("metric")) if x)
        body = e.get("priced_in") or ""
    elif etype == "情景阈值":
        head = " · ".join(x for x in (e.get("horizon"), e.get("metric")) if x)
        cond, imp = e.get("condition") or "", e.get("expected_impact") or ""
        body = f"若 {cond} → {imp}" if cond and imp else (cond or imp)
    elif etype == "催化窗口":
        head = e.get("window_date") or ""
        desc, foc = e.get("event_desc") or "", e.get("key_focus") or ""
        body = f"{desc}（关注：{foc}）" if desc and foc else (desc or foc)
    else:
        head = e.get("metric") or ""
        body = str(e.get("expected") or e.get("priced_in") or e.get("condition") or e.get("event_desc") or "")

    return {
        "type": etype,
        "status": status,
        "superseded": status in ("已上修", "已下修", "superseded", "已失效", "历史失效"),
        "date": sdate,
        "head": head[:80],
        "body": body[:240] + ("…" if len(body) > 240 else ""),
        "holder": holder[:60],
        "src": src_title[:70],
    }


def load_graph_data() -> dict:
    cat = json.loads((GRAPH_ROOT / "00_start" / "catalog_index.json").read_text(encoding="utf-8"))
    group_map = {}
    for bucket in ("concepts", "mechanisms"):
        for g in cat.get(bucket, []):
            g_title = g.get("title") or g.get("code") or "其他"
            for item in g.get("items", []):
                if item.get("name"):
                    group_map[item["name"]] = g_title

    concepts = sorted((GRAPH_ROOT / "10_concepts").glob("*.md"))
    mechs = sorted((GRAPH_ROOT / "20_mechanisms").glob("*.md"))
    all_files = [(p, "concept") for p in concepts] + [(p, "mechanism") for p in mechs]
    name_to_idx = {p.stem: i for i, (p, _) in enumerate(all_files)}

    exp_map = defaultdict(list)
    for ep in sorted((GRAPH_ROOT / "50_recent" / "expectations").glob("*.jsonl")):
        for line in ep.open(encoding="utf-8"):
            if line.strip():
                try:
                    exp_map[ep.stem].append(format_expectation(json.loads(line)))
                except Exception:
                    continue

    claim_map = defaultdict(list)
    for cp in sorted((GRAPH_ROOT / "50_recent" / "claims").glob("*.jsonl")):
        for line in cp.open(encoding="utf-8"):
            if line.strip():
                try:
                    d = json.loads(line)
                    claim_map[cp.stem].append({
                        "id": d.get("claim_id", "")[:60],
                        "status": d.get("status", "博弈中"),
                        "as_of": d.get("as_of", ""),
                        "thesis": (d.get("thesis") or "")[:200],
                        "anchor": (d.get("key_anchor") or "")[:120],
                    })
                except Exception:
                    continue

    nodes = []
    edges_set = set()
    for i, (p, kind) in enumerate(all_files):
        txt = p.read_text(encoding="utf-8", errors="ignore")
        name = p.stem
        for m in LINK_RE.findall(txt):
            target = pathlib.Path(m).stem
            if target in name_to_idx and target != name:
                edges_set.add((i, name_to_idx[target]))
        exps = exp_map.get(name, [])
        claims = claim_map.get(name, [])
        nodes.append({
            "id": i,
            "name": name,
            "kind": kind,
            "group": group_map.get(name, "未分组"),
            "excerpt": extract_clean_excerpt(txt),
            "exps": exps,
            "claims": claims[:4],
            "expCount": len(exps),
            "claimCount": len(claims),
            "hasFast": len(exps) > 0,
        })

    edges = sorted(edges_set)
    deg = Counter()
    for a, b in edges:
        deg[a] += 1
        deg[b] += 1
    for n in nodes:
        n["deg"] = deg[n["id"]]

    def macro_domain(group: str, name: str) -> int:
        s = group + " " + name
        if any(k in s for k in ("人工智能", "AI", "算力", "芯片", "半导体", "GPU", "云", "模型", "OpenAI", "Anthropic", "CoreWeave", "NVIDIA", "数据中心", "软件", "网络", "量子", "戴尔", "甲骨文", "科技", "平台")):
            return 0
        if any(k in s for k in ("利率", "央行", "货币", "国债", "财政", "通胀", "就业", "工资", "美联储", "流动性", "汇率", "美元", "主权", "宏观", "景气", "预期", "金融条件")):
            return 1
        if any(k in s for k in ("铜", "金", "原油", "能源", "电力", "电网", "商品", "供应链", "贸易", "关税", "出口", "地缘", "欧洲", "地产", "房地产")):
            return 2
        return 3

    for n in nodes:
        n["dom"] = macro_domain(n["group"], n["name"])

    rng = np.random.default_rng(20261217)
    N = len(nodes)
    centers_3d = np.array([
        [-48.0,  24.0,  22.0],
        [ 48.0,  20.0, -20.0],
        [-18.0, -38.0, -36.0],
        [ 28.0, -26.0,  40.0],
    ])
    pos3 = np.zeros((N, 3), dtype=np.float64)
    for i, n in enumerate(nodes):
        pos3[i] = centers_3d[n["dom"]] + rng.normal(0, 28.0, 3)

    edges_arr = np.array(edges, dtype=np.int32)
    src_idx, dst_idx = edges_arr[:, 0], edges_arr[:, 1]

    vel3 = np.zeros_like(pos3)
    for it in range(210):
        diff = pos3[:, None, :] - pos3[None, :, :]
        dist2 = np.sum(diff * diff, axis=2) + 22.0
        inv_dist3 = 1.0 / (dist2 * np.sqrt(dist2))
        np.fill_diagonal(inv_dist3, 0.0)
        f_rep = np.sum(diff * inv_dist3[:, :, None], axis=1) * 280.0

        e_diff = pos3[dst_idx] - pos3[src_idx]
        f_att = np.zeros_like(pos3)
        np.add.at(f_att, src_idx, e_diff * 0.016)
        np.add.at(f_att, dst_idx, -e_diff * 0.016)

        f_grav = -pos3 * 0.011
        for i, n in enumerate(nodes):
            if n["deg"] >= 14:
                f_grav[i] *= 1.45

        step = 0.88 * (1.0 - it / 260.0)
        vel3 = (vel3 + (f_rep + f_att + f_grav) * 0.45) * 0.80
        disp_norm = np.linalg.norm(vel3, axis=1, keepdims=True)
        vel3 = np.where(disp_norm > 6.5, vel3 / (disp_norm + 1e-9) * 6.5, vel3)
        pos3 += vel3 * step

    pos3 -= np.mean(pos3, axis=0)
    pos3 *= 108.0 / max(np.percentile(np.linalg.norm(pos3, axis=1), 96), 1.0)

    pos2 = pos3[:, [0, 2]].copy()
    vel2 = np.zeros_like(pos2)
    for it in range(150):
        diff = pos2[:, None, :] - pos2[None, :, :]
        dist2 = np.sum(diff * diff, axis=2) + 32.0
        inv_d2 = 1.0 / dist2
        np.fill_diagonal(inv_d2, 0.0)
        f_rep = np.sum(diff * inv_d2[:, :, None], axis=1) * 36.0

        e_diff = pos2[dst_idx] - pos2[src_idx]
        f_att = np.zeros_like(pos2)
        np.add.at(f_att, src_idx, e_diff * 0.014)
        np.add.at(f_att, dst_idx, -e_diff * 0.014)

        vel2 = (vel2 + (f_rep + f_att - pos2 * 0.013) * 0.4) * 0.78
        pos2 += vel2 * (0.9 * (1.0 - it / 200.0))

    pos2 -= np.mean(pos2, axis=0)
    pos2 *= 124.0 / max(np.percentile(np.linalg.norm(pos2, axis=1), 96), 1.0)

    for i, n in enumerate(nodes):
        n["p3"] = [round(float(pos3[i, 0]), 2), round(float(pos3[i, 1]), 2), round(float(pos3[i, 2]), 2)]
        n["p2"] = [round(float(pos2[i, 0]), 2), round(float(pos2[i, 1]), 2)]

    return {
        "stats": {
            "concepts": len(concepts),
            "mechanisms": len(mechs),
            "nodes": len(nodes),
            "edges": len(edges),
            "fastNodes": sum(1 for n in nodes if n["hasFast"]),
            "totalExps": sum(n["expCount"] for n in nodes),
            "totalClaims": sum(n["claimCount"] for n in nodes),
        },
        "nodes": nodes,
        "edges": edges,
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="parchment">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>3D 交互式双层金融世界模型 v2 · 精雕对象 & 动态聚焦展开</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600&family=Noto+Sans+SC:wght@400;500;600;700&family=Noto+Serif+SC:wght@400;500;600&display=swap');

  :root, html[data-theme="parchment"] {
    --bg: #F5F4ED;
    --bg-rgb: 245, 244, 237;
    --surface: #FAF9F5;
    --surface-rgb: 250, 249, 245;
    --surface-pure: #FFFFFF;
    --surface-alt: #E8E6DC;
    --border: #E2DFD3;
    --ring: #CFCBC0;
    --text: #141413;
    --text-2: #5A5954;
    --text-3: #85847D;
    --accent: #C96442;
    --accent-rgb: 201, 100, 66;
    --g3: #1B5E63;
    --g3-rgb: 27, 94, 99;
    --g3-soft: #E8F2F1;
    --g2: #A6611A;
    --g2-soft: #FBF0E2;
    --g4: #A6333B;
    --success: #1F7349;
    --focus: #3898EC;
    /* WebGL Material Palette */
    --gl-bg: #F5F4ED;
    --gl-concept: #1B5E63;
    --gl-concept-rim: #4B9DA3;
    --gl-mech: #C96442;
    --gl-mech-ring: #A37B4E;
    --gl-fast: #D47E28;
    --gl-edge: #CEC8B8;
    --gl-arc1: #1B5E63;
    --gl-arc2: #C96442;
    --gl-pillar: #C96442;
    --gl-dust: #B8B2A2;
    --font-serif: "Noto Serif SC", Georgia, "Songti SC", serif;
    --font-sans: "Noto Sans SC", -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei UI", sans-serif;
    --font-mono: "JetBrains Mono", "Cascadia Mono", Consolas, monospace;
  }

  html[data-theme="charcoal"] {
    --bg: #141413;
    --bg-rgb: 20, 20, 19;
    --surface: #1E1D1B;
    --surface-rgb: 30, 29, 27;
    --surface-pure: #292825;
    --surface-alt: #2F2E2A;
    --border: #363530;
    --ring: #4D4B44;
    --text: #FAF9F5;
    --text-2: #C4C2B9;
    --text-3: #8D8B83;
    --accent: #E2805F;
    --accent-rgb: 226, 128, 95;
    --g3: #4BBAC2;
    --g3-rgb: 75, 186, 194;
    --g3-soft: #1B2F31;
    --g2: #E8A857;
    --g2-soft: #31271A;
    --g4: #E06B74;
    --success: #46B881;
    --gl-bg: #141413;
    --gl-concept: #44B4BC;
    --gl-concept-rim: #8AE4EA;
    --gl-mech: #E2805F;
    --gl-mech-ring: #E8B872;
    --gl-fast: #F5C062;
    --gl-edge: #383631;
    --gl-arc1: #5CE4EC;
    --gl-arc2: #E89270;
    --gl-pillar: #F5C062;
    --gl-dust: #4D4B43;
  }

  html[data-theme="swiss"] {
    --bg: #FAF9F6;
    --bg-rgb: 250, 249, 246;
    --surface: #FFFFFF;
    --surface-rgb: 255, 255, 255;
    --surface-pure: #FFFFFF;
    --surface-alt: #F0EFEA;
    --border: #E2E1DC;
    --ring: #C7C5BE;
    --text: #111213;
    --text-2: #4A4D52;
    --text-3: #7E828A;
    --accent: #C7382C;
    --accent-rgb: 199, 56, 44;
    --g3: #144D53;
    --g3-rgb: 20, 77, 83;
    --g3-soft: #EBF2F2;
    --g2: #9C5A16;
    --g2-soft: #FAF0E4;
    --g4: #B82E37;
    --success: #167347;
    --gl-bg: #FAF9F6;
    --gl-concept: #1E252C;
    --gl-concept-rim: #4D6B73;
    --gl-mech: #C7382C;
    --gl-mech-ring: #6E6A63;
    --gl-fast: #144D53;
    --gl-edge: #D7D6D0;
    --gl-arc1: #144D53;
    --gl-arc2: #C7382C;
    --gl-pillar: #144D53;
    --gl-dust: #C4C2BA;
  }

  * { box-sizing: border-box; }
  html, body {
    margin: 0;
    padding: 0;
    width: 100%;
    height: 100%;
    overflow: hidden;
    background: var(--bg);
    color: var(--text);
    font-family: var(--font-sans);
    font-size: 14px;
    -webkit-font-smoothing: antialiased;
    user-select: none;
  }

  #stage { position: fixed; inset: 0; width: 100vw; height: 100vh; cursor: grab; }
  #stage.dragging-orbit { cursor: grabbing; }
  #stage.dragging-node { cursor: move; }
  #stage.hovering-node { cursor: pointer; }

  #labelLayer { position: fixed; inset: 0; pointer-events: none; overflow: hidden; z-index: 10; }
  .node-label {
    position: absolute;
    left: 0;
    top: 0;
    padding: 3px 9px;
    border-radius: 999px;
    background: rgba(var(--surface-rgb), 0.90);
    border: 1px solid var(--border);
    color: var(--text);
    font-size: 11.5px;
    font-weight: 500;
    white-space: nowrap;
    letter-spacing: 0.02em;
    box-shadow: 0 2px 10px rgba(0, 0, 0, 0.06);
    will-change: transform;
  }
  .node-label.is-selected {
    background: var(--g3);
    color: var(--surface-pure);
    border-color: var(--g3);
    font-weight: 600;
    font-size: 13px;
    padding: 4px 12px;
    box-shadow: 0 6px 20px rgba(var(--g3-rgb), 0.35);
    z-index: 6;
  }
  .node-label.is-hop1 {
    border-color: var(--g3);
    font-weight: 600;
    z-index: 4;
  }
  .node-label.is-hop2 {
    opacity: 0.72;
    font-size: 10.5px;
    z-index: 2;
  }
  .node-label .lbl-dot {
    display: inline-block;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    margin-right: 5px;
    vertical-align: middle;
  }
  .plane-tag {
    position: absolute;
    left: 0;
    top: 0;
    padding: 4px 11px;
    border-radius: 6px;
    background: rgba(var(--surface-rgb), 0.9);
    border: 1px solid var(--border);
    font-family: var(--font-mono);
    font-size: 11px;
    letter-spacing: 0.08em;
    color: var(--text-2);
    white-space: nowrap;
  }

  #hoverTip {
    position: fixed;
    z-index: 25;
    pointer-events: none;
    display: none;
    max-width: 290px;
    padding: 11px 14px;
    border-radius: 12px;
    background: rgba(var(--surface-rgb), 0.96);
    border: 1px solid var(--ring);
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.14);
    backdrop-filter: blur(8px);
  }

  .hud-top {
    position: fixed;
    top: 16px;
    left: 18px;
    right: 18px;
    z-index: 30;
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
    pointer-events: none;
  }
  .hud-top > * { pointer-events: auto; }

  .hud-brand {
    background: rgba(var(--surface-rgb), 0.90);
    backdrop-filter: blur(10px);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 11px 16px;
    box-shadow: 0 6px 24px rgba(0, 0, 0, 0.05);
  }
  .hud-kicker {
    font-family: var(--font-mono);
    font-size: 10.5px;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--accent);
  }
  .hud-title { font-family: var(--font-serif); font-size: 17px; font-weight: 500; margin: 2px 0 3px; }
  .hud-stats { font-family: var(--font-mono); font-size: 11px; color: var(--text-3); }

  .hud-controls {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-end;
    gap: 8px;
  }
  .glass-bar {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 4px;
    border-radius: 12px;
    background: rgba(var(--surface-rgb), 0.90);
    backdrop-filter: blur(10px);
    border: 1px solid var(--border);
    box-shadow: 0 6px 24px rgba(0, 0, 0, 0.05);
  }
  .mode-btn {
    border: none;
    background: transparent;
    color: var(--text-2);
    font-family: var(--font-sans);
    font-size: 12.5px;
    font-weight: 500;
    padding: 7px 12px;
    border-radius: 8px;
    cursor: pointer;
    transition: all 0.18s ease;
    white-space: nowrap;
  }
  .mode-btn:hover { color: var(--text); background: var(--surface-alt); }
  .mode-btn.active { background: var(--g3); color: var(--surface-pure); }
  .mode-btn:focus-visible { outline: 2px solid var(--focus); outline-offset: 1px; }

  .search-wrap {
    position: relative;
    display: inline-flex;
    align-items: center;
    padding: 0 10px;
    height: 36px;
    border-radius: 10px;
    background: rgba(var(--surface-rgb), 0.92);
    border: 1px solid var(--border);
    backdrop-filter: blur(10px);
  }
  .search-input {
    width: 168px;
    border: none;
    background: transparent;
    color: var(--text);
    font-family: var(--font-sans);
    font-size: 12.5px;
    outline: none;
  }
  .search-dropdown {
    position: absolute;
    top: calc(100% + 6px);
    left: 0;
    width: 265px;
    max-height: 260px;
    overflow-y: auto;
    background: var(--surface);
    border: 1px solid var(--ring);
    border-radius: 12px;
    padding: 6px;
    box-shadow: 0 16px 36px rgba(0, 0, 0, 0.16);
    display: none;
  }
  .search-dropdown.open { display: block; }
  .sd-item {
    width: 100%;
    border: none;
    background: transparent;
    color: var(--text);
    text-align: left;
    padding: 7px 10px;
    border-radius: 8px;
    font-size: 12.5px;
    display: flex;
    justify-content: space-between;
    cursor: pointer;
  }
  .sd-item:hover { background: var(--surface-alt); }

  /* 聚焦状态顶部提示胶囊（点完一键返回全星系） */
  .focus-banner {
    position: fixed;
    top: 82px;
    left: 50%;
    transform: translateX(-50%) translateY(-16px);
    z-index: 32;
    display: inline-flex;
    align-items: center;
    gap: 12px;
    padding: 7px 14px 7px 16px;
    border-radius: 999px;
    background: rgba(var(--surface-rgb), 0.95);
    border: 1px solid var(--g3);
    box-shadow: 0 10px 28px rgba(0, 0, 0, 0.12);
    backdrop-filter: blur(10px);
    opacity: 0;
    pointer-events: none;
    transition: opacity 0.25s ease, transform 0.25s cubic-bezier(0.16, 1, 0.3, 1);
  }
  .focus-banner.visible {
    opacity: 1;
    pointer-events: auto;
    transform: translateX(-50%) translateY(0);
  }

  .hud-bottom {
    position: fixed;
    left: 18px;
    bottom: 16px;
    z-index: 30;
    display: flex;
    flex-direction: column;
    gap: 8px;
    max-width: calc(100vw - 420px);
  }
  .bookmark-row { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
  .bm-chip {
    border: 1px solid var(--border);
    background: rgba(var(--surface-rgb), 0.90);
    backdrop-filter: blur(8px);
    color: var(--text-2);
    font-family: var(--font-sans);
    font-size: 12px;
    padding: 5px 12px;
    border-radius: 999px;
    cursor: pointer;
    transition: all 0.18s;
  }
  .bm-chip:hover { border-color: var(--accent); color: var(--text); }
  .hint-strip {
    display: inline-flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 13px;
    padding: 7px 14px;
    border-radius: 10px;
    background: rgba(var(--surface-rgb), 0.85);
    border: 1px solid var(--border);
    font-family: var(--font-mono);
    font-size: 11px;
    color: var(--text-3);
    backdrop-filter: blur(8px);
    width: fit-content;
  }
  .legend-orb {
    display: inline-block;
    width: 10px;
    height: 10px;
    border-radius: 50%;
    margin-right: 5px;
    vertical-align: middle;
    box-shadow: inset -2px -2px 3px rgba(0, 0, 0, 0.28), inset 2px 2px 3px rgba(255, 255, 255, 0.45);
  }
  .legend-gyro {
    display: inline-block;
    width: 11px;
    height: 11px;
    border-radius: 50%;
    border: 1.5px solid var(--gl-mech-ring);
    margin-right: 5px;
    vertical-align: middle;
    position: relative;
  }
  .legend-gyro::after {
    content: "";
    position: absolute;
    inset: 2px;
    background: var(--gl-mech);
    transform: rotate(45deg);
  }

  .dossier {
    position: fixed;
    top: 78px;
    right: 18px;
    bottom: 16px;
    width: 382px;
    max-width: calc(100vw - 36px);
    background: rgba(var(--surface-rgb), 0.94);
    backdrop-filter: blur(12px);
    border: 1px solid var(--border);
    border-radius: 16px;
    box-shadow: 0 18px 44px rgba(0, 0, 0, 0.12);
    z-index: 35;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    transform: translateX(420px);
    transition: transform 0.28s cubic-bezier(0.16, 1, 0.3, 1);
    user-select: text;
  }
  .dossier.open { transform: translateX(0); }
  .dossier-head { padding: 16px 18px 12px; border-bottom: 1px solid var(--border); }
  .dossier-body { padding: 14px 18px 20px; overflow-y: auto; flex: 1; }
  .d-tag {
    display: inline-block;
    font-family: var(--font-mono);
    font-size: 11px;
    padding: 2px 8px;
    border-radius: 999px;
    background: var(--g3-soft);
    color: var(--g3);
    font-weight: 500;
  }
  .d-tag.mech { background: var(--g2-soft); color: var(--g2); }
  .d-sec-title {
    font-family: var(--font-mono);
    font-size: 11px;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--text-3);
    margin: 14px 0 8px;
    display: flex;
    justify-content: space-between;
  }
  .exp-item {
    background: var(--bg);
    border: 1px solid var(--border);
    border-left: 3px solid var(--g3);
    border-radius: 8px;
    padding: 10px 12px;
    margin-bottom: 8px;
    font-size: 12.5px;
    line-height: 1.65;
  }
  .exp-item.superseded { border-left-color: var(--ring); opacity: 0.65; text-decoration: line-through; }
  .nbr-chip {
    display: inline-flex;
    align-items: center;
    padding: 4px 10px;
    margin: 3px 4px 0 0;
    border-radius: 999px;
    border: 1px solid var(--border);
    background: var(--bg);
    color: var(--text-2);
    font-size: 11.5px;
    cursor: pointer;
    transition: all 0.15s;
  }
  .nbr-chip:hover { border-color: var(--g3); color: var(--g3); background: var(--g3-soft); }
</style>
</head>
<body>

<div id="stage"></div>
<div id="labelLayer"></div>
<div id="hoverTip"></div>

<!-- 聚焦动态清场提示条 -->
<div class="focus-banner" id="focusBanner">
  <span id="focusBannerText" style="font-size:12.5px; font-weight:500;"></span>
  <button class="mode-btn" style="padding:4px 10px; background:var(--surface-alt);" onclick="clearSelection()">返回全景星系 (ESC)</button>
</div>

<div class="hud-top">
  <div class="hud-brand">
    <div class="hud-kicker">3D Sculpted World Model · v2 Dynamic Bloom</div>
    <div class="hud-title">双层自演化金融知识图谱</div>
    <div class="hud-stats">305 真实节点 · 1,032 因果边 · 点击任意节点自动清场展开 1–2 跳弧线星座</div>
  </div>

  <div class="hud-controls">
    <div class="glass-bar" role="group" aria-label="3D 空间形态">
      <button class="mode-btn active" data-mode="constellation" onclick="setViewMode('constellation')">3D 因果星系</button>
      <button class="mode-btn" data-mode="duallayer" onclick="setViewMode('duallayer')">双层记忆分层</button>
    </div>

    <div class="glass-bar" role="group" aria-label="皮肤切换">
      <button class="mode-btn active" data-skin="parchment" onclick="setSkin('parchment')">羊皮纸</button>
      <button class="mode-btn" data-skin="charcoal" onclick="setSkin('charcoal')">暖近黑</button>
      <button class="mode-btn" data-skin="swiss" onclick="setSkin('swiss')">瑞士白</button>
    </div>

    <div class="search-wrap">
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" style="color:var(--text-3); margin-right:6px;">
        <circle cx="11" cy="11" r="7"></circle><path d="M20 20l-3.5-3.5"></path>
      </svg>
      <input class="search-input" id="searchInput" type="text" placeholder="搜索 305 个真实节点..." autocomplete="off" />
      <div class="search-dropdown" id="searchDrop"></div>
    </div>

    <div class="glass-bar">
      <button class="mode-btn" id="autoRotBtn" onclick="toggleAutoRotate()">微旋: 开</button>
      <button class="mode-btn" onclick="resetAll()">全景复位</button>
    </div>
  </div>
</div>

<div class="hud-bottom">
  <div class="bookmark-row">
    <span style="font-family:var(--font-mono); font-size:11px; color:var(--text-3); margin-right:2px;">点击立即清场聚焦:</span>
    <button class="bm-chip" onclick="focusByName('OpenAI')">OpenAI 信用链</button>
    <button class="bm-chip" onclick="focusByName('CoreWeave')">CoreWeave</button>
    <button class="bm-chip" onclick="focusByName('软银')">软银 (5Y CDS)</button>
    <button class="bm-chip" onclick="focusByName('美国国债')">美国国债枢纽</button>
    <button class="bm-chip" onclick="focusByName('铜冶炼加工费')">铜冶炼加工费</button>
    <button class="bm-chip" onclick="focusByName('GPU与AI加速器')">GPU与AI加速器</button>
  </div>
  <div class="hint-strip">
    <span><span class="legend-orb" style="background:var(--gl-concept);"></span>概念琉璃珠 (213)</span>
    <span><span class="legend-gyro"></span>机制天文仪 (92)</span>
    <span><span class="legend-orb" style="background:var(--gl-fast);"></span>绕轨预期卫星 (65)</span>
    <span>· 点击节点 = <strong>动态散开清场 + 弧线流光展开</strong> · 拖拽节点 = 实时弹性拉扯</span>
  </div>
</div>

<aside class="dossier" id="dossier">
  <div class="dossier-head">
    <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
      <div id="dMetaTags"></div>
      <button class="mode-btn" style="padding:4px 9px; border:1px solid var(--border);" onclick="clearSelection()">关闭</button>
    </div>
    <h2 id="dTitle" style="font-family:var(--font-serif); font-size:20px; font-weight:500; margin:8px 0 2px;"></h2>
    <div id="dSub" style="font-family:var(--font-mono); font-size:11px; color:var(--text-3);"></div>
  </div>
  <div class="dossier-body" id="dBody"></div>
</aside>

<script src="../vendor/three.min.js"></script>
<script>
const GRAPH = __GRAPH_JSON__;

/* ============================================================================
   Sculpted 3D World Model v2 — Dynamic Spatial Focus Bloom + Curved Causal Arcs
   ============================================================================ */
const stage = document.getElementById('stage');
const labelLayer = document.getElementById('labelLayer');
const hoverTip = document.getElementById('hoverTip');
const focusBanner = document.getElementById('focusBanner');
const focusBannerText = document.getElementById('focusBannerText');

const N = GRAPH.nodes.length;
const E = GRAPH.edges.length;

const adj = Array.from({ length: N }, () => new Set());
GRAPH.edges.forEach(([a, b]) => { adj[a].add(b); adj[b].add(a); });

function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

// Procedural soft radial glow texture (for refined optical halo & starlight pulses)
function makeGlowTexture(innerAlpha = 0.85) {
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
const glowTex = makeGlowTexture(0.9);
const pulseTex = makeGlowTexture(1.0);

// Scene, Camera, Renderer
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(45, window.innerWidth / window.innerHeight, 1, 1600);
const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.06;
stage.appendChild(renderer.domElement);

// Sculpted 3-Point Studio Lighting (Key Warm + Rim Cool Teal + Soft Ambient Bounce)
const hemiLight = new THREE.HemisphereLight(0xfffcf5, 0x7c766c, 0.92);
scene.add(hemiLight);
const keyLight = new THREE.DirectionalLight(0xfff6ea, 1.05);
keyLight.position.set(160, 220, 180);
scene.add(keyLight);
const rimLight = new THREE.DirectionalLight(0x9be2e8, 0.52);
rimLight.position.set(-180, 90, -160);
scene.add(rimLight);
const bounceLight = new THREE.DirectionalLight(0xf3cbb0, 0.34);
bounceLight.position.set(60, -180, -80);
scene.add(bounceLight);

// Subtle ambient floating stardust for atmospheric 3D depth
const dustCount = 260;
const dustArr = new Float32Array(dustCount * 3);
for (let i = 0; i < dustCount; i++) {
  const r = 130 + Math.random() * 210;
  const th = Math.random() * Math.PI * 2;
  const ph = Math.acos(2 * Math.random() - 1);
  dustArr[i*3]   = r * Math.sin(ph) * Math.cos(th);
  dustArr[i*3+1] = r * Math.cos(ph);
  dustArr[i*3+2] = r * Math.sin(ph) * Math.sin(th);
}
const dustGeo = new THREE.BufferGeometry();
dustGeo.setAttribute('position', new THREE.BufferAttribute(dustArr, 3));
const dustMat = new THREE.PointsMaterial({ color: 0xb8b2a2, size: 1.8, transparent: true, opacity: 0.38 });
const dustCloud = new THREE.Points(dustGeo, dustMat);
scene.add(dustCloud);

// Dual-Layer reference planes (translucent circular radar rings + subtle grid)
const slowGrid = new THREE.GridHelper(270, 22, 0x999999, 0xcccccc);
slowGrid.position.y = -48;
slowGrid.material.transparent = true;
slowGrid.material.opacity = 0;
scene.add(slowGrid);

const fastGrid = new THREE.GridHelper(270, 22, 0xc96442, 0xd8cfc0);
fastGrid.position.y = 48;
fastGrid.material.transparent = true;
fastGrid.material.opacity = 0;
scene.add(fastGrid);

// Shared Sculpted Geometries (High-craft, lightweight draw calls)
const conceptOrbGeo = new THREE.SphereGeometry(1, 28, 22);
const innerCoreGeo = new THREE.SphereGeometry(0.56, 16, 12);
const thinRingGeo = new THREE.TorusGeometry(1.48, 0.048, 12, 44);
const mechRingOuterGeo = new THREE.TorusGeometry(1.36, 0.062, 12, 40);
const mechRingInnerGeo = new THREE.TorusGeometry(1.02, 0.048, 10, 32);
const mechCrystalGeo = new THREE.OctahedronGeometry(0.68, 0);
const satDotGeo = new THREE.SphereGeometry(0.22, 10, 8);
const fastDiscGeo = new THREE.CylinderGeometry(1.35, 1.35, 0.28, 28);

// Build 305 Sculpted Node Groups + Invisible Hit Proxies (for butter-smooth Raycasting)
const nodeGroups = [];
const hitProxies = [];
const conceptCores = [];
const conceptAuras = [];
const mechAstrolabes = [];
const fastOrbits = [];
const fastTwinGroups = [];
const fastNodeIndices = [];

const curPos = GRAPH.nodes.map(n => new THREE.Vector3(n.p3[0], n.p3[1], n.p3[2]));
const targetPos = GRAPH.nodes.map(n => new THREE.Vector3(n.p3[0], n.p3[1], n.p3[2]));
const curScale = GRAPH.nodes.map(() => 1.0);
const targetScale = GRAPH.nodes.map(() => 1.0);
const dragVel = GRAPH.nodes.map(() => new THREE.Vector3());
const breathPhase = GRAPH.nodes.map((_, i) => (i * 1.6180339) % (Math.PI * 2));

const hitGeo = new THREE.SphereGeometry(1.65, 10, 8);
const hitMat = new THREE.MeshBasicMaterial({ visible: false });

GRAPH.nodes.forEach((n, i) => {
  const isMech = n.kind === 'mechanism';
  const baseRadius = Math.min(4.2, 1.45 + Math.sqrt(n.deg) * 0.36 + (n.hasFast ? 0.5 : 0));

  const group = new THREE.Group();
  group.position.copy(curPos[i]);
  group.scale.setScalar(baseRadius);
  group.userData = { nodeIndex: i, baseRadius };

  // Invisible slightly larger raycast proxy for effortless click/drag
  const proxy = new THREE.Mesh(hitGeo, hitMat);
  proxy.userData = { nodeIndex: i };
  group.add(proxy);
  hitProxies.push(proxy);

  if (!isMech) {
    // ① Sculpted Concept Ceramic/Glass Orb + Soft Luminous Halo + Subtle Hub Meridian
    const orbMat = new THREE.MeshPhysicalMaterial({
      color: 0x1b5e63,
      roughness: 0.24,
      metalness: 0.08,
      clearcoat: 0.65,
      clearcoatRoughness: 0.2,
      transparent: true,
      opacity: 0.96,
    });
    const orb = new THREE.Mesh(conceptOrbGeo, orbMat);
    group.add(orb);
    conceptCores.push({ mat: orbMat, nodeIndex: i });

    // Subtle soft aura halo sprite on hubs or fast-layer nodes
    if (n.deg >= 7 || n.hasFast) {
      const spMat = new THREE.SpriteMaterial({
        map: glowTex,
        color: 0x4b9da3,
        transparent: true,
        opacity: n.hasFast ? 0.42 : 0.26,
        depthWrite: false,
      });
      const aura = new THREE.Sprite(spMat);
      aura.scale.setScalar(3.4);
      group.add(aura);
      conceptAuras.push({ sprite: aura, mat: spMat, nodeIndex: i, baseOp: spMat.opacity });
    }

    // Delicate tilted satin meridian ring for major hubs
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
      mechAstrolabes.push({ outer: mRing, inner: null, coreMat: mMat, ringMat: mMat, nodeIndex: i, isHubRing: true });
    }
  } else {
    // ② Sculpted Mechanism Miniature Gyroscopic Astrolabe (Inner Jewel + Dual Fine Counter-Rotating Rings)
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
    mechAstrolabes.push({ outer: outerRing, inner: innerRing, crystal, coreMat, ringMat, nodeIndex: i, isHubRing: false });
  }

  // ③ Fast-Layer Belief Orbit: delicate ring + orbiting luminous belief-satellites
  if (n.hasFast) {
    fastNodeIndices.push(i);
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
    fastOrbits.push({ pivot: orbitPivot, trackMat, satMat, speed: 0.011 + (i % 4) * 0.003, nodeIndex: i });

    // Dual-Layer Upper Plane Sculpted Fast-Layer Lens Disk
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
    hitProxies.push(fProxy);

    const fScale = Math.min(2.6, 1.15 + Math.sqrt(n.expCount) * 0.36);
    twinGroup.scale.setScalar(fScale);
    twinGroup.visible = false;
    scene.add(twinGroup);
    fastTwinGroups.push({ group: twinGroup, mat: discMat, nodeIndex: i });
  }

  scene.add(group);
  nodeGroups.push(group);
});

// Dual-Layer Vertical Projection Pillars
const pillarPosArr = new Float32Array(fastNodeIndices.length * 6);
const pillarGeo = new THREE.BufferGeometry();
pillarGeo.setAttribute('position', new THREE.BufferAttribute(pillarPosArr, 3));
const pillarMat = new THREE.LineBasicMaterial({ color: 0xc96442, transparent: true, opacity: 0 });
const pillarLines = new THREE.LineSegments(pillarGeo, pillarMat);
pillarLines.visible = false;
scene.add(pillarLines);

// Background Graph Edges (fade almost completely away on Focus Bloom!)
const baseEdgePos = new Float32Array(E * 6);
const baseEdgeGeo = new THREE.BufferGeometry();
baseEdgeGeo.setAttribute('position', new THREE.BufferAttribute(baseEdgePos, 3));
const baseEdgeMat = new THREE.LineBasicMaterial({ color: 0xcec8b8, transparent: true, opacity: 0.26 });
const baseEdgesMesh = new THREE.LineSegments(baseEdgeGeo, baseEdgeMat);
scene.add(baseEdgesMesh);

// Sculpted Curved 3D Bezier Arcs for Focus Mode (1-hop & 2-hop!)
const ARC_SEGS = 20;
const MAX_ARC1 = 80;
const MAX_ARC2 = 160;
const arc1Arr = new Float32Array(MAX_ARC1 * ARC_SEGS * 6);
const arc1Geo = new THREE.BufferGeometry();
arc1Geo.setAttribute('position', new THREE.BufferAttribute(arc1Arr, 3));
arc1Geo.setDrawRange(0, 0);
const arc1Mat = new THREE.LineBasicMaterial({ color: 0x1b5e63, transparent: true, opacity: 0.92 });
const arc1Mesh = new THREE.LineSegments(arc1Geo, arc1Mat);
scene.add(arc1Mesh);

const arc2Arr = new Float32Array(MAX_ARC2 * ARC_SEGS * 6);
const arc2Geo = new THREE.BufferGeometry();
arc2Geo.setAttribute('position', new THREE.BufferAttribute(arc2Arr, 3));
arc2Geo.setDrawRange(0, 0);
const arc2Mat = new THREE.LineBasicMaterial({ color: 0xc96442, transparent: true, opacity: 0.44 });
const arc2Mesh = new THREE.LineSegments(arc2Geo, arc2Mat);
scene.add(arc2Mesh);

// Luminous Flowing Signal Pulses travelling along Curved 1-hop Bezier Arcs!
const MAX_PULSES = 120;
const pulsePosArr = new Float32Array(MAX_PULSES * 3);
const pulseGeo = new THREE.BufferGeometry();
pulseGeo.setAttribute('position', new THREE.BufferAttribute(pulsePosArr, 3));
const pulseMat = new THREE.PointsMaterial({
  map: pulseTex,
  color: 0xc96442,
  size: 7.5,
  transparent: true,
  opacity: 0.95,
  depthWrite: false,
});
const pulsePoints = new THREE.Points(pulseGeo, pulseMat);
pulsePoints.visible = false;
scene.add(pulsePoints);

/* ============================================================================
   Dynamic Spatial State: Overview vs Focus Bloom (Clear Stage!)
   ============================================================================ */
let viewMode = 'constellation'; // 'constellation' | 'duallayer'
let selectedIdx = -1;
let hop1List = [];
let hop2List = [];
let hop1Set = new Set();
let hop2Set = new Set();
let focusArc1Pairs = [];
let focusArc2Pairs = [];
let autoRotate = true;

const camTarget = new THREE.Vector3(0, 0, 0);
const desiredTarget = new THREE.Vector3(0, 0, 0);
let sph = { theta: 0.55, phi: 1.24, radius: 260 };
let desiredSph = { theta: 0.55, phi: 1.24, radius: 260 };

const topHubIndices = [...GRAPH.nodes]
  .sort((a, b) => (b.deg + (b.hasFast ? 6 : 0)) - (a.deg + (a.hasFast ? 6 : 0)))
  .slice(0, 14)
  .map(n => n.id);

const labelPool = [];
for (let i = 0; i < 42; i++) {
  const el = document.createElement('div');
  el.className = 'node-label';
  el.style.display = 'none';
  labelLayer.appendChild(el);
  labelPool.push(el);
}
const slowPlaneLabel = document.createElement('div');
slowPlaneLabel.className = 'plane-tag';
slowPlaneLabel.textContent = 'SLOW LAYER · 305 慢层结构因果底座';
slowPlaneLabel.style.display = 'none';
labelLayer.appendChild(slowPlaneLabel);

const fastPlaneLabel = document.createElement('div');
fastPlaneLabel.className = 'plane-tag';
fastPlaneLabel.textContent = 'FAST LAYER · 65 节点 / 185 条非日历预期';
fastPlaneLabel.style.display = 'none';
labelLayer.appendChild(fastPlaneLabel);

function applyThemeToWebGL() {
  const bgCol = new THREE.Color(cssVar('--gl-bg'));
  scene.background = bgCol;
  scene.fog = new THREE.FogExp2(bgCol, 0.00125);

  const cConcept = new THREE.Color(cssVar('--gl-concept'));
  const cRim = new THREE.Color(cssVar('--gl-concept-rim'));
  const cMech = new THREE.Color(cssVar('--gl-mech'));
  const cMechRing = new THREE.Color(cssVar('--gl-mech-ring'));
  const cFast = new THREE.Color(cssVar('--gl-fast'));
  const cEdge = new THREE.Color(cssVar('--gl-edge'));
  const cArc1 = new THREE.Color(cssVar('--gl-arc1'));
  const cArc2 = new THREE.Color(cssVar('--gl-arc2'));
  const cPillar = new THREE.Color(cssVar('--gl-pillar'));
  const cDust = new THREE.Color(cssVar('--gl-dust'));
  const isDark = document.documentElement.dataset.theme === 'charcoal';

  conceptCores.forEach(o => {
    o.mat.color.copy(cConcept);
    o.mat.emissive.copy(isDark ? cConcept : new THREE.Color(0x000000));
    o.mat.emissiveIntensity = isDark ? 0.34 : 0.04;
  });
  conceptAuras.forEach(o => {
    o.mat.color.copy(GRAPH.nodes[o.nodeIndex].hasFast ? cFast : cRim);
  });
  mechAstrolabes.forEach(o => {
    if (o.isHubRing) {
      o.ringMat.color.copy(cRim);
    } else {
      o.coreMat.color.copy(cMech);
      o.coreMat.emissive.copy(isDark ? cMech : new THREE.Color(0x000000));
      o.coreMat.emissiveIntensity = isDark ? 0.38 : 0.05;
      o.ringMat.color.copy(cMechRing);
    }
  });
  fastOrbits.forEach(o => {
    o.trackMat.color.copy(cFast);
    o.satMat.color.copy(cFast);
  });
  fastTwinGroups.forEach(o => {
    o.mat.color.copy(cFast);
    o.mat.emissive.copy(cFast);
    o.mat.emissiveIntensity = isDark ? 0.5 : 0.16;
  });
  baseEdgeMat.color.copy(cEdge);
  arc1Mat.color.copy(cArc1);
  arc2Mat.color.copy(cArc2);
  pillarMat.color.copy(cPillar);
  pulseMat.color.copy(cArc2);
  dustMat.color.copy(cDust);
  updateMaterialOpacity();
}

function setSkin(skin) {
  document.documentElement.dataset.theme = skin;
  document.querySelectorAll('[data-skin]').forEach(b => b.classList.toggle('active', b.dataset.skin === skin));
  applyThemeToWebGL();
}

/**
 * Dynamic Spatial Layout Solver:
 * - Unselected: full 3D Constellation or Dual-Layer Planes
 * - Selected (Focus Bloom!):
 *   1) Selected node takes clean center stage (0, 0, 0)
 *   2) 1-hop neighbors bloom into an uncluttered, generously spaced 3D amphitheater ring
 *   3) Top 2-hop neighbors form a delicate outer ring aligned behind their parent 1-hop bridge
 *   4) ALL unrelated background nodes smoothly scatter outward (push-away radius 215–310) & fade to 5% stardust!
 */
function recomputeLayoutTargets() {
  if (selectedIdx < 0) {
    for (let i = 0; i < N; i++) {
      if (viewMode === 'duallayer') {
        targetPos[i].set(GRAPH.nodes[i].p2[0], -48, GRAPH.nodes[i].p2[1]);
      } else {
        const p = GRAPH.nodes[i].p3;
        targetPos[i].set(p[0], p[1], p[2]);
      }
      targetScale[i] = 1.0;
    }
    return;
  }

  // FOCUS BLOOM MODE — Crystal-clear uncluttered stage!
  const yBase = viewMode === 'duallayer' ? -48 : 0;
  targetPos[selectedIdx].set(0, yBase, 0);
  targetScale[selectedIdx] = 1.55;

  // Arrange 1-hop neighbors on clean golden-angle spaced 3D shell (r = 56) so ZERO overlap!
  const h1Count = hop1List.length;
  const h1Angles = new Map();
  hop1List.forEach((ni, idx) => {
    const ang = (idx / Math.max(1, h1Count)) * Math.PI * 2 + 0.25;
    h1Angles.set(ni, ang);
    // Gentle 3D elevation wave in constellation mode, flat plane in duallayer mode
    const elev = viewMode === 'duallayer' ? 0 : Math.sin(idx * 2.15) * 20;
    const rad = h1Count > 14 ? 64 + (idx % 2) * 14 : 54;
    targetPos[ni].set(Math.cos(ang) * rad, yBase + elev, Math.sin(ang) * rad);
    targetScale[ni] = 1.24;
  });

  // Arrange visible 2-hop neighbors neatly behind their connecting 1-hop bridge (r = 104–118)
  const h2Count = hop2List.length;
  hop2List.forEach((ni, idx) => {
    // Find average angle of its 1-hop parents so curved arcs never crisscross!
    let sx = 0, sz = 0, cnt = 0;
    adj[ni].forEach(p => {
      if (h1Angles.has(p)) {
        const a = h1Angles.get(p);
        sx += Math.cos(a); sz += Math.sin(a); cnt++;
      }
    });
    const baseAng = cnt ? Math.atan2(sz, sx) : (idx / Math.max(1, h2Count)) * Math.PI * 2;
    const spread = ((idx % 5) - 2) * 0.14;
    const ang = baseAng + spread;
    const elev = viewMode === 'duallayer' ? 0 : Math.cos(idx * 1.7) * 32;
    const rad = 106 + (idx % 3) * 10;
    targetPos[ni].set(Math.cos(ang) * rad, yBase + elev, Math.sin(ang) * rad);
    targetScale[ni] = 0.86;
  });

  // Push ALL unrelated background nodes far outward into serene distant stardust!
  for (let i = 0; i < N; i++) {
    if (i === selectedIdx || hop1Set.has(i) || hop2Set.has(i)) continue;
    const p = GRAPH.nodes[i].p3;
    const v = new THREE.Vector3(p[0], p[1], p[2]);
    if (v.lengthSq() < 1) v.set(1, 0.5, 0.5);
    v.normalize().multiplyScalar(225 + (i % 7) * 14);
    if (viewMode === 'duallayer') v.y = -48;
    targetPos[i].copy(v);
    targetScale[i] = 0.42;
  }
}

function updateMaterialOpacity() {
  const focusing = selectedIdx >= 0;
  function alphaFor(ni) {
    if (!focusing) return 0.95;
    if (ni === selectedIdx) return 1.0;
    if (hop1Set.has(ni)) return 0.98;
    if (hop2Set.has(ni)) return 0.55;
    return 0.06;
  }

  conceptCores.forEach(o => { o.mat.opacity = alphaFor(o.nodeIndex); });
  conceptAuras.forEach(o => {
    const a = alphaFor(o.nodeIndex);
    o.mat.opacity = o.nodeIndex === selectedIdx ? 0.82 : (a > 0.5 ? o.baseOp : 0.02);
  });
  mechAstrolabes.forEach(o => {
    const a = alphaFor(o.nodeIndex);
    o.coreMat.opacity = a;
    o.ringMat.opacity = a * 0.9;
  });
  fastOrbits.forEach(o => {
    const a = alphaFor(o.nodeIndex);
    o.trackMat.opacity = a * 0.52;
    o.satMat.opacity = a;
  });

  baseEdgeMat.opacity = focusing ? 0.014 : 0.25;
  pulsePoints.visible = focusArc1Pairs.length > 0;
}

function selectNode(idx) {
  selectedIdx = idx;
  hop1Set.clear();
  hop2Set.clear();
  focusArc1Pairs = [];
  focusArc2Pairs = [];

  // Rank 1-hop by degree + fast-layer presence
  hop1List = Array.from(adj[idx]).sort((a, b) =>
    (GRAPH.nodes[b].deg + (GRAPH.nodes[b].hasFast ? 8 : 0)) - (GRAPH.nodes[a].deg + (GRAPH.nodes[a].hasFast ? 8 : 0))
  );
  hop1List.forEach(n1 => hop1Set.add(n1));

  // Cap visible 2-hop bloom to top 24 highest-signal secondary nodes so stage stays ultra-clean
  const h2Cand = new Map();
  hop1List.forEach(n1 => {
    adj[n1].forEach(n2 => {
      if (n2 !== idx && !hop1Set.has(n2)) {
        h2Cand.set(n2, (h2Cand.get(n2) || 0) + 1);
      }
    });
  });
  hop2List = Array.from(h2Cand.keys())
    .sort((a, b) => (h2Cand.get(b) * 6 + GRAPH.nodes[b].deg + (GRAPH.nodes[b].hasFast ? 6 : 0)) - (h2Cand.get(a) * 6 + GRAPH.nodes[a].deg + (GRAPH.nodes[a].hasFast ? 6 : 0)))
    .slice(0, 24);
  hop2List.forEach(n2 => hop2Set.add(n2));

  // Build clean 1-hop & 2-hop curved arc pairs
  hop1List.slice(0, MAX_ARC1).forEach(n1 => focusArc1Pairs.push([idx, n1]));
  for (const n2 of hop2List) {
    // Connect each 2-hop node to its strongest 1-hop bridge (up to 2 bridges) to avoid spaghetti!
    let linked = 0;
    for (const n1 of hop1List) {
      if (adj[n1].has(n2) && focusArc2Pairs.length < MAX_ARC2) {
        focusArc2Pairs.push([n1, n2]);
        linked++;
        if (linked >= 2) break;
      }
    }
  }

  recomputeLayoutTargets();
  updateMaterialOpacity();

  // Gently frame the newly bloomed stage slightly left of the dossier drawer
  autoRotate = false;
  updateAutoRotBtn();
  const yCenter = viewMode === 'duallayer' ? -10 : 0;
  desiredTarget.set(16, yCenter, 0);
  desiredSph.phi = viewMode === 'duallayer' ? 1.10 : 1.18;
  desiredSph.radius = hop1List.length > 14 ? 205 : 172;

  focusBannerText.textContent = `聚焦展开：${GRAPH.nodes[idx].name}（1 跳 ${hop1List.length} 节点 · 2 跳精选 ${hop2List.length} 节点 · 无关背景已自动散开）`;
  focusBanner.classList.add('visible');
  openDossier(GRAPH.nodes[idx]);
}

function clearSelection() {
  selectedIdx = -1;
  hop1List = []; hop2List = [];
  hop1Set.clear(); hop2Set.clear();
  focusArc1Pairs = []; focusArc2Pairs = [];
  focusBanner.classList.remove('visible');
  document.getElementById('dossier').classList.remove('open');
  recomputeLayoutTargets();
  updateMaterialOpacity();
  desiredTarget.set(0, 0, 0);
  desiredSph.radius = viewMode === 'duallayer' ? 285 : 260;
}

function setViewMode(mode) {
  viewMode = mode;
  document.querySelectorAll('[data-mode]').forEach(b => b.classList.toggle('active', b.dataset.mode === mode));
  recomputeLayoutTargets();
  if (selectedIdx < 0) {
    desiredTarget.set(0, 0, 0);
    desiredSph.phi = mode === 'duallayer' ? 1.12 : 1.24;
    desiredSph.radius = mode === 'duallayer' ? 285 : 260;
  } else {
    desiredTarget.set(16, mode === 'duallayer' ? -10 : 0, 0);
  }
}

function resetAll() {
  clearSelection();
  desiredSph = { theta: 0.55, phi: viewMode === 'duallayer' ? 1.12 : 1.24, radius: viewMode === 'duallayer' ? 285 : 260 };
  autoRotate = true;
  updateAutoRotBtn();
}

function focusByName(name) {
  const idx = GRAPH.nodes.findIndex(n => n.name === name);
  if (idx >= 0) selectNode(idx);
}

function openDossier(node) {
  document.getElementById('dTitle').textContent = node.name;
  document.getElementById('dMetaTags').innerHTML = `
    <span class="d-tag ${node.kind === 'mechanism' ? 'mech' : ''}">${node.kind === 'mechanism' ? '慢层传导机制 · 天文仪' : '慢层概念节点 · 琉璃珠'}</span>
    ${node.hasFast ? `<span class="d-tag" style="margin-left:5px; background:var(--g2-soft); color:var(--g2);">快层 ${node.expCount} 条预期</span>` : ''}
  `;
  document.getElementById('dSub').textContent = `领域：${node.group} · 1 跳关联 ${hop1List.length} · 2 跳精选 ${hop2List.length}`;

  const expHtml = node.exps.length
    ? node.exps.map(e => `
        <div class="exp-item ${e.superseded ? 'superseded' : ''}">
          <div style="display:flex; justify-content:space-between; font-family:var(--font-mono); font-size:10.5px; color:var(--text-3); margin-bottom:4px;">
            <span>${e.type} · ${e.status}</span><span>${e.date}</span>
          </div>
          ${e.head ? `<div style="font-weight:600; margin-bottom:3px;">${e.head}</div>` : ''}
          <div>${e.body}</div>
          ${e.holder ? `<div style="font-size:11px; color:var(--text-3); margin-top:4px;">归属：${e.holder}</div>` : ''}
        </div>
      `).join('')
    : `<div style="font-size:12.5px; color:var(--text-3); padding:6px 0;">当前节点以慢层稳定结构为主，尚未挂载非日历预期卡。</div>`;

  const claimsHtml = node.claims.length
    ? node.claims.map(c => `
        <div class="exp-item" style="border-left-color:var(--accent);">
          <div style="display:flex; justify-content:space-between; font-family:var(--font-mono); font-size:10.5px; color:var(--text-3); margin-bottom:3px;">
            <span>${c.status}</span><span>${c.as_of}</span>
          </div>
          <div style="font-weight:600; margin-bottom:3px;">${c.id}</div>
          <div>${c.thesis}</div>
        </div>
      `).join('')
    : '';

  document.getElementById('dBody').innerHTML = `
    <div class="d-sec-title"><span>慢层结构机理 (Slow Layer)</span><span>${node.group}</span></div>
    <p style="margin:0; font-size:13px; line-height:1.75; color:var(--text-2);">${node.excerpt}</p>

    <div class="d-sec-title"><span>快层非日历预期 (Expectations)</span><span>${node.expCount} 条</span></div>
    ${expHtml}

    ${claimsHtml ? `<div class="d-sec-title"><span>活跃叙事主线 (Claims)</span><span>${node.claimCount} 条</span></div>${claimsHtml}` : ''}

    <div class="d-sec-title"><span>1 跳展开邻居 · 点击切换中心</span><span>${hop1List.length} 个</span></div>
    <div>${hop1List.slice(0, 18).map(ni => `<button class="nbr-chip" onclick="selectNode(${ni})">↗ ${GRAPH.nodes[ni].name}</button>`).join('')}</div>
  `;
  document.getElementById('dossier').classList.add('open');
}

/* ============================================================================
   Pointer Interaction: Raycast Node Drag + Orbit + Pan + Zoom + Blank Click Reset
   ============================================================================ */
const raycaster = new THREE.Raycaster();
const pointerNDC = new THREE.Vector2();
const dragPlane = new THREE.Plane();
const dragHitPoint = new THREE.Vector3();

let pointerMode = 'none';
let draggedNodeIdx = -1;
let lastX = 0, lastY = 0, movedDist = 0;

function pickNodeAt(clientX, clientY) {
  pointerNDC.x = (clientX / window.innerWidth) * 2 - 1;
  pointerNDC.y = -(clientY / window.innerHeight) * 2 + 1;
  raycaster.setFromCamera(pointerNDC, camera);
  const hits = raycaster.intersectObjects(hitProxies, false);
  for (const h of hits) {
    const idx = h.object.userData.nodeIndex;
    // When focused, ignore far-out faded background dust nodes so you only interact with clear stage nodes
    if (selectedIdx >= 0 && idx !== selectedIdx && !hop1Set.has(idx) && !hop2Set.has(idx)) continue;
    return idx;
  }
  return -1;
}

stage.addEventListener('pointerdown', e => {
  lastX = e.clientX; lastY = e.clientY; movedDist = 0;
  stage.setPointerCapture(e.pointerId);

  if (e.button === 2 || e.shiftKey) {
    pointerMode = 'pan';
    stage.classList.add('dragging-orbit');
    return;
  }
  const hitIdx = pickNodeAt(e.clientX, e.clientY);
  if (hitIdx >= 0) {
    pointerMode = 'drag-node';
    draggedNodeIdx = hitIdx;
    autoRotate = false;
    updateAutoRotBtn();
    const camDir = new THREE.Vector3();
    camera.getWorldDirection(camDir);
    dragPlane.setFromNormalAndCoplanarPoint(camDir, curPos[hitIdx]);
    stage.classList.add('dragging-node');
  } else {
    pointerMode = 'orbit';
    stage.classList.add('dragging-orbit');
  }
});

stage.addEventListener('pointermove', e => {
  const dx = e.clientX - lastX;
  const dy = e.clientY - lastY;
  movedDist += Math.hypot(dx, dy);
  lastX = e.clientX; lastY = e.clientY;

  if (pointerMode === 'orbit') {
    desiredSph.theta -= dx * 0.0066;
    desiredSph.phi = Math.max(0.18, Math.min(Math.PI - 0.18, desiredSph.phi - dy * 0.0066));
    autoRotate = false;
    updateAutoRotBtn();
    return;
  }
  if (pointerMode === 'pan') {
    const ps = desiredSph.radius * 0.0014;
    const right = new THREE.Vector3().setFromMatrixColumn(camera.matrix, 0);
    const up = new THREE.Vector3().setFromMatrixColumn(camera.matrix, 1);
    desiredTarget.addScaledVector(right, -dx * ps);
    desiredTarget.addScaledVector(up, dy * ps);
    return;
  }
  if (pointerMode === 'drag-node' && draggedNodeIdx >= 0) {
    pointerNDC.x = (e.clientX / window.innerWidth) * 2 - 1;
    pointerNDC.y = -(e.clientY / window.innerHeight) * 2 + 1;
    raycaster.setFromCamera(pointerNDC, camera);
    if (raycaster.ray.intersectPlane(dragPlane, dragHitPoint)) {
      const delta = dragHitPoint.clone().sub(curPos[draggedNodeIdx]);
      curPos[draggedNodeIdx].copy(dragHitPoint);
      targetPos[draggedNodeIdx].copy(dragHitPoint);
      adj[draggedNodeIdx].forEach(ni => {
        if (selectedIdx < 0 || ni === selectedIdx || hop1Set.has(ni) || hop2Set.has(ni)) {
          dragVel[ni].addScaledVector(delta, 0.22);
        }
      });
    }
    return;
  }

  const hitIdx = pickNodeAt(e.clientX, e.clientY);
  stage.classList.toggle('hovering-node', hitIdx >= 0);
  if (hitIdx >= 0) {
    const n = GRAPH.nodes[hitIdx];
    hoverTip.style.display = 'block';
    hoverTip.style.left = Math.min(window.innerWidth - 305, e.clientX + 16) + 'px';
    hoverTip.style.top = Math.min(window.innerHeight - 130, e.clientY + 16) + 'px';
    hoverTip.innerHTML = `
      <div style="font-family:var(--font-mono); font-size:10.5px; color:var(--accent);">${n.kind === 'mechanism' ? '传导机制 · 天文仪' : '概念节点 · 琉璃珠'} · ${n.group}</div>
      <div style="font-family:var(--font-serif); font-size:15.5px; font-weight:600; margin:2px 0 4px;">${n.name}</div>
      <div style="font-family:var(--font-mono); font-size:11px; color:var(--text-3);">1 跳 ${n.deg} · 快层预期 ${n.expCount} 条 · 点击清场展开 / 按住拖拽</div>
    `;
  } else {
    hoverTip.style.display = 'none';
  }
});

stage.addEventListener('pointerup', () => {
  if (pointerMode === 'drag-node' && movedDist < 5 && draggedNodeIdx >= 0) {
    selectNode(draggedNodeIdx);
  } else if (pointerMode === 'orbit' && movedDist < 4 && selectedIdx >= 0) {
    // Clicking blank space smoothly restores full constellation!
    clearSelection();
  }
  pointerMode = 'none';
  draggedNodeIdx = -1;
  stage.classList.remove('dragging-orbit', 'dragging-node');
});

stage.addEventListener('contextmenu', e => e.preventDefault());
stage.addEventListener('wheel', e => {
  e.preventDefault();
  desiredSph.radius = Math.max(64, Math.min(480, desiredSph.radius * (1 + e.deltaY * 0.0009)));
}, { passive: false });

window.addEventListener('keydown', e => {
  if (e.key === 'Escape' && selectedIdx >= 0) clearSelection();
});

function toggleAutoRotate() { autoRotate = !autoRotate; updateAutoRotBtn(); }
function updateAutoRotBtn() { document.getElementById('autoRotBtn').textContent = '微旋: ' + (autoRotate ? '开' : '关'); }

// Search box
const searchInput = document.getElementById('searchInput');
const searchDrop = document.getElementById('searchDrop');
searchInput.addEventListener('input', () => {
  const q = searchInput.value.trim().toLowerCase();
  if (!q) { searchDrop.classList.remove('open'); return; }
  const matches = GRAPH.nodes.filter(n => n.name.toLowerCase().includes(q) || n.group.toLowerCase().includes(q)).slice(0, 10);
  searchDrop.innerHTML = matches.map(n => `
    <button class="sd-item" onclick="pickSearch(${n.id})">
      <span>${n.name}</span>
      <span style="font-family:var(--font-mono); font-size:10.5px; color:var(--text-3);">${n.hasFast ? n.expCount + '预期' : n.deg + '边'}</span>
    </button>
  `).join('') || `<div style="padding:10px; font-size:12px; color:var(--text-3); text-align:center;">未找到节点</div>`;
  searchDrop.classList.add('open');
});
function pickSearch(id) { searchDrop.classList.remove('open'); searchInput.value = ''; selectNode(id); }
document.addEventListener('click', e => { if (!e.target.closest('.search-wrap')) searchDrop.classList.remove('open'); });

/* ============================================================================
   Curved 3D Quadratic Bezier Arcs + Screen-Space Label De-Overlap + 60fps Loop
   ============================================================================ */
let dualAlpha = 0;
let clockT = 0;
const projVec = new THREE.Vector3();
const midVec = new THREE.Vector3();
const pPrev = new THREE.Vector3();
const pCurr = new THREE.Vector3();

function evalArc(pa, pb, lift, t, out) {
  midVec.addVectors(pa, pb).multiplyScalar(0.5);
  midVec.y += lift;
  const inv = 1 - t;
  out.set(
    inv * inv * pa.x + 2 * inv * t * midVec.x + t * t * pb.x,
    inv * inv * pa.y + 2 * inv * t * midVec.y + t * t * pb.y,
    inv * inv * pa.z + 2 * inv * t * midVec.z + t * t * pb.z
  );
}

function writeArcs(pairs, arr, geo, liftScale) {
  let segCount = 0;
  for (let p = 0; p < pairs.length; p++) {
    const [a, b] = pairs[p];
    const pa = curPos[a], pb = curPos[b];
    const lift = pa.distanceTo(pb) * liftScale;
    evalArc(pa, pb, lift, 0, pPrev);
    for (let s = 1; s <= ARC_SEGS; s++) {
      evalArc(pa, pb, lift, s / ARC_SEGS, pCurr);
      const k = segCount * 6;
      arr[k] = pPrev.x; arr[k+1] = pPrev.y; arr[k+2] = pPrev.z;
      arr[k+3] = pCurr.x; arr[k+4] = pCurr.y; arr[k+5] = pCurr.z;
      pPrev.copy(pCurr);
      segCount++;
    }
  }
  geo.setDrawRange(0, segCount * 2);
  geo.attributes.position.needsUpdate = true;
}

function updateVisuals() {
  // Base edges (visible in全景, nearly invisible on focus)
  const bp = baseEdgeGeo.attributes.position.array;
  for (let e = 0; e < E; e++) {
    const pa = curPos[GRAPH.edges[e][0]], pb = curPos[GRAPH.edges[e][1]];
    const k = e * 6;
    bp[k] = pa.x; bp[k+1] = pa.y; bp[k+2] = pa.z;
    bp[k+3] = pb.x; bp[k+4] = pb.y; bp[k+5] = pb.z;
  }
  baseEdgeGeo.attributes.position.needsUpdate = true;

  // Curved Bezier Arcs + Flowing Pulses when focused!
  if (selectedIdx >= 0) {
    writeArcs(focusArc1Pairs, arc1Arr, arc1Geo, 0.16);
    writeArcs(focusArc2Pairs, arc2Arr, arc2Geo, 0.12);

    const pArr = pulseGeo.attributes.position.array;
    let pCount = 0;
    for (let i = 0; i < focusArc1Pairs.length && pCount < MAX_PULSES; i++) {
      const [a, b] = focusArc1Pairs[i];
      const pa = curPos[a], pb = curPos[b];
      const lift = pa.distanceTo(pb) * 0.16;
      for (let m = 0; m < 2 && pCount < MAX_PULSES; m++) {
        const t = (clockT * 0.42 + i * 0.19 + m * 0.5) % 1;
        evalArc(pa, pb, lift, t, pCurr);
        const k = pCount * 3;
        pArr[k] = pCurr.x; pArr[k+1] = pCurr.y; pArr[k+2] = pCurr.z;
        pCount++;
      }
    }
    pulseGeo.setDrawRange(0, pCount);
    pulseGeo.attributes.position.needsUpdate = true;
  } else {
    arc1Geo.setDrawRange(0, 0);
    arc2Geo.setDrawRange(0, 0);
  }

  // Dual-Layer vertical pillars & sculpted lens disks
  const wantDual = viewMode === 'duallayer' ? 1 : 0;
  dualAlpha += (wantDual - dualAlpha) * 0.08;
  const showDual = dualAlpha > 0.02;
  slowGrid.material.opacity = dualAlpha * (selectedIdx >= 0 ? 0.16 : 0.36);
  fastGrid.material.opacity = dualAlpha * (selectedIdx >= 0 ? 0.22 : 0.44);
  pillarLines.visible = showDual;
  pillarMat.opacity = dualAlpha * (selectedIdx >= 0 ? 0.45 : 0.55);

  if (showDual) {
    const pp = pillarGeo.attributes.position.array;
    fastTwinGroups.forEach((o, idx) => {
      const ni = o.nodeIndex;
      const pSlow = curPos[ni];
      const yFast = pSlow.y + 96 * dualAlpha;
      const relevant = selectedIdx < 0 || ni === selectedIdx || hop1Set.has(ni);
      o.group.visible = relevant;
      o.group.position.set(pSlow.x, yFast + Math.sin(clockT * 1.4 + breathPhase[ni]) * 1.2, pSlow.z);
      o.group.rotation.y += 0.012;
      o.mat.opacity = dualAlpha * (relevant ? 0.96 : 0.05);
      const k = idx * 6;
      if (relevant) {
        pp[k] = pSlow.x; pp[k+1] = pSlow.y; pp[k+2] = pSlow.z;
        pp[k+3] = pSlow.x; pp[k+4] = yFast; pp[k+5] = pSlow.z;
      } else {
        pp[k] = pp[k+1] = pp[k+2] = pp[k+3] = pp[k+4] = pp[k+5] = 0;
      }
    });
    pillarGeo.attributes.position.needsUpdate = true;
  } else {
    fastTwinGroups.forEach(o => { o.group.visible = false; });
  }

  // Living kinetic micro-motion on sculpted objects!
  mechAstrolabes.forEach(o => {
    o.outer.rotation.z += 0.008;
    if (o.inner) o.inner.rotation.x -= 0.012;
    if (o.crystal) o.crystal.rotation.y += 0.01;
  });
  fastOrbits.forEach(o => {
    o.pivot.visible = !showDual;
    o.pivot.rotation.z += o.speed;
  });
  dustCloud.rotation.y += 0.00035;

  // Project crisp HTML labels with lightweight 2D screen-space de-overlap!
  const labelTargets = selectedIdx >= 0
    ? [selectedIdx, ...hop1List.slice(0, 22), ...hop2List.slice(0, 12)]
    : topHubIndices;

  const wHalf = window.innerWidth / 2;
  const hHalf = window.innerHeight / 2;
  const placed = [];

  for (let i = 0; i < labelPool.length; i++) {
    const el = labelPool[i];
    if (i >= labelTargets.length) { el.style.display = 'none'; continue; }
    const ni = labelTargets[i];
    const n = GRAPH.nodes[ni];
    projVec.copy(curPos[ni]);
    projVec.y += nodeGroups[ni].scale.y * 1.45 + 1.5;
    projVec.project(camera);
    if (projVec.z > 1) { el.style.display = 'none'; continue; }

    let sx = projVec.x * wHalf + wHalf;
    let sy = -projVec.y * hHalf + hHalf;

    // Gentle screen-space vertical nudge to prevent overlapping labels
    for (let p = 0; p < placed.length; p++) {
      const [px, py] = placed[p];
      if (Math.abs(sx - px) < 92 && Math.abs(sy - py) < 23) {
        sy += (sy >= py ? 22 : -22);
      }
    }
    placed.push([sx, sy]);

    const isSel = ni === selectedIdx;
    const isH1 = hop1Set.has(ni);
    const isH2 = hop2Set.has(ni);
    el.style.display = 'block';
    const dotColor = n.kind === 'mechanism' ? 'var(--gl-mech)' : (n.hasFast ? 'var(--gl-fast)' : 'var(--gl-concept)');
    el.innerHTML = (isSel ? '' : `<span class="lbl-dot" style="background:${dotColor};"></span>`) + n.name + (isH1 && n.hasFast ? ` · ${n.expCount}` : '');
    el.className = 'node-label' + (isSel ? ' is-selected' : isH1 ? ' is-hop1' : isH2 ? ' is-hop2' : '');
    el.style.transform = `translate3d(${sx.toFixed(1)}px, ${sy.toFixed(1)}px, 0) translate(-50%, -120%)`;
  }

  if (dualAlpha > 0.35) {
    [ [slowPlaneLabel, new THREE.Vector3(-124, -48, 122)], [fastPlaneLabel, new THREE.Vector3(-124, 48, 122)] ].forEach(([el, v]) => {
      projVec.copy(v).project(camera);
      if (projVec.z < 1) {
        el.style.display = 'block';
        el.style.opacity = String(dualAlpha.toFixed(2));
        el.style.transform = `translate3d(${(projVec.x * wHalf + wHalf).toFixed(1)}px, ${(-projVec.y * hHalf + hHalf).toFixed(1)}px, 0) translate(-10%, -50%)`;
      } else { el.style.display = 'none'; }
    });
  } else {
    slowPlaneLabel.style.display = 'none';
    fastPlaneLabel.style.display = 'none';
  }
}

function animate() {
  requestAnimationFrame(animate);
  if (document.hidden) return;
  clockT += 0.016;

  if (autoRotate && pointerMode === 'none') {
    desiredSph.theta += 0.0016;
  }

  // Living breathing physics + silky spatial bloom transitions
  for (let i = 0; i < N; i++) {
    if (i !== draggedNodeIdx) {
      curPos[i].add(dragVel[i]);
      dragVel[i].multiplyScalar(0.84);
      curPos[i].lerp(targetPos[i], 0.085);
    }
    // Gentle alive harmonic micro-bobbing so the constellation never looks frozen!
    const bobAmp = selectedIdx >= 0 ? (i === selectedIdx ? 0.55 : (hop1Set.has(i) ? 0.85 : 0.3)) : 0.75;
    const bobY = Math.sin(clockT * 1.15 + breathPhase[i]) * bobAmp;
    nodeGroups[i].position.set(curPos[i].x, curPos[i].y + bobY, curPos[i].z);

    curScale[i] += (targetScale[i] - curScale[i]) * 0.1;
    nodeGroups[i].scale.setScalar(nodeGroups[i].userData.baseRadius * curScale[i]);
  }

  sph.theta += (desiredSph.theta - sph.theta) * 0.085;
  sph.phi += (desiredSph.phi - sph.phi) * 0.085;
  sph.radius += (desiredSph.radius - sph.radius) * 0.085;
  camTarget.lerp(desiredTarget, 0.085);

  camera.position.set(
    camTarget.x + sph.radius * Math.sin(sph.phi) * Math.sin(sph.theta),
    camTarget.y + sph.radius * Math.cos(sph.phi),
    camTarget.z + sph.radius * Math.sin(sph.phi) * Math.cos(sph.theta)
  );
  camera.lookAt(camTarget);

  updateVisuals();
  renderer.render(scene, camera);
}

window.addEventListener('resize', () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
});

applyThemeToWebGL();
animate();
</script>
</body>
</html>
"""


def main() -> None:
    data = load_graph_data()
    print(f"Loaded real graph: {data['stats']}")
    OUT_HTML.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    html = HTML_TEMPLATE.replace("__GRAPH_JSON__", payload)
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"Wrote {OUT_HTML} ({len(html):,} bytes)")


if __name__ == "__main__":
    main()
