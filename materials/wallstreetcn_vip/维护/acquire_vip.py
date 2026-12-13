"""华尔街见闻 VIP 本地材料库采集、构建与检索工具（独立于 materials/wallstreetcn/）。

严格沿用 materials/wallstreetcn/ 的单篇目录结构：
  materials/wallstreetcn_vip/
  ├── README.md
  ├── CATALOG.md
  ├── index.html
  ├── SourcePost/<文章标题>/
  │   ├── article.md       # 供 Agent 精读的干净 Markdown（含本地插图链接）
  │   ├── article.html     # 离线浏览器阅读页（含本地插图点击放大）
  │   ├── assets/          # 本地保存的正文图表与表格图片
  │   ├── raw.json         # 接口响应原件
  │   └── metadata.json    # 署名、日期、类别、主题、VIP类型与图片完整度
  └── 维护/
      ├── acquire_vip.py   # 本脚本（acquire / build / search）
      ├── manifest.json    # 全库采集状态与未解锁单独专栏记录
      └── library.sqlite   # SQLite FTS5 全文检索引擎

用法（在 wt-recent 根目录）：
  python3 materials/wallstreetcn_vip/维护/acquire_vip.py acquire --since 2026-10-01
  python3 materials/wallstreetcn_vip/维护/acquire_vip.py build
  python3 materials/wallstreetcn_vip/维护/acquire_vip.py search "循环融资"
"""
import argparse
import collections
import concurrent.futures
import datetime
import hashlib
import html
import json
import mimetypes
import pathlib
import re
import sqlite3
import sys
import time
import urllib.parse
import urllib.request

from bs4 import BeautifulSoup, NavigableString, Tag

LIB_ROOT = pathlib.Path(__file__).resolve().parents[1]
MAINT_DIR = LIB_ROOT / "维护"
POST_DIR = LIB_ROOT / "SourcePost"
WT_ROOT = LIB_ROOT.parents[1]
TOOLS_DIR = WT_ROOT / "workspaces" / "recent_expectations_20261202" / "tools"
sys.path.insert(0, str(TOOLS_DIR))
import fetch_wscn as fw  # noqa: E402

BJT = datetime.timezone(datetime.timedelta(hours=8))

# Windows 非法路径字符转全角（与 materials/wallstreetcn/ 一致）
WIN_TRANS = str.maketrans({
    "\\": "＼", "/": "／", ":": "：", "*": "＊",
    "?": "？", '"': "＂", "<": "＜", ">": "＞", "|": "｜",
})


def safe_dir_name(title, aid):
    s = re.sub(r"[\r\n\t]+", " ", (title or "")).strip().translate(WIN_TRANS).rstrip(". ")
    if not s:
        s = f"article_{aid}"
    if len(s) > 90:
        s = s[:86].rstrip(". ") + f"_{aid}"
    return s


def classify_article(title, vip_type):
    t = title or ""
    if "会员早报" in t or "早餐" in t:
        return "会员早报", "会员早报（日频要闻与点评）"
    kind = "大师课精华" if vip_type == "master_course" else "深度研报"
    if re.search(r"AI|算力|英伟达|芯片|半导体|模型|云|软件|数据中心|博通|甲骨文|科技|纳指|机器人|存储|HBM|光模块|谷歌|微软|苹果|特斯拉|OpenAI|Anthropic", t, re.I):
        topic = "AI算力、科技与半导体"
    elif re.search(r"美联储|沃什|鲍威尔|加息|降息|通胀|CPI|PCE|非农|美债|美元|日元|日银|欧央行|流动性|美股|关税|特朗普|财政|滞胀|缩表|降准", t, re.I):
        topic = "全球宏观、央行与利率汇率"
    elif re.search(r"黄金|白银|铜|原油|油价|天然气|金属|大宗|煤炭|铝|电网|电力|新能源|储能|光伏|锂|铀|核电|化工", t, re.I):
        topic = "大宗商品、能源与电力"
    elif re.search(r"中国|A股|港股|央行|地产|房|消费|银行|红利|医药|乳业|汽车|国网|十五五|内需|出口|社融|化债|人民币|稳增长|顺差", t, re.I):
        topic = "中国宏观、A股与产业专题"
    else:
        topic = "其他深度与个股专题"
    return kind, topic


def download_image(url, assets_dir, headers):
    if not url or url.startswith("data:"):
        return None
    if url.startswith("//"):
        url = "https:" + url
    h = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    # 复用已下载文件
    for existing in assets_dir.glob(f"{h}.*"):
        if existing.stat().st_size > 0:
            return existing.name
    req_h = {"User-Agent": headers.get("User-Agent", "Mozilla/5.0"), "Referer": "https://wallstreetcn.com/"}
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers=req_h)
            with urllib.request.urlopen(req, timeout=15) as r:
                raw = r.read()
                ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if not raw:
                continue
            ext = mimetypes.guess_extension(ctype) or ""
            if ext in ("", ".jpe"):
                m = re.search(r"\.(png|jpg|jpeg|webp|gif)(?:\?|$)", url, re.I)
                ext = "." + m.group(1).lower() if m else ".jpg"
            if ext == ".jpeg":
                ext = ".jpg"
            fn = f"{h}{ext}"
            (assets_dir / fn).write_bytes(raw)
            return fn
        except Exception:
            time.sleep(0.4 * (attempt + 1))
    return None


def html_to_markdown_and_local_html(raw_html, assets_dir, headers):
    soup = BeautifulSoup(raw_html or "", "html.parser")
    # 移除无关脚本/样式/音频播放器
    for bad in soup.find_all(["script", "style", "audio", "iframe"]):
        bad.decompose()

    img_total = 0
    img_ok = 0
    img_map = {}
    for img in soup.find_all("img"):
        src = (img.get("src") or img.get("data-src") or "").strip()
        if not src:
            continue
        img_total += 1
        if src not in img_map:
            fn = download_image(src, assets_dir, headers)
            img_map[src] = fn
        fn = img_map[src]
        if fn:
            img_ok += 1
            img["src"] = f"assets/{fn}"
            for attr in ("data-src", "srcset", "data-original"):
                img.attrs.pop(attr, None)

    # 转换为干净 Markdown
    lines = []

    def render_inline(node):
        if isinstance(node, NavigableString):
            return re.sub(r"\s+", " ", str(node))
        if not isinstance(node, Tag):
            return ""
        name = node.name.lower()
        if name == "br":
            return "\n"
        if name == "img":
            src = node.get("src") or ""
            alt = (node.get("alt") or "插图").strip()
            return f"\n\n![{alt}]({src})\n\n" if src else ""
        inner = "".join(render_inline(c) for c in node.children)
        if name in ("strong", "b"):
            s = inner.strip()
            return f"**{s}**" if s else ""
        if name in ("em", "i"):
            s = inner.strip()
            return f"*{s}*" if s else ""
        if name == "a":
            href = (node.get("href") or "").strip()
            s = inner.strip()
            return f"[{s}]({href})" if (href and s) else s
        return inner

    def walk_block(parent):
        for ch in parent.children:
            if isinstance(ch, NavigableString):
                txt = str(ch).strip()
                if txt:
                    lines.append(txt)
                continue
            if not isinstance(ch, Tag):
                continue
            name = ch.name.lower()
            if name in ("h1", "h2", "h3", "h4"):
                lvl = min(4, max(2, int(name[1]) + 1))
                t = render_inline(ch).strip()
                if t:
                    lines.append(f"{'#' * lvl} {t}")
            elif name == "blockquote":
                t = render_inline(ch).strip()
                if t:
                    lines.append("\n".join(f"> {ln}" for ln in t.splitlines() if ln.strip()))
            elif name in ("ul", "ol"):
                idx = 1
                for li in ch.find_all("li", recursive=False):
                    t = render_inline(li).strip()
                    if t:
                        prefix = f"{idx}. " if name == "ol" else "- "
                        lines.append(prefix + t)
                        idx += 1
            elif name == "table":
                rows = []
                for tr in ch.find_all("tr"):
                    cells = [re.sub(r"\s+", " ", c.get_text(" ", strip=True)).replace("|", "｜") for c in tr.find_all(["th", "td"])]
                    if cells:
                        rows.append(cells)
                if rows:
                    ncols = max(len(r) for r in rows)
                    rows = [r + [""] * (ncols - len(r)) for r in rows]
                    tbl = [
                        "| " + " | ".join(rows[0]) + " |",
                        "| " + " | ".join(["---"] * ncols) + " |",
                    ] + ["| " + " | ".join(r) + " |" for r in rows[1:]]
                    lines.append("\n".join(tbl))
            elif name in ("p", "figure", "figcaption"):
                t = render_inline(ch).strip()
                if t:
                    lines.append(t)
            elif name in ("div", "section", "article"):
                # 若内部无块级子标签，直接当段落
                if not ch.find(["p", "h1", "h2", "h3", "h4", "ul", "ol", "blockquote", "table", "div", "section"]):
                    t = render_inline(ch).strip()
                    if t:
                        lines.append(t)
                else:
                    walk_block(ch)
            else:
                t = render_inline(ch).strip()
                if t:
                    lines.append(t)

    walk_block(soup)
    md_body = "\n\n".join(ln for ln in lines if ln.strip())
    md_body = re.sub(r"\n{3,}", "\n\n", md_body).strip()
    return md_body, str(soup), img_total, img_ok


def render_article_html(meta, body_html):
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(meta['title'])}</title>
<style>
body{{max-width:860px;margin:28px auto;padding:0 20px 60px;font:16px/1.8 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;color:#1f2328;background:#fff;}}
.nav{{font-size:13px;margin-bottom:18px;color:#57606a;}}
.nav a{{color:#0969da;text-decoration:none;}}
h1{{font-size:26px;line-height:1.35;margin:0 0 10px;}}
.meta{{font-size:13px;color:#57606a;border-bottom:1px solid #d8dee4;padding-bottom:12px;margin-bottom:22px;}}
.badge{{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;background:#fff8c5;color:#7d4e00;margin-right:6px;}}
.content img{{max-width:100%;height:auto;border:1px solid #e6ebf1;border-radius:6px;margin:12px 0;cursor:zoom-in;}}
.content blockquote{{margin:14px 0;padding:8px 14px;border-left:3px solid #d0d7de;color:#57606a;background:#f6f8fa;}}
.content table{{border-collapse:collapse;width:100%;margin:14px 0;font-size:14px;}}
.content th,.content td{{border:1px solid #d0d7de;padding:6px 8px;text-align:left;}}
</style>
</head>
<body>
<div class="nav"><a href="../../index.html">← 返回华尔街见闻 VIP 本地材料库</a> · <a href="article.md">查看 Markdown</a> · <a href="{html.escape(meta['url'])}" target="_blank" rel="noopener">原文链接</a></div>
<h1>{html.escape(meta['title'])}</h1>
<div class="meta">
  <span class="badge">{html.escape(meta['kind'])}</span>
  <span class="badge" style="background:#ddf4ff;color:#0550ae;">{html.escape(meta['topic'])}</span>
  日期：{html.escape(meta['display_time_bjt'])} ｜ 作者：{html.escape(meta['author'] or '—')} ｜ 字数：{meta['body_chars']} ｜ 插图：{meta['images_ok']}/{meta['images_total']} ｜ ID：{meta['id']}
</div>
<div class="content">{body_html}</div>
<script>document.querySelectorAll('.content img').forEach(i=>i.onclick=()=>window.open(i.src,'_blank'));</script>
</body>
</html>"""


def acquire_one(item, headers, existing_by_id):
    aid = str(item["id"])
    title = (item.get("title") or "").strip()
    ts = item.get("display_time") or 0
    dt = datetime.datetime.fromtimestamp(ts, BJT) if ts else None
    disp_date = dt.strftime("%Y-%m-%d") if dt else ""
    disp_bjt = dt.strftime("%Y-%m-%d %H:%M BJT") if dt else ""
    vip_type = item.get("vip_type") or ""
    author = ((item.get("author") or {}).get("display_name") or "").strip()
    url = item.get("uri") or f"https://wallstreetcn.com/articles/{aid}"
    kind, topic = classify_article(title, vip_type)

    # 若已完整保存则直接复用
    if aid in existing_by_id and existing_by_id[aid].get("status") == "complete":
        return ("skipped", existing_by_id[aid])

    try:
        res = fw.get_json(f"https://api-one-wscn.awtmt.com/apiv1/content/articles/{aid}?extract=0", headers)
    except Exception as e:
        return ("error", {"id": aid, "title": title, "error": str(e)})

    data = res.get("data") or {}
    if data.get("is_need_pay"):
        return ("locked", {
            "id": aid, "title": title, "display_date": disp_date, "display_time_bjt": disp_bjt,
            "author": author, "vip_type": vip_type, "kind": kind, "topic": topic, "url": url,
        })

    raw_html = data.get("content") or ""
    folder_name = safe_dir_name(title, aid)
    art_dir = POST_DIR / folder_name
    # 避免极少数标题冲突：若同目录已有不同 ID，附加 _ID
    if (art_dir / "metadata.json").exists():
        try:
            old = json.loads((art_dir / "metadata.json").read_text(encoding="utf-8"))
            if str(old.get("id")) != aid:
                folder_name = f"{folder_name}_{aid}"
                art_dir = POST_DIR / folder_name
        except Exception:
            pass
    assets_dir = art_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    md_body, local_html, img_total, img_ok = html_to_markdown_and_local_html(raw_html, assets_dir, headers)
    body_chars = len(re.sub(r"\s+", "", md_body))

    meta = {
        "id": aid,
        "folder": folder_name,
        "title": title,
        "author": author,
        "display_date": disp_date,
        "display_time_bjt": disp_bjt,
        "fetched_at": datetime.datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S BJT"),
        "url": url,
        "vip_type": vip_type,
        "kind": kind,
        "topic": topic,
        "body_chars": body_chars,
        "images_total": img_total,
        "images_ok": img_ok,
        "status": "complete" if (body_chars > 0 and img_ok == img_total) else "partial",
    }

    md_full = (
        f"# {title}\n\n"
        f"- 类型：{kind}｜主题：{topic}｜VIP档位：`{vip_type or 'vip'}`\n"
        f"- 日期：{disp_bjt}｜作者：{author or '—'}｜ID：`{aid}`｜插图：{img_ok}/{img_total}\n"
        f"- 原文：{url}\n\n"
        f"{md_body}\n"
    )
    (art_dir / "raw.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    (art_dir / "article.md").write_text(md_full, encoding="utf-8")
    (art_dir / "article.html").write_text(render_article_html(meta, local_html), encoding="utf-8")
    (art_dir / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return ("saved", meta)


def build_indexes(locked_list=None):
    MAINT_DIR.mkdir(parents=True, exist_ok=True)
    POST_DIR.mkdir(parents=True, exist_ok=True)

    metas = []
    for mp in sorted(POST_DIR.glob("*/metadata.json")):
        try:
            metas.append(json.loads(mp.read_text(encoding="utf-8")))
        except Exception:
            continue
    metas.sort(key=lambda x: (x.get("display_time_bjt") or "", str(x.get("id") or "")), reverse=True)

    # 合并既有 locked_skipped
    manifest_p = MAINT_DIR / "manifest.json"
    prev_locked = {}
    if manifest_p.exists():
        try:
            for lk in json.loads(manifest_p.read_text(encoding="utf-8")).get("locked_skipped") or []:
                prev_locked[str(lk["id"])] = lk
        except Exception:
            pass
    for lk in (locked_list or []):
        prev_locked[str(lk["id"])] = lk
    locked_sorted = sorted(prev_locked.values(), key=lambda x: x.get("display_time_bjt") or "", reverse=True)

    by_kind = collections.Counter(m.get("kind") for m in metas)
    by_topic = collections.Counter(m.get("topic") for m in metas)
    by_month = collections.Counter((m.get("display_date") or "")[:7] for m in metas)
    img_ok = sum(m.get("images_ok", 0) for m in metas)
    img_tot = sum(m.get("images_total", 0) for m in metas)

    manifest = {
        "updated_at": datetime.datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S BJT"),
        "total_saved": len(metas),
        "by_kind": dict(by_kind),
        "by_topic": dict(by_topic),
        "by_month": dict(sorted(by_month.items(), reverse=True)),
        "images_ok": img_ok,
        "images_total": img_tot,
        "locked_skipped_count": len(locked_sorted),
        "articles": metas,
        "locked_skipped": locked_sorted,
    }
    manifest_p.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

    # 1. 重建 CATALOG.md
    cat_lines = [
        "# 华尔街见闻 VIP 本地材料目录",
        "",
        f"已本地保存 **{len(metas)} 篇**完整全文（深度研报 {by_kind.get('深度研报',0)} 篇 · 大师课精华 {by_kind.get('大师课精华',0)} 篇 · 会员早报 {by_kind.get('会员早报',0)} 篇）；正文插图 **{img_ok}/{img_tot}**；未包含在标准 VIP 权益内的单独专栏（仅记目录）{len(locked_sorted)} 篇。",
        "",
        "[浏览器交互入口](index.html) · [使用说明](README.md)",
        "",
    ]
    topic_order = [
        "AI算力、科技与半导体",
        "全球宏观、央行与利率汇率",
        "中国宏观、A股与产业专题",
        "大宗商品、能源与电力",
        "其他深度与个股专题",
        "会员早报（日频要闻与点评）",
    ]
    for tp in topic_order:
        group = [m for m in metas if m.get("topic") == tp]
        if not group:
            continue
        cat_lines.extend([
            f"## {tp}（{len(group)} 篇）",
            "",
            "| 日期 | 类型 | 文章 | 作者 | 字数 | 图 |",
            "|---|---|---|---|---:|---:|",
        ])
        for m in group:
            enc = urllib.parse.quote(m["folder"])
            t_esc = m["title"].replace("|", "｜")
            cat_lines.append(
                f"| {m['display_date']} | {m['kind']} | [{t_esc}](SourcePost/{enc}/article.html) · [MD](SourcePost/{enc}/article.md) | {m['author'] or '—'} | {m['body_chars']} | {m['images_ok']}/{m['images_total']} |"
            )
        cat_lines.append("")
    (LIB_ROOT / "CATALOG.md").write_text("\n".join(cat_lines), encoding="utf-8")

    # 2. 重建 README.md
    readme = f"""# 华尔街见闻 VIP 本地材料库

本目录独立保存已购华尔街见闻 VIP 原文与本地插图，**不与公开免费文章库 `materials/wallstreetcn/` 混放**。

- 当前规模：**{len(metas)} 篇**（深度研报 {by_kind.get('深度研报',0)} 篇、大师课精华 {by_kind.get('大师课精华',0)} 篇、会员早报 {by_kind.get('会员早报',0)} 篇），正文插图 {img_ok}/{img_tot}。
- 浏览入口：[index.html](index.html)（支持按类型、主题、月份、作者与关键词离线筛选）｜[CATALOG.md](CATALOG.md)。
- 单篇结构沿用 `SourcePost/<文章标题>/`，内含 `article.md`（供 Agent 精读）、`article.html`（离线阅读）、`assets/`（本地图片）、`raw.json`（原件）与 `metadata.json`。

## 常用命令（在 `wt-recent` 根目录执行）

```bash
# 增量拉取（自动跳过已完整保存的文章，可调整 --since 回溯更早日期）
python3 materials/wallstreetcn_vip/维护/acquire_vip.py acquire --since 2026-10-01

# 重建目录、离线网页入口与 SQLite FTS5 全文检索库
python3 materials/wallstreetcn_vip/维护/acquire_vip.py build

# 本地全文检索（支持中文词组与英文代码）
python3 materials/wallstreetcn_vip/维护/acquire_vip.py search "循环融资"
python3 materials/wallstreetcn_vip/维护/acquire_vip.py search "沃什" --limit 20
```
"""
    (LIB_ROOT / "README.md").write_text(readme, encoding="utf-8")

    # 3. 重建离线交互浏览页 index.html
    rows_json = json.dumps([
        {
            "id": m["id"], "d": m["display_date"], "k": m["kind"], "tp": m["topic"],
            "au": m["author"] or "", "t": m["title"], "c": m["body_chars"],
            "im": f"{m['images_ok']}/{m['images_total']}", "f": urllib.parse.quote(m["folder"]),
        }
        for m in metas
    ], ensure_ascii=False)
    idx_html = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>华尔街见闻 VIP 本地材料库（{len(metas)} 篇）</title>
<style>
body{{max-width:1180px;margin:24px auto;padding:0 18px 60px;font:14px/1.6 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;color:#1f2328;background:#f8fafc;}}
h1{{margin:0 0 6px;font-size:24px;}}
.sub{{color:#57606a;margin-bottom:16px;}}
.bar{{display:flex;flex-wrap:wrap;gap:8px;background:#fff;padding:12px;border:1px solid #d8dee4;border-radius:8px;margin-bottom:14px;position:sticky;top:8px;z-index:2;}}
input,select{{padding:6px 10px;border:1px solid #d0d7de;border-radius:6px;font-size:14px;background:#fff;}}
input{{flex:1;min-width:220px;}}
table{{width:100%;border-collapse:collapse;background:#fff;border:1px solid #d8dee4;border-radius:8px;overflow:hidden;}}
th,td{{padding:8px 10px;border-bottom:1px solid #eaeef2;text-align:left;vertical-align:top;}}
th{{background:#f6f8fa;font-weight:600;white-space:nowrap;}}
a{{color:#0969da;text-decoration:none;}}
a:hover{{text-decoration:underline;}}
.tag{{display:inline-block;padding:1px 7px;border-radius:10px;font-size:12px;white-space:nowrap;}}
.k-深度研报{{background:#fff8c5;color:#7d4e00;}}
.k-会员早报{{background:#eaeef2;color:#24292f;}}
.k-大师课精华{{background:#fbefff;color:#8250df;}}
.cnt{{font-size:13px;color:#57606a;align-self:center;}}
</style>
</head>
<body>
<h1>华尔街见闻 VIP 本地材料库</h1>
<div class="sub">共本地保存 <b>{len(metas)}</b> 篇（深度研报 {by_kind.get('深度研报',0)} · 大师课精华 {by_kind.get('大师课精华',0)} · 会员早报 {by_kind.get('会员早报',0)}），插图 {img_ok}/{img_tot}，更新于 {manifest['updated_at']}。</div>
<div class="bar">
  <input id="q" placeholder="搜索标题、作者或 ID..." oninput="render()">
  <select id="kind" onchange="render()"><option value="">全部类型</option><option>深度研报</option><option>会员早报</option><option>大师课精华</option></select>
  <select id="topic" onchange="render()"><option value="">全部主题</option>{''.join(f'<option>{html.escape(t)}</option>' for t in topic_order)}</select>
  <select id="month" onchange="render()"><option value="">全部月份</option>{''.join(f'<option>{m}</option>' for m in sorted(by_month.keys(), reverse=True))}</select>
  <span class="cnt" id="cnt"></span>
</div>
<table><thead><tr><th>日期</th><th>类型</th><th>主题</th><th>标题</th><th>作者</th><th>字数</th><th>图</th><th>文件</th></tr></thead><tbody id="tb"></tbody></table>
<script>
const DATA={rows_json};
function esc(s){{return (s||'').replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]));}}
function render(){{
  const q=document.getElementById('q').value.trim().toLowerCase();
  const k=document.getElementById('kind').value;
  const tp=document.getElementById('topic').value;
  const mo=document.getElementById('month').value;
  const res=DATA.filter(r=>(!k||r.k===k)&&(!tp||r.tp===tp)&&(!mo||r.d.startsWith(mo))&&(!q||r.t.toLowerCase().includes(q)||r.au.toLowerCase().includes(q)||r.id.includes(q)));
  document.getElementById('cnt').textContent='显示 '+res.length+' / '+DATA.length+' 篇';
  document.getElementById('tb').innerHTML=res.map(r=>`<tr>
    <td style="white-space:nowrap">${{r.d}}</td>
    <td><span class="tag k-${{r.k}}">${{r.k}}</span></td>
    <td style="white-space:nowrap;font-size:12px;color:#57606a">${{esc(r.tp)}}</td>
    <td><a href="SourcePost/${{r.f}}/article.html">${{esc(r.t)}}</a></td>
    <td style="white-space:nowrap">${{esc(r.au)}}</td>
    <td style="text-align:right">${{r.c}}</td>
    <td style="text-align:right;white-space:nowrap">${{r.im}}</td>
    <td style="white-space:nowrap"><a href="SourcePost/${{r.f}}/article.md">MD</a></td>
  </tr>`).join('');
}}
render();
</script>
</body>
</html>"""
    (LIB_ROOT / "index.html").write_text(idx_html, encoding="utf-8")

    # 4. 重建 SQLite FTS5 索引
    db_path = MAINT_DIR / "library.sqlite"
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE VIRTUAL TABLE docs USING fts5(id UNINDEXED, display_date UNINDEXED, kind UNINDEXED, topic UNINDEXED, author, title, md_path UNINDEXED, body, tokenize='trigram')")
    for m in metas:
        md_p = POST_DIR / m["folder"] / "article.md"
        body = md_p.read_text(encoding="utf-8") if md_p.exists() else ""
        conn.execute(
            "INSERT INTO docs VALUES (?,?,?,?,?,?,?,?)",
            (m["id"], m["display_date"], m["kind"], m["topic"], m["author"] or "", m["title"], str(md_p.relative_to(WT_ROOT)), body),
        )
    conn.commit()
    conn.close()
    print(f"索引构建完成：{len(metas)} 篇（深度研报 {by_kind.get('深度研报',0)} / 大师课精华 {by_kind.get('大师课精华',0)} / 会员早报 {by_kind.get('会员早报',0)}），插图 {img_ok}/{img_tot} -> {LIB_ROOT / 'index.html'}")


def do_acquire(since_date, max_pages, workers):
    headers, has_cred = fw.build_headers()
    if not has_cred:
        raise SystemExit("未检测到本地 VIP 凭证，请确认 D:/Study/Tokens & API_Key/wallstreetcn.com_cookies.txt 或 .wscn_cookie 存在。")

    POST_DIR.mkdir(parents=True, exist_ok=True)
    existing_by_id = {}
    for mp in POST_DIR.glob("*/metadata.json"):
        try:
            m = json.loads(mp.read_text(encoding="utf-8"))
            existing_by_id[str(m["id"])] = m
        except Exception:
            continue

    # 分页收集目录直至 since_date
    items = {}
    cursor = ""
    for page in range(max_pages):
        url = "https://api-one-wscn.awtmt.com/apiv1/content/articles?is_priced=1&limit=20"
        if cursor:
            url += "&cursor=" + urllib.parse.quote(cursor)
        d = fw.get_json(url, headers).get("data")
        if not isinstance(d, dict):
            break
        batch = d.get("items") or []
        if not batch:
            break
        oldest = None
        for r in batch:
            aid = str(r.get("id") or "")
            ts = r.get("display_time") or 0
            dt = datetime.datetime.fromtimestamp(ts, BJT).strftime("%Y-%m-%d") if ts else ""
            if dt:
                oldest = dt if oldest is None else min(oldest, dt)
            if aid and dt >= since_date and aid not in items:
                items[aid] = r
        cursor = d.get("next_cursor") or ""
        if not cursor or (oldest and oldest < since_date):
            break

    todo = sorted(items.values(), key=lambda x: x.get("display_time") or 0, reverse=True)
    print(f"目录扫描完成（since={since_date}）：共发现 {len(todo)} 篇 VIP 条目（本地已有 {len(existing_by_id)} 篇），启动 {workers} 线程并发下载正文与插图...")

    saved = skipped = locked = errors = 0
    locked_list = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(acquire_one, it, headers, existing_by_id) for it in todo]
        for idx, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            st, info = fut.result()
            if st == "saved":
                saved += 1
            elif st == "skipped":
                skipped += 1
            elif st == "locked":
                locked += 1
                locked_list.append(info)
            else:
                errors += 1
                print(f"  [ERR] {info.get('id')} {info.get('title','')[:30]}: {info.get('error')}")
            if idx % 40 == 0 or idx == len(todo):
                print(f"  进度 {idx}/{len(todo)}：新存 {saved} / 复用 {skipped} / 单独付费跳过 {locked} / 异常 {errors}", flush=True)

    build_indexes(locked_list=locked_list)


def do_search(query, limit):
    db_path = MAINT_DIR / "library.sqlite"
    if not db_path.exists():
        raise SystemExit("索引库不存在，请先运行 build。")
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        "SELECT display_date, kind, topic, author, title, md_path FROM docs WHERE docs MATCH ? ORDER BY display_date DESC LIMIT ?",
        (query, limit),
    ).fetchall()
    conn.close()
    print(f"检索 '{query}' 命中 {len(rows)} 篇：")
    for d, k, tp, au, t, p in rows:
        print(f"  [{d}] [{k}] ({au}) {t} -> {p}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_acq = sub.add_parser("acquire", help="增量采集 VIP 正文与插图并重建索引")
    p_acq.add_argument("--since", default="2026-10-01", help="起始日期 YYYY-MM-DD（默认 2026-10-01）")
    p_acq.add_argument("--max-pages", type=int, default=80, help="最多翻页数（每页 20 篇）")
    p_acq.add_argument("--workers", type=int, default=6, help="并发下载线程数")

    sub.add_parser("build", help="从本地 SourcePost 重建目录、index.html 与 SQLite FTS5")

    p_s = sub.add_parser("search", help="本地全文检索")
    p_s.add_argument("query")
    p_s.add_argument("--limit", type=int, default=20)
    a = ap.parse_args()

    if a.cmd == "acquire":
        do_acquire(a.since, a.max_pages, a.workers)
    elif a.cmd == "build":
        build_indexes()
    elif a.cmd == "search":
        do_search(a.query, a.limit)


if __name__ == "__main__":
    main()
