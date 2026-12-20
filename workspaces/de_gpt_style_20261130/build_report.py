"""生成去GPT味改写的增量报告：对比Git基线与当前文件，按REPORT_STANDARD标色。

用法（在仓库根目录）：
  PYTHONUTF8=1 python workspaces/de_gpt_style_20261130/build_report.py \
      <基线提交> <输出html> <标题> <文件1> [文件2 ...] [--boss <HTML片段>]

--boss：插在标题下方的片段，放给用户看的精简页（改动典型、要用户做的对比）和验收记录。

橙色：改写后的文字；红色：删除或替换前的原文（单列、默认折叠）；绿色：新增段落；原色：保留内容。
只展示发生变化的段落，未变段落只统计数量。正文Markdown本身不加标记。
"""
import difflib
import html
import re
import subprocess
import sys
from pathlib import Path

PATTERNS = [
    r"(不能|不应|不宜|不可|无法)(被)?(简单)?(解释|理解|视为|看作|等同|归因|据此)",
    r"(不代表|并不代表|不意味着|并不意味着|不等于|并不等于|不等同于|并不等同于|不能等同)",
    r"(并非|不是)[^。；\n]{0,40}(而是|而应)",
    r"(不构成|不能据此|不足以|并不构成)",
]


def hits(text):
    return sum(len(re.findall(p, text)) for p in PATTERNS)


def git_show(rev, path):
    out = subprocess.run(["git", "show", f"{rev}:{path}"], capture_output=True, check=True).stdout
    return out.decode("utf-8").replace("\r\n", "\n")


def esc(s):
    return html.escape(s, quote=False)


def char_diff(old, new):
    """返回(新行html, 旧行html)。新行里改写处橙色，删除处留红色标记；旧行里被改动处红色。"""
    split = lambda s: re.findall(r"[^，；。：]+[，；。：]?|[，；。：]", s)
    ot, nt = split(old), split(new)
    sm = difflib.SequenceMatcher(None, ot, nt, autojunk=False)
    n_html, o_html = [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        o, n = esc("".join(ot[i1:i2])), esc("".join(nt[j1:j2]))
        if tag == "equal":
            n_html.append(n)
            o_html.append(o)
        elif tag == "replace":
            n_html.append(f'<mark class="rw">{n}</mark>')
            o_html.append(f'<del class="rm">{o}</del>')
        elif tag == "delete":
            n_html.append('<span class="dm" title="此处删除">⌫</span>')
            o_html.append(f'<del class="rm">{o}</del>')
        else:  # insert
            n_html.append(f'<mark class="rw">{n}</mark>')
    return "".join(n_html), "".join(o_html)


def changed_blocks(old, new):
    """按行对比，返回[(章节标题, 类型, 旧行, 新行)]与未变行数。"""
    ol, nl = old.split("\n"), new.split("\n")
    sm = difflib.SequenceMatcher(None, ol, nl, autojunk=False)
    heading_of = []
    cur = "（文件头部）"
    for line in nl:
        if line.startswith("#"):
            cur = line.lstrip("#").strip()
        heading_of.append(cur)
    blocks, same = [], 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            same += i2 - i1
            continue
        head = heading_of[min(j1, len(nl) - 1)] if nl else ""
        if tag == "replace" and (i2 - i1) == (j2 - j1):
            for k in range(i2 - i1):
                blocks.append((head, "rewrite", ol[i1 + k], nl[j1 + k]))
        else:
            for k in range(i1, i2):
                blocks.append((head, "delete", ol[k], ""))
            for k in range(j1, j2):
                blocks.append((head, "add", "", nl[k]))
    return blocks, same


CSS = """
:root{--bg:#fbfaf7;--fg:#222;--mut:#777;--line:#ddd;--rw:#b85c00;--rwbg:#fff0dc;--rm:#b3261e;--rmbg:#fde8e6;--ad:#1b7a3a;--adbg:#e3f5e8;--card:#fff}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#17171a;--fg:#e6e3dc;--mut:#9a9a9a;--line:#33343a;--rw:#ffb066;--rwbg:#3a2a14;--rm:#ff8a80;--rmbg:#3a1c1a;--ad:#7fdc9a;--adbg:#17301f;--card:#1e1f24}}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.75 -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
main{max-width:56rem;margin:0 auto;padding:1.5rem 16px 4rem}
h1{font-size:1.5rem;margin:.2rem 0 .6rem}h2{font-size:1.2rem;margin:2.2rem 0 .4rem;border-top:1px solid var(--line);padding-top:1rem}
.meta,.sec{color:var(--mut);font-size:.9rem}.sec{margin:1rem 0 .2rem}
.legend span{display:inline-block;padding:0 .5em;margin-right:.6em;border-radius:3px}
.l-rw{background:var(--rwbg);color:var(--rw)}.l-rm{background:var(--rmbg);color:var(--rm);text-decoration:line-through}.l-ad{background:var(--adbg);color:var(--ad)}
table{border-collapse:collapse;width:100%;font-size:.92rem;margin:.6rem 0}th,td{border-bottom:1px solid var(--line);padding:.35rem .5rem;text-align:left}
p.para{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:.6rem .8rem;margin:.3rem 0;white-space:pre-wrap;word-break:break-word}
mark.rw{background:var(--rwbg);color:var(--rw);padding:0 1px}del.rm{background:var(--rmbg);color:var(--rm)}
.dm{color:var(--rm);font-weight:bold;padding:0 2px}.add{background:var(--adbg);color:var(--ad)}
details{margin:.1rem 0 .8rem}summary{cursor:pointer;color:var(--rm);font-size:.88rem}
details p.para{opacity:.9}
.boss{background:var(--card);border:2px solid var(--rw);border-radius:8px;padding:.2rem 1rem 1rem;margin:.8rem 0 2rem}
.boss h2{border-top:0;padding-top:0;margin-top:1rem}.boss h3{font-size:1.02rem;margin:1.3rem 0 .2rem}
.boss td,.boss th{vertical-align:top}.boss ol{margin:.3rem 0;padding-left:1.4rem}
"""


def main():
    args = sys.argv[1:]
    boss = ""
    if "--boss" in args:
        i = args.index("--boss")
        boss = Path(args[i + 1]).read_text(encoding="utf-8")
        del args[i:i + 2]
    if len(args) < 4:
        print(__doc__)
        sys.exit(1)
    rev, out, title, files = args[0], Path(args[1]), args[2], args[3:]
    rows, body = [], []
    for f in files:
        old = git_show(rev, f)
        new = Path(f).read_text(encoding="utf-8").replace("\r\n", "\n")
        blocks, same = changed_blocks(old, new)
        n_rw = sum(1 for b in blocks if b[1] == "rewrite")
        n_del = sum(1 for b in blocks if b[1] == "delete")
        n_add = sum(1 for b in blocks if b[1] == "add")
        rows.append((f, hits(old), hits(new), n_rw, n_del, n_add, same))
        body.append(f'<h2>{esc(Path(f).stem)}</h2><div class="meta">{esc(f)} · 改写{n_rw}段、删除{n_del}段、新增{n_add}段；其余{same}行未变</div>')
        last = None
        for head, kind, o, n in blocks:
            if head != last:
                body.append(f'<div class="sec">{esc(head)}</div>')
                last = head
            if kind == "rewrite":
                nh, oh = char_diff(o, n)
                body.append(f'<p class="para">{nh}</p><details><summary>改写前原文</summary><p class="para">{oh}</p></details>')
            elif kind == "delete":
                body.append(f'<details open><summary>整段删除</summary><p class="para"><del class="rm">{esc(o)}</del></p></details>')
            else:
                body.append(f'<p class="para add">{esc(n)}</p>')
    trs = "".join(
        f"<tr><td>{esc(Path(f).stem)}</td><td>{a}→{b}</td><td>{rw}</td><td>{d}</td><td>{ad}</td></tr>"
        for f, a, b, rw, d, ad, _ in rows
    )
    ta, tb = sum(r[1] for r in rows), sum(r[2] for r in rows)
    doc = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title><style>{CSS}</style></head><body><main>
<h1>{esc(title)}</h1>
{boss}
<div class="meta">基线：Git提交 <code>{esc(rev)}</code>；对比对象为当前工作文件。只展示变化的段落。</div>
<p class="legend"><span class="l-ad">绿色：新增段落</span><span class="l-rw">橙色：改写后的文字</span><span class="l-rm">红色：删除或替换前的原文（默认折叠；整段删除时展开）</span>原色：保留内容。<span class="dm">⌫</span>标记新文中删除了一处文字。</p>
<table><tr><th>页面</th><th>空否定句式命中数</th><th>改写段</th><th>删除段</th><th>新增段</th></tr>{trs}
<tr><th>合计</th><th>{ta}→{tb}</th><th></th><th></th><th></th></tr></table>
<p class="meta">命中数用正则统计“不能解释为／不代表／并非…而是／不构成”四类句式，只作粗略参考；是否删改按逐句判断：有实际区分作用的否定保留，空洞的收尾免责、稻草人式对比、否定式小标题改写为正面表述或删除。元数据只改了<code>updated</code>。</p>
{''.join(body)}
</main></body></html>"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding="utf-8")
    print("wrote", out, len(doc))


if __name__ == "__main__":
    main()
