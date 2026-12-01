"""列出文件中的“GPT问题”句式命中，按行输出，供逐句判断。

用法：
    python .claude/skills/gpt-style-issues/scan.py 文件或目录 [文件或目录 ...]
    python .claude/skills/gpt-style-issues/scan.py --count 文件或目录   # 每个文件输出 A命中数 B命中数

输出格式：路径:行号 [A:词 B:词] 该行前80字
- A类：用户给定的词表，原样保留。
- B类：词表之外的同类句式（自我声明、“不把……当作”、“不是X，是Y”、泛化的“不能……”等）。
  B类误报多，仍要逐条读；漏掉B类等于没改完。
只读不改。命中不等于必须删改，处理按SKILL.md的判断条件。
"""
import re
import sys
from pathlib import Path

# A类：用户提供的词表，原样保留
LITERALS_A = [
    "而不是", "并不是", "并非", "不是说", "更准确地说", "不完全", "不必然", "未必", "不一定",
    "不等于", "不等同于", "不意味着", "不代表", "不构成", "不证明", "不保证",
    "不足以证明", "不足以说明", "无法证明", "无法说明", "只能证明", "只能说明",
    "不能推出", "不能只凭", "不能仅凭", "不能仅靠", "不能只看", "不能简单", "不能直接",
    "不能据此", "不能说", "不能把", "不能视为", "不能当作", "不能当做", "不能断言",
    "不能断定", "不能认定", "不能确定", "不能确认", "不能保证", "不能证明", "不能说明",
    "不能承诺", "尚不能", "还不能",
]
REGEXES_A = [r"不是[^。；\n]{0,60}而是"]  # 不是……而是……，同一句内

# B类：从本项目批次1的实际漏网句归纳
LITERALS_B = [
    # 插入语：四方都不必是美国居民
    "都不必", "不必是", "不需要是", "无须是",
    # 自我声明：本文不声称、没有补造
    "不声称", "不主张", "没有补造", "未补造", "不替代", "不作为",
    # “不把……当作”一类
    "没有把", "不被当", "不被视", "不应", "不宜", "亦不", "亦非", "也不是",
    # 泛化的“不能……”（A类已列出的具体形式之外）
    "不能", "无法据", "不得",
    # 句尾免责
    "并不",
]
REGEXES_B = [
    r"不把[^。；，\n]{1,20}(当作|当成|视为|看作|等同)",
    r"不是[^。；，\n]{1,30}，是",           # 不是X，是Y（无“而”）
    r"(不是|并非|非)[^。；\n]{1,30}[，,]\s*也不(是|等于|代表)",
    r"(若|如果)[^。；\n]{1,40}[；;]\s*(这|此)(也)?(不|并不)",  # 条件句+“这不代表”
]


def build(literals, regexes):
    parts = [re.escape(w) for w in sorted(set(literals), key=len, reverse=True)] + regexes
    return re.compile("|".join(parts))


PAT_A = build(LITERALS_A, REGEXES_A)
PAT_B = build(LITERALS_B, REGEXES_B)
# 兼容旧接口：外部脚本用 PATTERN 统计A类
PATTERN = PAT_A


def find(line):
    """返回(A类命中列表, B类命中列表)。B类只保留A类没覆盖到的位置。"""
    a = [m for m in PAT_A.finditer(line)]
    covered = [(m.start(), m.end()) for m in a]
    b = []
    for m in PAT_B.finditer(line):
        if any(s <= m.start() < e or s < m.end() <= e for s, e in covered):
            continue
        b.append(m)
    return [m.group(0) for m in a], [m.group(0) for m in b]


def md_files(paths):
    for p in map(Path, paths):
        if p.is_dir():
            yield from sorted(p.rglob("*.md"))
        elif p.is_file():
            yield p


def main():
    args = sys.argv[1:]
    count_only = "--count" in args
    args = [a for a in args if a != "--count"]
    if not args:
        print(__doc__)
        return
    ta = tb = 0
    for f in md_files(args):
        na = nb = 0
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            a, b = find(line)
            if not (a or b):
                continue
            na += len(a)
            nb += len(b)
            if not count_only:
                tag = []
                if a:
                    tag.append("A:" + "、".join(dict.fromkeys(w[:12] for w in a)))
                if b:
                    tag.append("B:" + "、".join(dict.fromkeys(w[:12] for w in b)))
                print(f"{f}:{i} [{' '.join(tag)}] {line[:80]}")
        if count_only and (na or nb):
            print(f"A{na}\tB{nb}\t{f}")
        ta += na
        tb += nb
    print(f"合计 A类{ta}处 B类{tb}处", file=sys.stderr)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
