"""等所有节点的提炼任务都出结果后，自动运行 ledger、render、make_report。不提交。

用法（在 wt-recent 根目录）：PYTHONUTF8=1 python .../tools/wait_and_render.py [--timeout 2400]
"""
import argparse
import os
import pathlib
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import node_jobs as nj  # noqa: E402

OUT = HERE.parent / "jobs" / "out" / "expect"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeout", type=int, default=2400)
    a = ap.parse_args()
    want = [f"{n}.md" for n in nj.BRIEF]
    t0 = time.time()
    while time.time() - t0 < a.timeout:
        done = [w for w in want if (OUT / w).exists() and (OUT / w).stat().st_size > 200]
        if len(done) == len(want):
            break
        time.sleep(15)
    print("完成", len(done), "/", len(want), "用时", int(time.time() - t0), "秒", flush=True)
    env = {**os.environ, "PYTHONUTF8": "1"}
    for s in ("ledger.py", "render.py", "make_report.py"):
        r = subprocess.run([sys.executable, str(HERE / s)], capture_output=True, text=True, encoding="utf-8", env=env)
        print(s, "退出码", r.returncode, (r.stdout.strip().splitlines() or [""])[0], flush=True)


if __name__ == "__main__":
    main()
