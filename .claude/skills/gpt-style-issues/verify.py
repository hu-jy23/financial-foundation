"""校验去GPT味改写没有动到事实和结构。改完一页后运行。

用法（在仓库根目录）：
    python .claude/skills/gpt-style-issues/verify.py 页面路径 [--base 提交]
默认与HEAD比较。批次的基线提交写在workspaces/de_gpt_style_*/README.md里。

检查项：
  FAIL  YAML里除updated外的字段变了
  FAIL  新增了基线里没有的数字
  FAIL  表格行数或每行列数变了，或出现新的空单元格、空列表项
  FAIL  某个否定词的出现次数比基线多（改写时引入了新的否定）
  WARN  数字、链接减少：逐条列出所在原句，确认它们在被删的句子里
  WARN  改写后的句子比原句更长（改写应当是删，不是写新句子）
  INFO  命中数A/B前后对比、标题变化、整句消失清单（逐句过一遍）

退出码：有FAIL为1，否则0。FAIL要么修，要么在回报里写明理由，不能忽略。
"""
import difflib
import importlib.util
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("scan", HERE / "scan.py")
scan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scan)

NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
LINK = re.compile(r"\]\(([^)]*)\)")
SPLIT = re.compile(r"(?<=[。；！？\n])")


def read_base(rev, path):
    p = str(path).replace("\\", "/")
    out = subprocess.run(["git", "show", f"{rev}:{p}"], capture_output=True)
    if out.returncode:
        sys.exit(f"取不到基线 {rev}:{p}：{out.stderr.decode('utf-8', 'replace')[:200]}")
    return out.stdout.decode("utf-8").replace("\r\n", "\n")


def split_front(text):
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        return {}, text
    fm = {}
    for line in m.group(1).split("\n"):
        k = line.split(":", 1)[0].strip()
        fm.setdefault(k, []).append(line)
    return fm, text[m.end():]


def old_set_all(bs):
    return set(bs)


def sentences(body):
    return [s.strip() for s in SPLIT.split(body) if s.strip()]


def has_hit(s):
    a, b = scan.find(s)
    return bool(a or b)


def context(sents, token, keep):
    """在基线里找含token、且在新版中已被删除或改写的句子（keep为新版句子集合）。"""
    for s in sents:
        if token in s and s not in keep:
            return s[:70]
    return ""


def main():
    args = sys.argv[1:]
    rev = "HEAD"
    if "--base" in args:
        i = args.index("--base")
        rev = args[i + 1]
        del args[i:i + 2]
    if len(args) != 1:
        print(__doc__)
        return 2
    path = args[0]
    base = read_base(rev, path)
    new = Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")
    fails, warns = [], []

    bfm, bbody = split_front(base)
    nfm, nbody = split_front(new)
    for k in sorted(set(bfm) | set(nfm)):
        if k == "updated":
            continue
        if bfm.get(k) != nfm.get(k):
            fails.append(f"YAML字段 {k} 变了：{bfm.get(k)} → {nfm.get(k)}")

    bn, nn = Counter(NUM.findall(bbody)), Counter(NUM.findall(nbody))
    bs = sentences(bbody)
    keep = set(sentences(nbody))
    for t, c in (nn - bn).items():
        fails.append(f"新增数字 {t}（×{c}）")
    for t, c in (bn - nn).items():
        warns.append(f"数字减少 {t}（×{c}），原句：{context(bs, t, keep)}")

    bl, nl = Counter(LINK.findall(bbody)), Counter(LINK.findall(nbody))
    for t, c in (nl - bl).items():
        warns.append(f"新增链接 {t[:60]}")
    for t, c in (bl - nl).items():
        warns.append(f"链接减少 {t[:60]}（×{c}），原句：{context(bs, t, keep)}")

    # 表格结构
    def rows(body):
        return [l for l in body.split("\n") if l.lstrip().startswith("|")]
    br, nr = rows(bbody), rows(nbody)
    if len(br) != len(nr):
        fails.append(f"表格行数 {len(br)} → {len(nr)}")
    else:
        for x, y in zip(br, nr):
            if x.count("|") != y.count("|"):
                fails.append(f"表格列数变了：{y[:60]}")
    empty_cell = re.compile(r"\|\s*\|")
    if len(empty_cell.findall(nbody)) > len(empty_cell.findall(bbody)):
        fails.append("出现新的空表格单元格")
    empty_item = re.compile(r"^\s*[-*]\s*$", re.M)
    if len(empty_item.findall(nbody)) > len(empty_item.findall(bbody)):
        fails.append("出现新的空列表项")

    # 新增的否定：按命中词的数量比较，改写时引入新的否定词才算
    def tokens(body):
        c = Counter()
        for line in body.split("\n"):
            a, b = scan.find(line)
            c.update(a + b)
        return c
    tb, tn = tokens(bbody), tokens(nbody)
    for t, c in (tn - tb).items():
        fails.append(f"否定词“{t}”增加了{c}处（改写引入了新的否定）")

    # 信息
    def counts(t):
        a = b = 0
        for line in t.split("\n"):
            x, y = scan.find(line)
            a += len(x)
            b += len(y)
        return a, b
    (a0, b0), (a1, b1) = counts(bbody), counts(nbody)
    heads0 = [l for l in bbody.split("\n") if l.startswith("#")]
    heads1 = [l for l in nbody.split("\n") if l.startswith("#")]

    # 整句消失：基线句子在新版里找不到相似句（相似度<0.5）
    new_sents = sentences(nbody)
    gone = []
    for s0 in bs:
        if s0 in keep or s0.startswith("|") or s0.startswith("#") or len(s0) < 8:
            continue
        best = max((difflib.SequenceMatcher(None, s0, s1).quick_ratio() for s1 in new_sents), default=0)
        if best < 0.5:
            gone.append(s0)

    # 改后变长：新句与某个被改动的原句相似，但更长
    changed_old = [s0 for s0 in bs if s0 not in keep]
    for s1 in new_sents:
        if s1 in old_set_all(bs):
            continue
        best, bl_ = 0, ""
        for s0 in changed_old:
            r = difflib.SequenceMatcher(None, s0, s1).quick_ratio()
            if r > best:
                best, bl_ = r, s0
        if best >= 0.5 and len(s1) > len(bl_) + 2:
            warns.append(f"改后更长（{len(bl_)}→{len(s1)}字）：{s1[:60]}")

    for w in warns:
        print("WARN", w)
    for f in fails:
        print("FAIL", f)
    print(f"INFO 命中 A类 {a0}→{a1}，B类 {b0}→{b1}")
    for h in heads1:
        if h not in heads0:
            print("INFO 标题变化 →", h)
    if gone:
        print(f"INFO 整句消失 {len(gone)} 句：")
        for g in gone:
            print("  -", g[:60])
    print("结果：" + ("有FAIL" if fails else "通过") + f"（基线 {rev}）")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
