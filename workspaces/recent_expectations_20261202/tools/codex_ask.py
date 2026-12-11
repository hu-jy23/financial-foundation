"""通过 WSL 调用 Codex 做一次联网调研，返回它的最终回答，并留下检索台账。

用法（Windows 下，Python 命令前加 PYTHONUTF8=1）：
  python codex_ask.py --prompt-file 提示.md --out 回答.md
  python codex_ask.py --prompt "问题……" --out 回答.md --search live --effort medium

做了什么：
- 提示词经标准输入传给 `wsl.exe -e codex exec -`，不经过命令行转义。
- 默认 `-s read-only`，工作目录是 WSL 里的一个空临时目录，Codex 看不到本仓库；联网搜索由模型侧工具完成，不需要写盘。
- 需要它读本仓库文件时，用 --cwd 指向目录（Windows 路径会转成 /mnt/盘符/...），沙箱仍是只读，除非显式给 --sandbox。
- 事件流（JSONL）存到 --out 同目录的 <out>.events.jsonl，里面有它发起的每次搜索和打开的页面，可作检索台账。
- 不修改 ~/.codex/config.toml，不读取、不打印 auth.json。

提示词会被发送给 OpenAI 的服务，不要放个人信息或账号。
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import uuid

IS_LINUX = os.name == "posix"


def find_codex():
    """环境变量 CODEX_BIN 优先；Linux/WSL 下直找，Windows 下经 wsl.exe 找。"""
    if os.environ.get("CODEX_BIN"):
        return os.environ["CODEX_BIN"]
    if IS_LINUX:
        w = shutil.which("codex")
        if w:
            return w
        for cand in [
            pathlib.Path.home() / ".local/lib/node-v22.22.1-linux-x64/bin/codex",
            pathlib.Path("/usr/local/bin/codex"),
        ]:
            if cand.exists():
                return str(cand)
        r = subprocess.run(["bash", "-ic", 'echo "$(npm config get prefix)/bin/codex"'], capture_output=True, timeout=30)
        lines = [x.strip() for x in r.stdout.decode("utf-8", "replace").splitlines() if x.strip().startswith("/")]
        if lines and pathlib.Path(lines[-1]).exists():
            return lines[-1]
        raise SystemExit("找不到 codex；请设置环境变量 CODEX_BIN")
    r = subprocess.run(["wsl.exe", "-e", "bash", "-ic", 'echo "$(npm config get prefix)/bin/codex"'], capture_output=True, timeout=60)
    lines = [x.strip() for x in r.stdout.decode("utf-8", "replace").replace("\x00", "").splitlines() if x.strip().startswith("/")]
    if not lines:
        raise SystemExit("找不到 WSL 里的 codex；请设置环境变量 CODEX_BIN 为它在 WSL 里的路径")
    return lines[-1]


CODEX = find_codex()


def to_wsl(p):
    p = str(pathlib.Path(p).resolve()).replace("\\", "/")
    m = re.match(r"^([A-Za-z]):/(.*)$", p)
    return f"/mnt/{m.group(1).lower()}/{m.group(2)}" if m else p


def wsl(args, data=None, timeout=60):
    cmd = list(args) if IS_LINUX else ["wsl.exe", "-e", *args]
    r = subprocess.run(cmd, input=data, capture_output=True, timeout=timeout)
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--prompt")
    g.add_argument("--prompt-file")
    ap.add_argument("--out", required=True, help="最终回答写到这个文件")
    ap.add_argument("--search", default="live", choices=["live", "cached", "disabled"], help="联网搜索模式，默认 live")
    ap.add_argument("--effort", default=None, choices=["low", "medium", "high", "xhigh"], help="推理强度，不给就用 config 里的")
    ap.add_argument("--model", default=None)
    ap.add_argument("--cwd", default=None, help="Codex 的工作目录（Windows 路径）；不给就用 WSL 空临时目录")
    ap.add_argument("--sandbox", default="read-only", choices=["read-only", "workspace-write", "danger-full-access"])
    ap.add_argument("--timeout", type=int, default=900, help="秒")
    a = ap.parse_args()

    prompt = a.prompt if a.prompt is not None else pathlib.Path(a.prompt_file).read_text(encoding="utf-8")
    out = pathlib.Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    rid = uuid.uuid4().hex[:8]
    tmp_out = f"/tmp/codex_ask_{rid}.md"
    if a.cwd:
        cwd = to_wsl(a.cwd)
    else:
        cwd = f"/tmp/codex_ask_cwd_{rid}"
        wsl(["mkdir", "-p", cwd])

    cmd = [CODEX, "exec", "--skip-git-repo-check", "--ephemeral", "--json", "-s", a.sandbox,
           "-C", cwd, "-o", tmp_out, "-c", f'web_search="{a.search}"']
    if a.effort:
        cmd += ["-c", f'model_reasoning_effort="{a.effort}"']
    if a.model:
        cmd += ["-m", a.model]
    cmd.append("-")

    try:
        rc, so, se = wsl(cmd, data=prompt.encode("utf-8"), timeout=a.timeout)
    except subprocess.TimeoutExpired:
        print(f"超时（{a.timeout} 秒），未取得回答", file=sys.stderr)
        sys.exit(2)

    events = out.with_suffix(out.suffix + ".events.jsonl")
    events.write_text(so, encoding="utf-8")
    _, ans, _ = wsl(["cat", tmp_out])
    wsl(["rm", "-f", tmp_out])
    if not a.cwd:
        wsl(["rm", "-rf", cwd])
    out.write_text(ans, encoding="utf-8")

    # 台账摘要：统计搜索和打开页面的次数，列出检索词
    n_search = n_open = 0
    queries = []
    for line in so.splitlines():
        try:
            e = json.loads(line)
        except Exception:
            continue
        s = json.dumps(e, ensure_ascii=False)
        if "web_search" in s:
            n_search += 1
            q = re.findall(r'"(?:query|q)"\s*:\s*"([^"]{2,200})"', s)
            queries += q
        if '"open_page"' in s or '"open"' in s:
            n_open += 1
    print(f"退出码 {rc}；回答 {len(ans)} 字符 -> {out}")
    print(f"事件流 -> {events}（含 web_search 的事件 {n_search} 个，打开页面类事件 {n_open} 个）")
    for q in dict.fromkeys(queries):
        print("  检索词:", q)
    if rc != 0:
        print(se[-1500:], file=sys.stderr)
        sys.exit(rc)


if __name__ == "__main__":
    main()
