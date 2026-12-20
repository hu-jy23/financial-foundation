# DESIGN.md

> 一座建在暖羊皮纸上的金融研究展厅：以 Anthropic / FT 编辑部的克制书卷气，将「离线编译 × 双层状态记忆 × 实时实盘竞技」的 AI 系统命题转化为可触摸的叙事体验。

---

## 1. Visual Theme & Atmosphere

- **Style**: Warm Parchment Editorial Research Terminal（暖羊皮纸编辑部研究终端，融合 `claude.md` 暖中性色体系与 `Chinese Elegant` 中文排版规范）
- **Keywords**: 羊皮纸质感、学术权威、克制暖中性、陶土点题、书卷留白、精密等宽数字、章回光影交替、60fps 轻灵动效
- **Tone**: 温润、冷静、严谨、可信的机构研究出版物 — **NOT** 冷蓝灰后台面板、赛博霓虹紫光、臃肿工程监理表或廉价营销页
- **Feel**: 像在清晨阳光照进的清华大学交叉信息研究院阅览室里，翻开一份装帧精良的《金融时报》研究特刊——纸页触手微暖，但每一行数字与每一条因果边都经得起同行评议
- **Interaction Tier**: **L2 流畅交互**（融合首页「3 个爆点 + 1 个巧思」与 6 类签名动效，全程原生 CSS + IntersectionObserver + 轻量 rAF，无需笨重框架即可 60fps 丝滑运行）
- **Dependencies**: Google Fonts (`Noto Serif SC` / `Noto Sans SC` / `Instrument Serif` / `JetBrains Mono`) + 零外部 JS 依赖（纯标准 HTML5 / CSS3 / Vanilla ES6）

---

## 2. Color Palette & Roles

所有中性灰均带微弱暖黄棕底色，严禁引入冷蓝灰。除 `:root` 变量声明外，组件 CSS 与 SVG 中**零硬编码 hex**。

```css
:root {
  /* Backgrounds — Parchment to Ivory Warm Layers */
  --bg: #F5F4ED;
  --bg-rgb: 245, 244, 237;
  --surface: #FAF9F5;
  --surface-rgb: 250, 249, 245;
  --surface-pure: #FFFFFF;
  --surface-pure-rgb: 255, 255, 255;
  --surface-alt: #E8E6DC;
  --surface-alt-rgb: 232, 230, 220;
  --surface-hover: #EFECE2;

  /* Dark Chapter Alternation — Anthropic Warm Charcoal */
  --dark-bg: #141413;
  --dark-bg-rgb: 20, 20, 19;
  --dark-surface: #22211F;
  --dark-surface-rgb: 34, 33, 31;
  --dark-surface-hover: #2C2B28;
  --dark-border: #363531;
  --dark-text: #FAF9F5;
  --dark-text-secondary: #C4C2B9;
  --dark-text-tertiary: #8E8C84;

  /* Borders & Warm Rings */
  --border: #E5E2D6;
  --border-subtle: #EFECE3;
  --border-hover: #C9C5B8;
  --ring-warm: #D1CFC5;
  --ring-deep: #B8B5AA;

  /* Text — Warm Olive-Undertone Hierarchy */
  --text: #141413;
  --text-rgb: 20, 20, 19;
  --text-secondary: #5E5D59;
  --text-tertiary: #87867F;
  --text-on-accent: #FAF9F5;

  /* Primary Brand Accent — Terracotta */
  --accent: #C96442;
  --accent-rgb: 201, 100, 66;
  --accent-hover: #B15333;
  --accent-active: #994529;
  --accent-soft: #F9EAE4;
  --accent-light: #DF8263;

  /* Domain Semantic Tokens (G1–G5 & Live Signals) */
  --g3: #1B5E63;
  --g3-rgb: 27, 94, 99;
  --g3-soft: #E8F2F1;
  --g3-border: #B8D4D2;

  --g2: #A6611A;
  --g2-rgb: 166, 97, 26;
  --g2-soft: #FBF0E2;
  --g2-border: #E5C8A3;

  --g4: #A6333B;
  --g4-rgb: 166, 51, 59;
  --g4-soft: #F9EBEB;
  --g4-border: #E3BCBF;

  --g5: #2E4D7B;
  --g5-rgb: 46, 77, 123;
  --g5-soft: #EBF0F8;
  --g5-border: #BFCDE2;

  --g1: #6B6962;
  --g1-soft: #ECEAE1;

  --success: #1F7349;
  --success-rgb: 31, 115, 73;
  --success-soft: #E8F4ED;
  --error: #A6333B;
  --warning: #A6611A;
  --focus: #3898EC;
  --focus-rgb: 56, 152, 236;
}
```

**Color Rules:**
- 所有页面元素、SVG 节点/边、JS 动态样式均强制通过 `var(--...)` 引用，禁止在 `:root` 外出现任何裸 hex。
- 页面底色永远为羊皮纸 `--bg`（禁止大面积纯白背景）；卡片浮层用 `--surface` 或 `--surface-pure`，章回强调区使用 `--dark-bg` 形成书卷明暗节奏。
- 同一功能模块内至多突出 1 个主导强调色：叙事 CTA 用 `--accent`（陶土红），双层图谱与 G3 胜出态用 `--g3`（深植物青），同源 RAG 用 `--g2`（焦糖赭），Deep Research 延迟警示用 `--g4`（暖绛红）。

---

## 3. Typography Rules

**Font Stack:**
```css
@import url('https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&family=JetBrains+Mono:wght@400;500;600&family=Noto+Sans+SC:wght@400;500;600;700&family=Noto+Serif+SC:wght@400;500;600;700&display=swap');
```

```css
:root {
  --font-serif: "Noto Serif SC", "Instrument Serif", Georgia, "Source Han Serif SC", "Songti SC", serif;
  --font-sans: "Noto Sans SC", -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei UI", sans-serif;
  --font-mono: "JetBrains Mono", "Cascadia Mono", Consolas, ui-monospace, monospace;
}
```

| Role | Font | Size | Weight | Line Height | Letter Spacing |
|------|------|------|--------|-------------|----------------|
| Hero H1 | `--font-serif` | `clamp(2.4rem, 4.6vw, 4rem)` (64px) | `500` | `1.18` | `0.01em` |
| Section H2 | `--font-serif` | `clamp(1.75rem, 3vw, 2.5rem)` (40px) | `500` | `1.24` | `0.01em` |
| Card / Sub H3 | `--font-serif` | `1.3rem` (21px) | `500` | `1.32` | `0.01em` |
| Body Lead | `--font-sans` | `1.0625rem` (17px) | `400` | `1.78` | `0.02em` |
| Body Standard | `--font-sans` | `0.96875rem` (15.5px) | `400` | `1.75` | `0.02em` |
| UI Label / Eyebrow | `--font-mono` | `0.75rem` (12px) | `500` | `1.45` | `0.10em` |
| Data / Metric Mono | `--font-mono` | `0.875rem` – `2rem` | `500–600` | `1.20` | `-0.01em` (`tabular-nums`) |

**Typography Rules:**
- **中文优先栈**：中文字族（`Noto Serif SC` / `Noto Sans SC`）始终排在英文字族之前，确保中英混排基线平稳、绝不退化为系统宋体/新宋体。
- **衬线单字重哲学**：借鉴 `claude.md`，所有衬线标题统一使用 `weight: 500`（仅局部数据大字用 `600`），以统一作者口吻建立学术出版权威感。
- **中文呼吸感硬约束**：正文行高 `≥ 1.75`，字距 `0.02em`，正文字号 `≥ 15px`。
- **NEVER use**: `Comic Sans MS`, `Papyrus`, `Impact`, `Brush Script`, `Arial Black`, 机械赛博字体（如 `Orbitron`）。

**Text Decoration（按 `text-decoration-rules.md` 决策）:**
- **Hero H1**：暖羊皮纸克制编辑风格 → **无渐变文字、无荧光投影**；仅对核心词「离线编译」使用极克制的暖陶土下划线强调。
- **Section H2**：暗色章回（`--dark-bg`）中保持纯净象牙白，浅色章回保持近墨黑，不加文字投影。
- **Eyebrow 小标签**：`12px` 等宽大写，配合 `letter-spacing: 0.10em` 与细短横线前缀。
- **正文 `p`**：零装饰。

---

## 4. Component Stylings

### Buttons

```css
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 44px;
  padding: 10px 20px;
  border-radius: 10px;
  font-family: var(--font-sans);
  font-size: 0.9375rem;
  font-weight: 500;
  letter-spacing: 0.02em;
  border: 1px solid transparent;
  cursor: pointer;
  transition: transform 0.2s cubic-bezier(0.16, 1, 0.3, 1),
              background-color 0.2s ease,
              box-shadow 0.2s ease,
              border-color 0.2s ease;
}
.btn:focus-visible {
  outline: 2px solid var(--focus);
  outline-offset: 2px;
}
.btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
  pointer-events: none;
}

.btn-primary {
  background: var(--accent);
  color: var(--text-on-accent);
  box-shadow: 0 0 0 1px var(--accent);
}
.btn-primary:hover {
  background: var(--accent-hover);
  box-shadow: 0 0 0 1px var(--accent-hover), 0 8px 20px rgba(var(--accent-rgb), 0.22);
  transform: translateY(-1px);
}
.btn-primary:active {
  background: var(--accent-active);
  transform: translateY(0) scale(0.98);
  box-shadow: inset 0 0 0 1px rgba(var(--text-rgb), 0.15);
}

.btn-secondary {
  background: var(--surface-alt);
  color: var(--text);
  box-shadow: 0 0 0 1px var(--ring-warm);
}
.btn-secondary:hover {
  background: var(--surface-pure);
  box-shadow: 0 0 0 1px var(--ring-deep), 0 4px 16px rgba(var(--text-rgb), 0.05);
  transform: translateY(-1px);
}
.btn-secondary:active {
  transform: translateY(0) scale(0.98);
  box-shadow: inset 0 0 0 1px rgba(var(--text-rgb), 0.15);
}
```

### Cards & Spotlight Bento

```css
.card {
  position: relative;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 26px 28px;
  transition: border-color 0.25s ease, box-shadow 0.25s ease, transform 0.25s cubic-bezier(0.16, 1, 0.3, 1);
  overflow: hidden;
}
.card:hover {
  border-color: var(--border-hover);
  box-shadow: 0 0 0 1px var(--ring-warm), 0 10px 30px rgba(var(--text-rgb), 0.05);
  transform: translateY(-2px);
}
.card:focus-within {
  box-shadow: 0 0 0 2px var(--focus);
}

/* SpotlightCard 暖陶土光标聚光层（rAF 节流） */
.spotlight-card::before {
  content: "";
  position: absolute;
  inset: 0;
  pointer-events: none;
  opacity: 0;
  transition: opacity 0.3s ease;
  background: radial-gradient(360px circle at var(--mx, 50%) var(--my, 50%), rgba(var(--accent-rgb), 0.09), transparent 65%);
}
.spotlight-card:hover::before { opacity: 1; }
```

### Navigation

```css
.site-nav {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: 80;
  height: 68px;
  background: transparent;
  border-bottom: 1px solid transparent;
  transition: background-color 0.3s ease, border-color 0.3s ease, box-shadow 0.3s ease;
}
.site-nav.scrolled {
  background: rgba(var(--bg-rgb), 0.88);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border-bottom-color: var(--border);
  box-shadow: 0 2px 14px rgba(var(--text-rgb), 0.04);
}
```

### Links & Semantic Tags

```css
.editorial-link {
  position: relative;
  color: var(--g3);
  text-decoration: none;
  font-weight: 500;
}
.editorial-link::after {
  content: "";
  position: absolute;
  left: 0;
  bottom: -2px;
  width: 0;
  height: 1.5px;
  background: var(--g3);
  transition: width 0.25s cubic-bezier(0.16, 1, 0.3, 1);
}
.editorial-link:hover::after,
.editorial-link:focus-visible::after { width: 100%; }

.tag {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: 999px;
  font-family: var(--font-mono);
  font-size: 0.75rem;
  font-weight: 500;
  border: 1px solid transparent;
}
.tag-g3 { background: var(--g3-soft); color: var(--g3); border-color: var(--g3-border); }
.tag-g2 { background: var(--g2-soft); color: var(--g2); border-color: var(--g2-border); }
.tag-g4 { background: var(--g4-soft); color: var(--g4); border-color: var(--g4-border); }
.tag-g5 { background: var(--g5-soft); color: var(--g5); border-color: var(--g5-border); }
```

### Live Operational Pill（将后台运维优雅折叠）

```css
.live-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-height: 36px;
  padding: 6px 13px;
  border-radius: 999px;
  background: var(--surface);
  border: 1px solid var(--border);
  box-shadow: 0 0 0 1px var(--border-subtle);
  color: var(--text);
  font-family: var(--font-mono);
  font-size: 0.75rem;
  cursor: pointer;
  transition: border-color 0.2s ease, box-shadow 0.2s ease;
}
.live-pill:hover {
  border-color: var(--success);
  box-shadow: 0 0 0 1px rgba(var(--success-rgb), 0.3);
}
.live-pill:focus-visible { outline: 2px solid var(--focus); outline-offset: 2px; }
```

---

## 5. Layout Principles

- **Container**:
  - Standard max width: `1220px`, horizontal padding `clamp(18px, 3vw, 32px)`
  - Narrow editorial reading width: `760px`（用于导语、叙事段落）
- **Spacing Scale** (`8px` 基数):
  - Section vertical padding: `clamp(56px, 7vw, 96px)`（保证书卷式呼吸感）
  - Grid gap: `20px`（Bento 主网格）/ `14px`（紧凑数据行）
  - Card internal padding: `24px–32px`
- **Bento & Master-Detail Grid**:
```css
.bento-grid {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 20px;
}
.span-7 { grid-column: span 7; }
.span-5 { grid-column: span 5; }
.span-6 { grid-column: span 6; }
.span-4 { grid-column: span 4; }
.span-8 { grid-column: span 8; }
```

---

## 6. Depth & Elevation

遵循 `claude.md` 的暖色环状光晕哲学，以**表面色阶切换 + 1px 暖光环**代替厚重黑投影：

| Level | Treatment | Use |
|-------|-----------|-----|
| Level 0 · Flat | 无阴影、无边框，底色 `--bg` | 主画布与散文段落 |
| Level 1 · Contained | `1px solid var(--border)` | 静态内容卡、表格、图谱画布 |
| Level 2 · Warm Ring | `0 0 0 1px var(--ring-warm)` | 可交互卡片与次级按钮默认/悬停态 |
| Level 3 · Whisper Lift | `0 12px 32px rgba(var(--text-rgb), 0.06)` | 3D Hero 卡片栈、悬浮命令面板、右侧运维抽屉 |
| Level 4 · Chapter Shift | `--bg` ↔ `--dark-bg` 全宽背景明暗切换 | 首屏后核心命题对比章回（视觉重心锚） |

---

## 7. Animation & Interaction

- **Motion Philosophy**: 克制、优雅、物理顺滑——所有过渡仅驱动 `opacity` 与 `transform`，绝不对移动元素施加 `filter: blur()`，全页稳跑 `60fps`。
- **Tier**: **L2 流畅交互**（完整覆盖 `motion-library.md` 要求的 6 类签名动效 + 首页 3 爆点 + 1 巧思）

### Dependencies
零外部脚本依赖（全部以原生 CSS Keyframes + `IntersectionObserver` + `rAF` 节流实现，确保离线 `file://` 与内网投影零加载失败）。

### Base Setup & 6 类签名动效映射
1. **Hero H1 (`SplitText` mask reveal)**：主标题逐行从 `translateY(105%)` 剪裁滑入，80ms 交错；
2. **Section H2 (`ScrollFloat`)**：各章节 H2 配合 `IntersectionObserver` 上浮入场；
3. **Body / Label (`ScrollReveal` + `CountUp` + `ScrambleText`)**：KPI 数字滚升至目标值、Eyebrow 轻度字符解码、正文行级柔和显现；
4. **Element (`Magnet` 按钮磁吸 + `GlareHover` 高光扫过)**：仅在 `@media (hover: hover)` 下启用 rAF 节流磁吸；
5. **Component (`CardSwap` Hero 3D 堆叠切换卡 + `MagicBento` / `SpotlightCard`)**：首屏右侧 3 张活记忆卡支持点击/自动 3D 换牌；下方展区采用非等大 Bento + 光标暖光追踪；
6. **Background (`FloatingLines` 暖纸拓扑细线 Canvas)**：Hero 底层低对比度暖灰/深青因果连线缓动漂浮，`IntersectionObserver` 离开视口即刻停止 `requestAnimationFrame`。

### Entrance & Scroll Behavior
```css
@keyframes maskSlideUp {
  from { opacity: 0; transform: translateY(105%); }
  to { opacity: 1; transform: translateY(0); }
}
@keyframes marqueeScroll {
  from { transform: translateX(0); }
  to { transform: translateX(-50%); }
}
.reveal {
  opacity: 0;
  transform: translateY(24px);
  transition: opacity 0.7s cubic-bezier(0.16, 1, 0.3, 1),
              transform 0.7s cubic-bezier(0.16, 1, 0.3, 1);
}
.reveal.in-view { opacity: 1; transform: translateY(0); }
```

### Hover & Focus States
所有按钮、卡片、图谱节点、事件行与标签均具备明确的 `hover` 反馈与 `2px solid var(--focus)` 键盘焦点环。

### Special Effects（3 爆点 + 1 巧思）
- **爆点 1（首屏）**：暖纸拓扑丝线 Canvas + 64px 衬线 `SplitText` + 交互式 3D `CardSwap` 双层记忆切片栈；
- **爆点 2（首次滑动）**：全宽宣言 Marquee 横滚带 + 暖黑章回反差切割 + `CountUp` 爆发数字 + 交互式 CoreWeave 三路线实弹拆解台；
- **爆点 3（Bento 展厅）**：非等大 `MagicBento` + `SpotlightCard` 暖光追踪，内嵌可交互 SVG 因果图谱、防回流预期雷达与 91 场实盘竞技场（跨模块联动跳转）；
- **1 个巧思**：按下 `Ctrl+K / ⌘K`（或点击顶栏搜索胶囊）唤起极简学术命令面板，支持秒搜任意节点/赛跑事件，并内置一条「查看本页 DESIGN.md 视觉规范」Meta 彩蛋入口。

### Reduced Motion
```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
  .reveal { opacity: 1 !important; transform: none !important; }
}
```

---

## 8. Do's and Don'ts

### Do
- ✅ 始终以羊皮纸 `--bg (#F5F4ED)` 为主底色、象牙白 `--surface (#FAF9F5)` 为卡片层，保留所有灰度的暖棕底色
- ✅ 衬线标题统一 `weight: 500`（`Noto Serif SC` 优先），中文正文保持 `≥ 15.5px`、行高 `≥ 1.75`、字距 `0.02em`
- ✅ 用「浅羊皮纸 ↔ 暖近黑 `#141413`」章回明暗交替制造书卷级层次感
- ✅ 所有数字指标启用 `font-variant-numeric: tabular-nums` 确保纵列严格对齐
- ✅ 所有动效监听 rAF 节流、Canvas 离屏暂停，并完整提供 `prefers-reduced-motion` 降级
- ✅ 把后台运维（PID / 心跳 / 日志 / 演化队列）完全收纳进右上角 `● Live` 绿点抽屉，绝不污染主展厅格调

### Don't
- ❌ 严禁在 `:root` 之外硬编码任何 hex 颜色值
- ❌ 严禁使用冷蓝灰（如 Tailwind 默认 `slate-*` / `gray-*`）或廉价紫青科技渐变背景
- ❌ 严禁在界面中使用 Emoji 充当功能图标（一律采用内联线性 SVG）
- ❌ 严禁对移动或滚动中的元素应用 `filter: blur()` 或将 `backdrop-filter` 设为超过 `14px`
- ❌ 严禁把所有模块堆成千篇一律的等大三列卡片 Grid（必须使用非等大 Bento 比例与节奏）
- ❌ 严禁残留施工期监理页（如 Progress / Sources / 历史变更流水）抢占主叙事入口
- ❌ 严禁在浅色背景上对正文或 `< 40px` 标题使用渐变文字或文字阴影
- ❌ 严禁在未满 44×44px 触摸目标或移动端产生横向滚动溢出

---

## 9. Responsive Behavior

**Breakpoints:**

| Name | Width | Key Changes |
|------|-------|-------------|
| Desktop | `> 1024px` | 完整 12 列 Bento、双栏 Hero（左文右 3D 卡片栈）、水平四幕导航、64px Hero H1 |
| Tablet | `640px – 1024px` | Hero 转为单栏堆叠、Bento 转为双栏/单栏流、图谱与档案纸上下排布 |
| Mobile | `< 640px` | 导航折叠为抽屉菜单、Hero Canvas 降级为静态暖纸网格、单栏全宽、触摸目标 ≥ 44×44px |

**Touch Targets:** 所有主/次按钮、导航菜单项与可点击卡片触发区 `min-height: 44px`。

**Collapsing Strategy:** 桌面端水平四幕锚点在 `< 860px` 收拢进右上角菜单按钮；数据宽表外包 `.table-scroll` (`overflow-x: auto`) 杜绝页面横向溢出。

```css
@media (max-width: 1024px) {
  .hero-grid, .split-world, .split-arena, .split-case { grid-template-columns: 1fr; }
  .span-7, .span-5, .span-8, .span-4, .span-6 { grid-column: span 12; }
}
@media (max-width: 860px) {
  .nav-links { display: none; }
  .mobile-menu-btn { display: inline-flex; }
}
@media (max-width: 600px) {
  #heroCanvas { display: none; }
  .hero-section { padding-top: 96px; }
}
```
