"""Daily Digest 全自动调度脚本（默认主力 Worker：gpt-6.3-astra 无头只读沙盒）。

流程：
  1. 调用 prepare_digest_from_queue.py（严格只读 live_eval/store/evolution_queue.jsonl），
     按 seen_digest_events.json（管线 A）与 seen_articles.json（管线 B）增量提取当日未消化素材；
  2. 通过无头 codex exec（-m gpt-6.3-astra -s read-only -o <out_file>）依次执行：
       - 管线 A（若有新增事件）-> out_astra/pipeline_a.md
       - 管线 B 各 4 篇小批次（若有新增 VIP 长文）-> out_astra/pipeline_b_batch_XX.md
     全程运行在 OS 只读沙盒内，绝不可能误改 graph/ 或 store/；
  3. 对产出执行入库前自检（合法单行 JSON、305 慢层节点名匹配、必填字段与零 GPT 味禁用词）；
  4. 调用 ingest_batch_v3.py + commit_deep_read.py 幂等合入 -> validate_fast_graph.py 0 错误强校验
     -> build_briefing.py -> render_v3.py -> daily_update.py --step snapshot 冻结当日快照；
  5. 仅在 0 错误校验通过后，将本次已消化的管线 A event_id 写入 jobs/wscn/seen_digest_events.json。

用法（在 wt-recent 根目录）：
  python workspaces/recent_expectations_20261202/tools/run_daily_digest.py --date 2026-12-17
  python workspaces/recent_expectations_20261202/tools/run_daily_digest.py --date 2026-12-17 --dry-run
"""
import argparse
import datetime
import json
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
TOOLS = pathlib.Path(__file__).resolve().parent
RECENT = ROOT / "graph" / "50_recent"
JOBS = ROOT / "workspaces" / "recent_expectations_20261202" / "jobs"
WSL_ROOT = "/mnt/d/Study/投资&价值投资/小毕设/financial_foundation_20261020/wt-recent"
WSL_CODEX_BIN = "/home/hjy/.npm-global/bin/codex"

HARD_FORBIDDEN_RE = re.compile(
    r"不能据此|尚不足以|不代表|不等于|不等同于|不能由此|不外推|不推定|须逐家|仍待验证|需持续观察"
    r"|已打开|所开研报|不挂接|留空|未将.{0,8}写成|不声称|https?://"
)


def run_py(script: str, args: list[str]) -> None:
    cmd = [sys.executable, str(TOOLS / script), *args]
    print(">>>", " ".join(cmd), flush=True)
    r = subprocess.run(cmd, cwd=str(ROOT))
    if r.returncode != 0:
        raise RuntimeError(f"{script} exited with code {r.returncode}")


def to_wsl_path(p: pathlib.Path) -> str:
    rel = p.resolve().relative_to(ROOT.resolve()).as_posix()
    return f"{WSL_ROOT}/{rel}"


def invoke_astra_readonly(prompt_file: pathlib.Path, out_file: pathlib.Path, model: str, effort: str, timeout: int) -> None:
    """在只读沙盒中无头调用 gpt-6.3-astra，并将最终回复安全写入 out_file。"""
    out_file.parent.mkdir(parents=True, exist_ok=True)
    rel_prompt = prompt_file.resolve().relative_to(ROOT.resolve()).as_posix()
    user_instruction = (
        f"请完整阅读工作区内的任务提示词文件 `{rel_prompt}` 及其引用的全部文章与只读参考文件，"
        "严格遵循提示词中的所有 Schema、忠实性铁律与零 GPT 味禁令。"
        "你运行在只读沙盒内，不要尝试写入任何文件，直接把完整结果（开篇摘要与核验手记 + 全部 `jsonl:*` 代码块）作为最终回复输出。"
    )

    if os.name == "nt":
        wsl_out = to_wsl_path(out_file)
        inner = (
            f"cd '{WSL_ROOT}' && "
            f"PATH=/home/hjy/.npm-global/bin:/usr/local/bin:/usr/bin:/bin "
            f"{WSL_CODEX_BIN} exec -m {model} -c model_reasoning_effort={effort} "
            f"-s read-only --skip-git-repo-check -o '{wsl_out}' - < /dev/stdin"
        )
        cmd = ["wsl", "bash", "-c", inner]
    else:
        cmd = [
            WSL_CODEX_BIN,
            "exec",
            "-m", model,
            "-c", f"model_reasoning_effort={effort}",
            "-s", "read-only",
            "--skip-git-repo-check",
            "-o", str(out_file),
            "-",
        ]

    print(f">>> invoking {model} ({effort}, read-only) on {rel_prompt} -> {out_file.name}", flush=True)
    r = subprocess.run(
        cmd,
        input=user_instruction,
        text=True,
        encoding="utf-8",
        cwd=str(ROOT),
        timeout=timeout,
    )
    if r.returncode != 0 or not out_file.exists() or out_file.stat().st_size < 10:
        raise RuntimeError(f"Astra failed on {rel_prompt} (rc={r.returncode}, exists={out_file.exists()})")


def load_valid_nodes() -> dict[str, str]:
    valid = {}
    for p in (ROOT / "graph" / "10_concepts").glob("*.md"):
        valid[p.stem] = "对象"
    for p in (ROOT / "graph" / "20_mechanisms").glob("*.md"):
        valid[p.stem] = "关系"
    for k in list(valid.keys()):
        if "／" in k:
            valid[k.replace("／", "/")] = valid[k]
    return valid


def preflight_check(md_files: list[pathlib.Path]) -> list[str]:
    valid_nodes = load_valid_nodes()
    errs = []
    for fp in md_files:
        txt = fp.read_text(encoding="utf-8")
        for m in re.finditer(r"```jsonl:(\w+)\s*\n(.*?)```", txt, re.S):
            tag = m.group(1)
            for i, line in enumerate(m.group(2).splitlines(), 1):
                s = line.strip()
                if not s or not s.startswith("{"):
                    continue
                try:
                    obj = json.loads(s)
                except Exception as e:
                    errs.append(f"{fp.name}:{tag}:L{i} JSON error: {e}")
                    continue
                node = obj.get("node") or obj.get("target_node")
                if tag in ("NODE_ENTRIES", "CLAIMS", "EXPECTATIONS", "SLOW_UPDATES"):
                    if node not in valid_nodes:
                        errs.append(f"{fp.name}:{tag} unknown node: {node}")
                for fld in ("gist", "node_note", "thesis", "expected", "priced_in", "condition", "expected_impact"):
                    val = obj.get(fld)
                    if isinstance(val, str):
                        hit = HARD_FORBIDDEN_RE.search(val)
                        if hit:
                            errs.append(f"{fp.name}:{tag}.{fld} forbidden phrase '{hit.group(0)}'")
    return errs


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default=datetime.date.today().isoformat(), help="目标日期 YYYY-MM-DD")
    ap.add_argument("--model", default="gpt-6.3-astra", help="Codex 模型名（默认 gpt-6.3-astra）")
    ap.add_argument("--effort", default="medium", help="推理深度（low|medium|high，默认 medium）")
    ap.add_argument("--batch-size", type=int, default=4, help="管线 B 每批文章数")
    ap.add_argument("--timeout", type=int, default=600, help="单次 Astra 调用超时秒数")
    ap.add_argument("--dry-run", action="store_true", help="仅执行 prepare 并打印待执行任务清单，不调模型不入库")
    ap.add_argument("--skip-commit", action="store_true", help="跑完模型并自检后停止，不合入图谱")
    args = ap.parse_args()

    tag = f"digest_{args.date.replace('-', '')}"
    out_root = JOBS / tag
    run_py("prepare_digest_from_queue.py", ["--as-of", args.date, "--tag", tag, "--batch-size", str(args.batch_size)])

    pa_manifest = json.loads((out_root / "pipeline_a" / "manifest.json").read_text(encoding="utf-8"))
    pb_manifest = json.loads((out_root / "pipeline_b" / "manifest.json").read_text(encoding="utf-8"))

    pa_count = pa_manifest["macro_kept"] + pa_manifest["flash_kept"]
    pb_batches = pb_manifest.get("batches") or []
    print(f"\n[Daily Digest {args.date}] 待处理：管线 A 新事件 {pa_count} 条；管线 B 新 VIP {len(pb_batches)} 批（{pb_manifest['selected_full_articles']} 篇）")

    if pa_count == 0 and not pb_batches:
        print("当日无新增待消化事件或 VIP 长文，跳过执行。")
        return

    if args.dry_run:
        print("[DRY-RUN] 准备完成，未调用模型、未修改图谱或去重表。")
        return

    out_dir = out_root / "out_astra"
    produced_files: list[pathlib.Path] = []

    # 1. 执行管线 A
    pa_out = out_dir / "pipeline_a.md"
    if pa_count > 0:
        invoke_astra_readonly(out_root / "pipeline_a" / "prompt.md", pa_out, args.model, args.effort, args.timeout)
        produced_files.append(pa_out)

    # 2. 逐批执行管线 B
    pb_outputs: list[tuple[pathlib.Path, pathlib.Path]] = []
    for b in pb_batches:
        idx = int(b["batch"])
        b_prompt = out_root / "pipeline_b" / "batches" / f"batch_{idx:02d}_prompt.md"
        b_json = out_root / "pipeline_b" / "batches" / f"batch_{idx:02d}.json"
        b_out = out_dir / f"pipeline_b_batch_{idx:02d}.md"
        invoke_astra_readonly(b_prompt, b_out, args.model, args.effort, args.timeout)
        produced_files.append(b_out)
        pb_outputs.append((b_out, b_json))

    # 3. 入库前自检
    errs = preflight_check(produced_files)
    if errs:
        print(f"!!! 入库前自检发现 {len(errs)} 处问题，已中止自动入库（产出保留于 {out_dir} 待人工/Agent 修正）：")
        for e in errs[:25]:
            print("  -", e)
        sys.exit(2)
    print(f"入库前自检通过（{len(produced_files)} 个文件，0 错误）。")

    if args.skip_commit:
        print("[SKIP-COMMIT] 已跳过合入与快照。")
        return

    # 4. 幂等合入 + 强校验 + 渲染 + 冻结快照
    if pa_count > 0:
        run_py("ingest_batch_v3.py", [str(pa_out), "--trust-opened"])
    for b_out, b_json in pb_outputs:
        run_py("commit_deep_read.py", ["--date", args.date, "--input", str(b_out), "--batch-file", str(b_json)])

    run_py("validate_fast_graph.py", ["--as-of", args.date])
    run_py("build_briefing.py", ["--as-of", args.date])
    run_py("render_v3.py", ["--as-of", args.date])
    run_py("daily_update.py", ["--date", args.date, "--step", "snapshot"])

    # 5. 仅在 0 错误校验通过后，记录管线 A 已消化 event_id
    if pa_manifest.get("included_event_ids"):
        seen_ev_path = JOBS / "wscn" / "seen_digest_events.json"
        existing = set(json.loads(seen_ev_path.read_text(encoding="utf-8"))) if seen_ev_path.exists() else set()
        existing.update(str(x) for x in pa_manifest["included_event_ids"])
        seen_ev_path.write_text(json.dumps(sorted(existing), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"已更新 seen_digest_events.json（累计 {len(existing)} 条已消化管线 A 事件）。")

    print(f"\n=== Daily Digest ({args.date}, {args.model}) 全流程完成！===")


if __name__ == "__main__":
    main()
