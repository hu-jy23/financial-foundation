"""把 Codex 的原始事件流压缩成检索台账：每个任务发起了哪些搜索、打开了哪些页面。

用法（在 wt-recent 根目录，Python 命令前加 PYTHONUTF8=1）：
  python workspaces/recent_expectations_20261202/tools/ledger.py
输出：workspaces/recent_expectations_20261202/jobs/search_ledger.json（可提交）。原始 *.events.jsonl 体积大，不提交。
"""
import collections
import glob
import json
import pathlib
import re
import sys
from urllib.parse import urlparse

JOBS = pathlib.Path(__file__).resolve().parents[1] / "jobs"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    led, doms = {}, collections.Counter()
    for f in sorted(glob.glob(str(JOBS / "out" / "*" / "*.events.jsonl"))):
        p = pathlib.Path(f)
        key = f"{p.parent.name}/{p.name.replace('.md.events.jsonl', '')}"
        q, acts, urls = [], 0, set()
        usage = {}
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                e = json.loads(line)
            except Exception:
                continue
            it = e.get("item") or {}
            if e.get("type") == "item.completed" and it.get("type") in ("web_search", "mcp_tool_call"):
                a = it.get("action") or {}
                if a.get("type") == "search":
                    q += [x for x in (a.get("queries") or [it.get("query")]) if x]
                else:
                    acts += 1  # 打开、页内查找、按引用点击、MCP 调用
                blob = json.dumps({k: v for k, v in it.items() if k not in ("result", "output")}, ensure_ascii=False)
                urls.update(re.findall(r"https?://[^\s\"'\\)>]+", blob))
            if e.get("type") == "turn.completed":
                usage = e.get("usage") or {}
        for u in urls:
            doms[urlparse(u).netloc.lower()] += 1
        led[key] = {"searches": len(q), "open_or_other_actions": acts, "urls_in_actions": len(urls), "queries": [x[:160] for x in q],
                    "output_tokens": usage.get("output_tokens")}
    out = {"jobs": led, "totals": {"jobs": len(led), "searches": sum(v["searches"] for v in led.values()),
                                   "open_or_other_actions": sum(v["open_or_other_actions"] for v in led.values()),
                                   "urls_in_actions": sum(v["urls_in_actions"] for v in led.values())},
           "domains_in_actions_top": doms.most_common(30)}
    (JOBS / "search_ledger.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(out["totals"], "独立域名", len(doms))
    for d, n in doms.most_common(12):
        print(f"  {n:3} {d}")


if __name__ == "__main__":
    main()
