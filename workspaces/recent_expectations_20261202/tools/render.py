"""渲染近期预期视图（v2）：每个节点两块——Index 参考图，加预期时间线（只记偏离预期的事件）。

用法（在 wt-recent 根目录，Python 命令前加 PYTHONUTF8=1）：
  python workspaces/recent_expectations_20261202/tools/render.py
输入：series/*.csv；jobs/out/expect/<节点>.md（偏离预期事件，由 expect_jobs.py 产生）；events/<节点>.jsonl（机构表态记录，仅作参考快照）。
输出：graph/50_recent/views/<节点>.md（给 agent 读的紧凑视图）、.full.md、.svg、events/<节点>.expect.jsonl、views/index.html、jobs/stats_v2.json。
走势图不标事件。事件和走势图暂时不结合，等预期时间线足够提炼之后再看。
"""
import datetime
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_views as bv  # noqa: E402

E = bv.e
VIEW, EVD, JOBS = bv.VIEW, bv.EVD, bv.JOBS
_sp = EVD / "short_titles.json"
SHORT = json.loads(_sp.read_text(encoding="utf-8")) if _sp.exists() else {}


def check(x):
    """数值核对：基准和实际都是数字且单位相同时，偏离方向要和数值一致。"""
    b, a, d = x.get("baseline") or {}, x.get("actual") or {}, x.get("deviation") or {}
    bn, an = bv.num(b.get("value")), bv.num(a.get("value"))
    if bn is None or an is None:
        return {"diff": None, "ok": None, "note": "定性，无法按数值核对"}
    if (b.get("unit") or "") != (a.get("unit") or ""):
        return {"diff": None, "ok": None, "note": "基准和实际单位不同，未比较"}
    diff = an - bn
    dirn = d.get("direction") or ""
    tol = abs(bn) * 0.02
    if "高于" in dirn:
        ok = diff > 0
    elif "低于" in dirn:
        ok = diff < 0
    elif "符合" in dirn:
        ok = abs(diff) <= tol
    else:
        ok = None
    return {"diff": diff, "ok": ok, "note": ""}


def load_expect(node):
    p = JOBS / "out" / "expect" / f"{node}.md"
    recs = []
    if p.exists():
        for blk in re.findall(r"```jsonl\s*\n(.*?)```", p.read_text(encoding="utf-8"), re.S):
            for line in blk.splitlines():
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    x = json.loads(line)
                except Exception:
                    continue
                x["node"] = node
                x["key"] = f"{node}|{x.get('date')}|{(x.get('event') or '')[:24]}"
                sh = SHORT.get(x["key"]) or {}
                for fld in ("title", "gist", "after_label"):
                    if not x.get(fld) and sh.get(fld):
                        x[fld] = sh[fld]
                for key in ("baseline", "after"):
                    s = (x.get(key) or {}).get("source") or {}
                    backed = bool(s.get("opened")) and bool(s.get("url")) and s["url"] in bv.acts_text("expect", node)
                    x[key + "_backed"] = backed
                    x[key + "_level"] = bv.level_of(s.get("url"), backed)
                x["check"] = check(x)
                recs.append(x)
    recs.sort(key=lambda r: (r.get("date") or "", r.get("event") or ""))
    EVD.mkdir(parents=True, exist_ok=True)
    (EVD / f"{node}.expect.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in recs) + ("\n" if recs else ""), encoding="utf-8")
    return recs


def fv(v, unit):
    if v is None:
        return "未取得"
    n = bv.num(v)
    s = f"{n:g}" if n is not None else str(v)
    return s + (f" {unit}" if unit else "")


def src_md(s, level):
    s = s or {}
    return f"{bv.mdl(s.get('publisher') or '来源', s.get('url'))}（{level}）" if s.get("url") else "来源未取得"


def src_html(s, level):
    s = s or {}
    return f"{bv.hl(s.get('publisher') or '来源', s.get('url'))}（{E(level)}）" if s.get("url") else "来源未取得"


def dev_text(x):
    d = x.get("deviation") or {}
    t = d.get("direction") or ""
    if d.get("size") is not None:
        t += f" {fv(d.get('size'), d.get('unit'))}"
    return t


def check_text(x):
    c = x["check"]
    if c["ok"] is True:
        return "数值核对一致"
    if c["ok"] is False:
        return "⚠ 方向与数值不一致，待核"
    return c["note"] if c["diff"] is None else ""


def event_md(x):
    b, a, d, f = x.get("baseline") or {}, x.get("actual") or {}, x.get("deviation") or {}, x.get("after") or {}
    tag = "保持" if x.get("status") == "保持" else "偏离"
    out = [f"### {(x.get('date') or '')[5:]}｜{tag}·{d.get('direction') or ''}｜{x.get('kind') or ''}", "", f"{x.get('event') or ''}（{x.get('holder') or ''}）", "",
           f"- 事前预期（{b.get('type') or ''}，{b.get('as_of') or ''}）：{b.get('what') or ''}：{fv(b.get('value'), b.get('unit'))}｜{src_md(b.get('source'), x['baseline_level'])}",
           f"- 实际：{a.get('what') or ''}：{fv(a.get('value'), a.get('unit'))}",
           f"- 偏离：{dev_text(x)}。{d.get('note') or ''}" + (f"（{check_text(x)}）" if check_text(x) else ""),
           f"- 之后预期（{f.get('as_of') or ''}）：{f.get('what') or ''}：{fv(f.get('value'), f.get('unit'))}｜{src_md(f.get('source'), x['after_level'])}", ""]
    return "\n".join(out)


def event_html(x):
    b, a, d, f = x.get("baseline") or {}, x.get("actual") or {}, x.get("deviation") or {}, x.get("after") or {}
    keep = x.get("status") == "保持"
    dirn = d.get("direction") or ""
    cls = "keep" if keep else ("up" if "高于" in dirn else "down" if "低于" in dirn else "mix")
    ct = check_text(x)
    warn = ' <span class="warn">' + E(ct) + "</span>" if x["check"]["ok"] is False else ""
    return (f'<article class="ex {cls}"><header><span class="d">{E((x.get("date") or "")[5:])}</span><span class="tag">{"保持" if keep else "偏离"}·{E(dirn)}</span>'
            f'<span class="k">{E(x.get("kind"))}</span><b>{E(x.get("event"))}</b></header>'
            f'<div class="tri"><div><h4>事前预期<small>{E(b.get("type"))}｜{E(b.get("as_of"))}</small></h4><p>{E(b.get("what"))}</p><p class="v">{E(fv(b.get("value"), b.get("unit")))}</p><p class="s">{src_html(b.get("source"), x["baseline_level"])}</p></div>'
            f'<div class="ar">→</div><div><h4>实际</h4><p>{E(a.get("what"))}</p><p class="v">{E(fv(a.get("value"), a.get("unit")))}</p></div>'
            f'<div class="ar">→</div><div><h4>之后预期<small>{E(f.get("as_of"))}</small></h4><p>{E(f.get("what"))}</p><p class="v">{E(fv(f.get("value"), f.get("unit")))}</p><p class="s">{src_html(f.get("source"), x["after_level"])}</p></div></div>'
            f'<p class="n">偏离：{E(dev_text(x))}。{E(d.get("note"))}{warn}</p></article>')


def short_unit(u):
    return re.split(r"[（(]", u or "")[0].strip()


def cn(v, unit):
    """数值转成快讯的写法：百万→万，十亿→亿，1 万人以上写万人。返回 (数字字符串或 None, 单位)。"""
    n = bv.num(v)
    u = short_unit(unit)
    if n is None:
        return None, u
    if u.startswith("十亿"):
        n, u = n * 10, "亿" + u[2:]
    elif u.startswith("百万"):
        n, u = n * 100, "万" + u[2:]
    elif u == "人" and abs(n) >= 10000:
        n, u = n / 10000, "万人"
    if u.startswith("万") and abs(n) >= 10000:
        n, u = n / 10000, "亿" + u[1:]
    return (f"{n:,.0f}" if abs(n) >= 1000 else f"{n:.4g}"), u


def fmt(v, unit):
    s, u = cn(v, unit)
    return "—" if s is None else s + u


def arrow(x):
    d = ((x.get("deviation") or {}).get("direction") or "")
    return "▲" if "高于" in d else "▼" if "低于" in d else "＝" if "符合" in d else "◆"


def dev_disp(x):
    c = x["check"]
    if c["diff"] is None:
        return None
    s, u = cn(abs(c["diff"]), (x.get("baseline") or {}).get("unit"))
    if u == "%":
        u = "个百分点"
    sign = "+" if c["diff"] > 0 else "−" if c["diff"] < 0 else "±"
    return f"{sign}{s}{u}"


def head_title(x):
    t = x.get("title") or ((x.get("event") or "")[:26])
    return re.sub(r"\s*[（(][^）)]*[）)]\s*$", "", t) if x["check"]["diff"] is not None else t  # 数值已带单位，标题里的单位括号去掉


BASE_LABEL = {"共识预测": "预测", "市场隐含": "市场隐含", "此前指引": "此前指引", "前日定价": "前日定价"}


def flash_cells(x):
    b, a, f = x.get("baseline") or {}, x.get("actual") or {}, x.get("after") or {}
    cells = []
    if x["check"]["diff"] is not None:
        cells += [("今值", fmt(a.get("value"), a.get("unit")), ""), (BASE_LABEL.get(b.get("type"), "预期"), fmt(b.get("value"), b.get("unit")), ""),
                  ("偏离", f"{arrow(x)} {dev_disp(x)}", "dv")]
    else:
        cells.append(("概括", x.get("gist") or "", "gist"))
    if f.get("value") is not None:
        cells.append((x.get("after_label") or "之后预期", fmt(f.get("value"), f.get("unit")), ""))
    return cells


def flash_html(x):
    keep = x.get("status") == "保持"
    dirn = (x.get("deviation") or {}).get("direction") or ""
    cls = "keep" if keep else ("up" if "高于" in dirn else "down" if "低于" in dirn else "mix")
    cells = "".join(f'<div class="{c}"><small>{E(l)}</small><b>{E(v)}</b></div>' for l, v, c in flash_cells(x))
    warn = ' <span class="warn">⚠ 方向与数值不一致</span>' if x["check"]["ok"] is False else ""
    return (f'<article class="fl {cls}"><div class="fl-h"><span class="fl-d">{E((x.get("date") or "")[5:])}</span><span class="fl-k">{E(x.get("kind"))}</span>'
            f'<span class="fl-t">{"保持" if keep else "偏离"}·{arrow(x)}{E(dirn)}</span></div><div class="fl-title">{E(head_title(x))}{warn}</div>'
            f'<div class="fl-nums">{cells}</div><details class="fl-more"><summary>展开详情</summary>{event_html(x)}</details></article>')


def flash_md(x):
    f = x.get("after") or {}
    nums = ""
    if x["check"]["diff"] is not None:
        a, b = x.get("actual") or {}, x.get("baseline") or {}
        nums = f"今值 {fmt(a.get('value'), a.get('unit'))}，{BASE_LABEL.get(b.get('type'), '预期')} {fmt(b.get('value'), b.get('unit'))}，偏离 {dev_disp(x)}"
    else:
        nums = x.get("gist") or ""
    aft = f"｜之后：{x.get('after_label') or '之后预期'} {fmt(f.get('value'), f.get('unit'))}" if f.get("value") is not None else ""
    d = (x.get("deviation") or {}).get("direction") or ""
    return f"- {(x.get('date') or '')[5:]}｜{'保持' if x.get('status') == '保持' else '偏离'}{arrow(x)}{d}｜{x.get('kind') or ''}｜**{head_title(x)}**：{nums}{aft}"


def snapshot(node, led):
    """预测者快照：每个“谁×指标×期限”的最新一条，只取主预期变量，最多 10 条。参考材料，不是预期变化。"""
    latest = {}
    for r in led:
        if bv.num(r["now"]) is not None and re.search(bv.KEY.get(node, "."), str(r["metric"])):
            latest[(str(r["holder"]), str(r["metric"]), str(r["horizon"] or ""))] = r
    return sorted(latest.values(), key=lambda r: r["date"] or "", reverse=True)[:10]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    VIEW.mkdir(parents=True, exist_ok=True)
    evs, _ = bv.load_events()
    cards, stats, toc = [], {}, []
    for node, (csids, mode, msids) in bv.NODES.items():
        exs = load_expect(node)
        recs = bv.load_node_records(node)
        led = [r for r in bv.ledger([], recs) if bv.num(r["now"]) is not None]
        snap = snapshot(node, led)
        mine = [ev for ev in evs if any(bv.matches(ev, s) for s in msids)]
        svg = bv.svg_chart(node, csids, mode, [], [], legend="参考：锚定指标日线，浅色底为过去一个月。图上不标事件。") if csids else ""
        for old in (VIEW / f"{node}.svg", VIEW / f"{node}.forecast.svg"):
            if old.exists():
                old.unlink()
        if svg:
            (VIEW / f"{node}.svg").write_text(svg, encoding="utf-8")
        s_all = bv.series(csids[0]) if csids else []
        w = [v for d, v in s_all if d >= bv.WSTART]
        chg = (w[-1] / w[0] - 1) * 100 if w else None
        anchors = "、".join(bv.NAME.get(s, s) for s in csids) or "无日频价格锚点"
        n_dev = sum(1 for x in exs if x.get("status") != "保持")
        n_keep = len(exs) - n_dev
        bad = sum(1 for x in exs if x["check"]["ok"] is False)
        num_checked = sum(1 for x in exs if x["check"]["ok"] is not None)
        stats[node] = {"deviations": n_dev, "maintained": n_keep, "numeric_checked": num_checked, "direction_mismatch": bad,
                       "baseline_levels": {k: sum(1 for x in exs if x["baseline_level"] == k) for k in ("一手", "转述", "聚合")},
                       "baseline_backed": sum(1 for x in exs if x["baseline_backed"]), "snapshot_rows": len(snap)}
        # ---- md：紧凑视图 ----
        rows = ["| 日期 | 收盘 | 日变动 |", "|---|---|---|"]
        s0 = s_all[-11:]
        for (da, va), (db, vb) in zip(s0, s0[1:]):
            c = (vb - va) * 100 if csids and csids[0] in bv.BP else (vb / va - 1) * 100
            rows.append(f"| {db} | {vb:g} | {c:+.1f}{'bp' if csids and csids[0] in bv.BP else '%'} |")
        latest_after = []
        for x in reversed(exs):
            f = x.get("after") or {}
            if f.get("what") and len(latest_after) < 6:
                latest_after.append(f"- {x.get('holder') or ''}：{f.get('what')}：{fv(f.get('value'), f.get('unit'))}（{f.get('as_of') or ''}，{x['after_level']}）")
        head = (f"---\nid: RXV-{node}\ntype: recent_expectations_view\ntitle: {node}：近期预期\nas_of: {bv.END}\ngenerated: true\n---\n\n# {node}：近期预期\n\n"
                f"生成文件，不要手改。区域分两块：参考走势和预期时间线。预期变化指相对事前预期基准的偏离，不是数值变化；机构改目标价不算。\n\n")
        price = ((f"## 参考走势：{anchors}（最近 10 个交易日）\n\n" + "\n".join(rows) + f"\n\n曲线：[{node}.svg]({node}.svg)\n\n") if csids else "## 参考走势\n\n没有日频价格锚点。\n\n")
        tl = (f"## 预期时间线：偏离预期的事件（近一个月，最新在前；每条的事前预期、实际、之后预期和来源见 [{node}.full.md]({node}.full.md)）\n\n"
              + ("\n".join(flash_md(x) for x in reversed(exs)) if exs else "暂无记录。") + "\n\n")
        tl_full = "## 预期时间线详情\n\n" + ("\n".join(event_md(x) for x in exs) if exs else "暂无记录。\n") + "\n"
        cur = ""
        snap_md = ["## 预测者快照（参考，不是预期变化）", "", "每个“谁×指标×期限”取最新一条。机构调整预测多是价格走了之后的跟随，只作参考。", "",
                   "| 日期 | 谁 | 指标 | 数值 | 期限 | 级别 |", "|---|---|---|---|---|---|"]
        snap_md += [f"| {(r['date'] or '')[5:10]} | {r['holder']} | {r['metric']} | {r['now']} {r['unit'] or ''} | {r['horizon'] or ''} | {r['level']} |" for r in snap]
        compact = head + price + tl + ("\n".join(snap_md) + "\n" if snap else "")
        (VIEW / f"{node}.md").write_text(compact, encoding="utf-8")
        # ---- md：完整视图 ----
        led_md = ["| 日期 | 谁 | 指标 | 前值→现值 | 期限 | 级别 | 来源 |", "|---|---|---|---|---|---|---|"]
        led_md += [f"| {(r['date'] or '')[5:10]} | {r['holder']} | {r['metric']} | {r['prior'] if r['prior'] is not None else '?'}→{r['now']} {r['unit'] or ''} | {r['horizon'] or ''} | {r['level']} | {bv.mdl(r['publisher'] or '来源', r['url'])} |" for r in led]
        news_md = [f"- {ev['day'][5:]}｜{ev.get('headline', '')}（{ev['level']}）" for ev in mine]
        full = (compact + "\n" + tl_full + "\n## 附录一：机构和市场的表态记录（原始材料，不等于预期变化）\n\n" + "\n".join(led_md) +
                "\n\n## 附录二：收集到的新闻线索（逐日调研，不等于预期变化）\n\n" + ("\n".join(news_md) if news_md else "暂无。") + "\n")
        (VIEW / f"{node}.full.md").write_text(full.replace(f"id: RXV-{node}", f"id: RXVF-{node}"), encoding="utf-8")
        # ---- html ----
        snap_rows = "".join(f'<tr><td class="nw">{E((r["date"] or "")[5:10])}</td><td>{E(r["holder"])}</td><td>{E(r["metric"])}</td><td>{E(r["now"])} {E(r["unit"])}</td><td>{E(r["horizon"])}</td><td class="nw">{E(r["level"])}</td></tr>' for r in snap)
        chg_t = f"；窗口内变动 {chg:+.1f}%" if chg is not None else ""
        cards.append(
            f'<section class="card" id="n{len(cards)}"><h2>{E(node)}</h2><p class="meta">参考指标：{E(anchors)}{chg_t}</p>{svg}'
            f'<h3>预期时间线<small>偏离预期的事件 {n_dev} 个，保持 {n_keep} 个</small></h3>'
            + ("".join(flash_html(x) for x in reversed(exs)) if exs else '<p class="meta">暂无记录。</p>')
            + (f'<details><summary>预测者快照（参考，{len(snap)} 条，点开）</summary><table><tr><th>日期</th><th>谁</th><th>指标</th><th>数值</th><th>期限</th><th>级别</th></tr>{snap_rows}</table></details>' if snap else "")
            + "</section>")
        toc.append(f'<a href="#n{len(cards) - 1}">{E(node)}（{n_dev}）</a>')
    css = ("""<style>:root{--bg:#fbfaf7;--fg:#222;--mut:#777;--line:#ddd;--card:#fff;--up:#c0392b;--down:#1b7a3a;--mix:#b8860b;--keep:#888}
@media (prefers-color-scheme:dark){:root{--bg:#17171a;--fg:#e6e3dc;--mut:#9a9a9a;--line:#33343a;--card:#1e1f24;--up:#ff8a80;--down:#7fdc9a;--mix:#ffc766;--keep:#9aa0aa}}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.65 -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}main{max-width:62rem;margin:0 auto;padding:1.5rem 16px 4rem}
h1{font-size:1.4rem}h2{font-size:1.15rem;margin:.2rem 0}h3{font-size:1rem;margin:1rem 0 .4rem}h3 small{color:var(--mut);font-weight:400;margin-left:.6rem}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:.8rem 1rem;margin:1.2rem 0}.meta{color:var(--mut);font-size:.88rem;margin:.2rem 0 .5rem}.box{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:.7rem 1rem;margin:.8rem 0}
.toc a{display:inline-block;margin:.15rem .6rem .15rem 0;color:inherit}svg{width:100%;height:auto}
.ex{border-left:4px solid var(--keep);padding:.4rem .7rem;margin:.7rem 0;background:rgba(127,127,127,.06);border-radius:0 6px 6px 0}.ex.up{border-color:var(--up)}.ex.down{border-color:var(--down)}.ex.mix{border-color:var(--mix)}
.ex header{display:flex;flex-wrap:wrap;gap:.5rem;align-items:baseline}.ex .d{font-weight:600}.ex .tag{font-size:.8rem;padding:0 .4rem;border:1px solid var(--line);border-radius:3px}.ex .k{color:var(--mut);font-size:.85rem}
.tri{display:grid;grid-template-columns:1fr auto 1fr auto 1fr;gap:.5rem;margin:.4rem 0}.tri h4{margin:0;font-size:.8rem;color:var(--mut)}.tri h4 small{margin-left:.4rem;font-weight:400}.tri p{margin:.1rem 0}.tri .v{font-weight:600}.tri .s{font-size:.8rem;color:var(--mut)}.ar{align-self:center;color:var(--mut)}
@media (max-width:640px){.tri{grid-template-columns:1fr}.ar{display:none}}
.fl{border-top:1px solid var(--line);padding:.75rem 0}.fl-h{display:flex;gap:.6rem;align-items:center;font-size:.85rem;color:var(--mut)}.fl-d{font-weight:600;color:var(--fg)}
.fl-k{padding:0 .4rem;border:1px solid var(--line);border-radius:3px}.fl-t{margin-left:auto}.fl.up .fl-t,.fl.up .dv b{color:var(--up)}.fl.down .fl-t,.fl.down .dv b{color:var(--down)}.fl.mix .fl-t{color:var(--mix)}
.fl-title{font-size:1.05rem;font-weight:700;margin:.25rem 0 .5rem}.fl-nums{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:.4rem .9rem}@media (max-width:640px){.fl-nums{grid-template-columns:repeat(2,minmax(0,1fr))}}
.fl-nums small{display:block;color:var(--mut);font-size:.75rem}.fl-nums b{font-size:1.05rem}.fl-nums .gist{grid-column:1/-1}.fl-nums .gist b{font-weight:500;font-size:.95rem}
.fl-more summary{display:inline-block;margin-top:.55rem;padding:.25rem .9rem;border-radius:6px;background:rgba(80,140,230,.14);color:#4f8fe8;font-size:.88rem;list-style:none}
.fl-more summary::-webkit-details-marker{display:none}.fl-more summary::after{content:" ›"}.fl-more[open] summary::after{content:" ‹"}.fl-more .ex{margin-top:.6rem}
.n{margin:.2rem 0;font-size:.9rem}.warn{color:var(--up)}table{border-collapse:collapse;width:100%;font-size:.86rem}th,td{border-bottom:1px solid var(--line);padding:.3rem .4rem;text-align:left;vertical-align:top}.nw{white-space:nowrap}summary{cursor:pointer;color:var(--mut);margin:.4rem 0}a{color:inherit}</style>""")
    intro = ('<div class="box"><b>怎么读这个页面。</b>每个节点两块：上面是参考走势（只作参考，不标事件，也不求解释或预测准确）；下面是预期时间线。'
             '<b>预期变化不是数字变化。</b>市场一直在预测，大多数新闻只是符合预期、早已定价；只有新信息相对于<b>事前的预期基准</b>（共识预测、市场隐含、官方或公司此前的指引）出现偏离，才会改变预期。'
             '例：非农前值 10.0，专家预测 12.0，实际 14.0。10→12 是已定价的预测，14 高于预测 12 才是偏离。所以时间线像新闻快讯：每条一行标题，加今值、预测和偏离；点“展开详情”才看事前预期、实际、之后预期和来源。最新在前。'
             '机构调整目标价多是价格走了之后的跟随，不算预期变化，放在折叠的“预测者快照”里作参考。</div>')
    page = (f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>近期预期</title>{css}</head><body><main>'
            f'<h1>近期预期</h1><p class="meta">数据截至 {bv.END}。事件由 Codex 联网调研、经脚本核对数值方向并抽查；级别：一手＝官方原文，转述＝读到页面的媒体，聚合＝只见摘要。</p>{intro}'
            f'<p class="toc">{"".join(toc)}</p>{"".join(cards)}</main></body></html>')
    (VIEW / "index.html").write_text(page, encoding="utf-8")
    (JOBS / "stats_v2.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    tot = sum(v["deviations"] for v in stats.values())
    print(f"节点 {len(stats)}；偏离事件共 {tot}；方向与数值不一致 {sum(v['direction_mismatch'] for v in stats.values())}")
    for n, v in stats.items():
        print(f"  {n[:10]:12} 偏离{v['deviations']:3} 保持{v['maintained']:2} 数值核对{v['numeric_checked']:3} 不一致{v['direction_mismatch']} 基准级别{v['baseline_levels']}")


if __name__ == "__main__":
    main()
