#!/usr/bin/env python3
"""只读检索graph，输出带行号文本，每次访问写入日志。不联网，不读graph以外的文件。

用法（在仓库根目录，Python命令前加 PYTHONUTF8=1）：
  python workspaces/eval_design_20261202/tools/graph_access.py --arm C2 --qid Q01 search "关键词或正则"
  python workspaces/eval_design_20261202/tools/graph_access.py --arm C2 --qid Q01 read graph/10_concepts/美元.md --start 1 --end 80
  python workspaces/eval_design_20261202/tools/graph_access.py --arm C2 --qid Q01 list --contains 美元
"""
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
CORPUS = REPO / "graph"
SEARCH_DIRS = ("10_concepts", "20_mechanisms", "30_events", "40_sources")
READ_DIRS = SEARCH_DIRS
LOG_DIR = Path(__file__).resolve().parents[1] / "pilot" / "logs"


def files():
    return sorted(p for d in SEARCH_DIRS for p in (CORPUS / d).rglob("*.md"))


def rel(p):
    return p.relative_to(CORPUS).as_posix()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--arm", required=True)
    ap.add_argument("--qid", required=True)
    sub = ap.add_subparsers(dest="op", required=True)
    s = sub.add_parser("search"); s.add_argument("pattern"); s.add_argument("--limit", type=int, default=8)
    r = sub.add_parser("read"); r.add_argument("path"); r.add_argument("--start", type=int, default=1); r.add_argument("--end", type=int, default=120)
    l = sub.add_parser("list"); l.add_argument("--contains", default="")
    a = ap.parse_args()

    rec = {"at": datetime.now().isoformat(timespec="seconds"), "arm": a.arm, "qid": a.qid, "op": a.op, "args": {k: v for k, v in vars(a).items() if k not in ("arm", "qid", "op")}}
    if a.op == "list":
        out = "\n".join(rel(p) for p in files() if a.contains.casefold() in rel(p).casefold()) or "(无)"
    elif a.op == "read":
        p = (REPO / a.path).resolve()
        if not p.is_relative_to(CORPUS) or p.suffix != ".md" or p.relative_to(CORPUS).parts[0] not in READ_DIRS or not p.is_file():
            ap.error("只能读取 graph/10_concepts、20_mechanisms、30_events、40_sources 下的md")
        lines = p.read_text(encoding="utf-8").splitlines()
        lo = max(1, a.start); hi = min(len(lines), a.end, lo + 199)
        rec["actual"] = [lo, hi, rel(p)]
        out = f"graph/{rel(p)} — 共{len(lines)}行，显示{lo}-{hi}\n" + "\n".join(f"{i}: {lines[i-1]}" for i in range(lo, hi + 1))
    else:
        pat = re.compile(a.pattern, re.I)
        hits = []
        for p in files():
            ms = [(i, t) for i, t in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if pat.search(t)]
            if ms:
                hits.append((len(ms) + (15 if pat.search(p.stem) else 0), p, ms))
        hits.sort(key=lambda h: (-h[0], rel(h[1])))
        lim = min(20, max(1, a.limit))
        out = f"命中{len(hits)}个文件，显示前{min(lim, len(hits))}个\n" + "\n\n".join(
            "graph/" + rel(p) + "\n" + "\n".join(f"{i}: {t[:300]}" for i, t in ms[:3]) for _, p, ms in hits[:lim]
        )
        rec["files_returned"] = [rel(p) for _, p, _ in hits[:lim]]
    rec["chars"] = len(out); rec["sha256"] = hashlib.sha256(out.encode()).hexdigest()
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with (LOG_DIR / f"{a.arm}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(out)


if __name__ == "__main__":
    main()
