"""验收辅助：按句对比基线与当前页面，只列变化的句子，并标出可疑处。

用法（仓库根目录）：
  PYTHONUTF8=1 python workspaces/de_gpt_style_20261130/review_aid.py <基线> <页面1> [页面2 ...]

输出：
  -旧句 / +新句   改写；⚠表示新句含常见弱化词（取决于、另行、分属、而非等）
  ~删除           整句删除；⚠表示被删句不含否定词或含数字、链接（可能丢事实）
  ~新增           新增整句（几乎都应是错误）
只是帮人聚焦，不做判断，不修改文件。
"""
import difflib
import re
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8")
NEG = re.compile(r"不|非|未|无|没|勿|别|难以|否|仅")
WEAK = re.compile(r"取决于|可以同时|可以并存|另行|区别看待|分别对应|而非|仅作|只作|应避免|分属|分开|需核对|需区分|需要区分|本次未|未评估|未取得")
FACT = re.compile(r"\d|\]\(|http")


def sents(t):
    return [s.strip() for s in re.split(r"(?<=[。！？；\n])", t) if s.strip()]


def main():
    args = sys.argv[1:]
    outdir = None
    if "--out" in args:  # --out <目录>：每页写一个编号文件，页面清单用 --list <文件>
        i = args.index("--out")
        outdir = args[i + 1]
        del args[i:i + 2]
    if "--list" in args:
        i = args.index("--list")
        lst = [l.strip() for l in open(args[i + 1], encoding="utf-8") if l.strip()]
        del args[i:i + 2]
        args += lst
    base, files = args[0], args[1:]
    if outdir:
        import io
        import os
        os.makedirs(outdir, exist_ok=True)
        real = sys.stdout
        for n, f in enumerate(files, 1):
            sys.stdout = io.StringIO()
            one(base, f)
            text = sys.stdout.getvalue()
            sys.stdout = real
            open(os.path.join(outdir, f"{n:02d}.txt"), "w", encoding="utf-8").write(text)
            print(n, len(text), f)
        return
    for f in files:
        one(base, f)


def one(base, f):
    if True:
        old = subprocess.run(["git", "show", f"{base}:{f}"], capture_output=True).stdout.decode("utf-8").replace("\r\n", "\n")
        new = open(f, encoding="utf-8").read().replace("\r\n", "\n")
        a, b = sents(old), sents(new)
        sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
        out = []
        quiet = 0
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                continue
            olds, news = a[i1:i2], b[j1:j2]
            if any(s.startswith("updated:") for s in olds + news):
                continue
            if tag == "replace":
                for o in olds:
                    out.append("-" + o)
                for n in news:
                    out.append("+" + ("⚠" if WEAK.search(n) else "") + n)
            elif tag == "delete":
                for o in olds:
                    if NEG.search(o) and not FACT.search(o):
                        quiet += 1  # 含否定词、无数字链接的整句删除，只计数
                        continue
                    out.append("~删除⚠ " + o)
            else:
                for n in news:
                    out.append("~新增 " + n)
        print(f"\n===== {f}（列出{len(out)}行；另有{quiet}句纯否定整句删除未列）=====")
        print("\n".join(out))


main()
