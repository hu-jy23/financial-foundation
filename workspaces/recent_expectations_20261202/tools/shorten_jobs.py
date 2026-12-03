"""给已有的偏离事件补头条标题：不联网，一次调用，输出 events/short_titles.json。

用法（在 wt-recent 根目录，Python 命令前加 PYTHONUTF8=1）：
  python workspaces/recent_expectations_20261202/tools/shorten_jobs.py
新提炼的事件如果自带 title、gist、after_label，就不用跑这一步；缺的才补。
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_views as bv  # noqa: E402
import render as rd  # noqa: E402

JOBS = bv.JOBS
OUT = bv.EVD / "short_titles.json"

PROMPT = """给下面每个事件写一条新闻软件“7×24 快讯”式的头条，不需要联网。每个事件给出：
- title：不超过 20 个字的标题，像财经快讯的标题。数据类事件末尾用括号写数值单位，例如“美国10月核心CPI环比 (%)”“美国10月新增非农就业 (万人)”。不要写“公布为”“高于预测”这类句子。
- after_label：不超过 14 个字，说明“之后预期”是什么，例如“12月加息50bp概率”“Brent结算价”。
- gist：不超过 30 个字的一句话，没有数字时用它概括，例如“此前表态不复任，后来复任”。

只依据下面给出的内容，不要补充事实。每个事件一行输出，最后放在一个 ```jsonl 代码块里，key 原样照抄：
{"key": "...", "title": "...", "after_label": "...", "gist": "..."}

事件列表（key｜事件｜事前预期是什么｜实际是什么｜之后预期是什么）：
<<items>>"""


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    items, have = [], {}
    for node in bv.NODES:
        for x in rd.load_expect(node):
            k = x["key"]
            if x.get("title") and x.get("gist") and x.get("after_label"):
                have[k] = {"title": x["title"], "gist": x["gist"], "after_label": x["after_label"]}
                continue
            b, a, f = x.get("baseline") or {}, x.get("actual") or {}, x.get("after") or {}
            items.append(f"{k}｜{x.get('event')}｜{b.get('what')}｜{a.get('what')}｜{f.get('what')}")
    print("需要补标题的事件", len(items), "，自带标题的", len(have))
    res = dict(have)
    if items:
        d = JOBS / "short"
        d.mkdir(parents=True, exist_ok=True)
        (d / "all.md").write_text(PROMPT.replace("<<items>>", "\n".join(items)), encoding="utf-8")
        out = JOBS / "out" / "short" / "all.md"
        r = subprocess.run([sys.executable, str(HERE / "codex_ask.py"), "--prompt-file", str(d / "all.md"), "--out", str(out), "--search", "disabled",
                            "--effort", "low", "--timeout", "900"], capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"})
        print((r.stdout.strip().splitlines() or ["(无输出)"])[0])
        for blk in re.findall(r"```jsonl\s*\n(.*?)```", out.read_text(encoding="utf-8"), re.S):
            for line in blk.splitlines():
                line = line.strip()
                if line.startswith("{"):
                    try:
                        j = json.loads(line)
                        res[j["key"]] = {"title": j.get("title"), "gist": j.get("gist"), "after_label": j.get("after_label")}
                    except Exception:
                        pass
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print("写入", OUT, len(res), "条")


if __name__ == "__main__":
    main()
