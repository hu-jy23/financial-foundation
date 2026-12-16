"""runners/ 独立隔离自动化测试套件（零 API 消耗、临时沙盒运行 · G1/G2/G3/G4/G5 + 路线 2）。

覆盖：
1. 默认 18 选手矩阵（G1/G2/G3 各 4 + G4/G5 各 3，无 codex_63astra__G4，彻底清除旧 G0）与子集筛选；
2. Codex CLI / Hydrogen CLI 命令参数、JSONL/JSON 真实 `tool_calls` 解析与密钥脱敏；
3. G2 沙盒 `/tmp/live_eval_g2_ws_<id>/`：写死 `cutoff_ts` 的 `rag_query.py`、拒绝 `--cutoff` 篡改、绝对不含 `graph/`；
4. G3 沙盒：`cwd` / `-C` 严格指向冻结只读图谱目录、禁联网、统计真实读图 `tool_calls`；
5. DeepSeek G2/G3 路线 2 Multi-turn Function Calling 多轮工具循环（含截点防篡改校验），
   以及 FC 报错 / 超过最大 5 轮未出有效 JSON 时**仅对 DeepSeek 自动回退路线 1** 补跑成功并标记 `effort="chat_fc_fallback_r1"`；
6. DeepSeek G4 2 轮 Tavily + Reasoner 流程；
7. 18 选手真并发 `--mock` 赛跑、故障隔离、`post_race_router`、零 CDN `dashboard.html`（G1/G2/G3/G4/G5 + tool_calls + DS 回退标记）；
8. CLI 端到端烟雾测试（含 `--ds-fallback-route1`）。
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import stat
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

_LIVE_EVAL_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(_LIVE_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_LIVE_EVAL_ROOT))

import schemas  # noqa: E402
from runners import backends, dashboard, live_race, post_race_router  # noqa: E402


def _make_sample_event(
    event_id: str = "live-20261214-213000-wscn-900001",
    source_kind: str = "live_flash",
    title: str = "甲骨文云基础设施营收低于预期，上调资本开支引发自由现金流担忧",
    snapshot_dir: str = "",
) -> dict:
    return schemas.LiveEvent(
        event_id=event_id,
        source_kind=source_kind,
        source_id="900001",
        title=title,
        body=(
            "甲骨文最新季度云基础设施（OCI）增速略低于预期，同时公司将全年 AI 数据中心资本开支指引大幅上调，"
            "市场关注其债务融资成本、CoreWeave/算力租赁链及上游 GPU/HBM 订单节奏。"
        ),
        published_at="2026-12-14T21:29:40+08:00",
        detected_at="2026-12-14T21:30:00+08:00",
        trigger_reason="whitelist:ORCL",
        channel="us-stock",
        url="https://wallstreetcn.com/livenews/900001",
        calendar_meta={"actual": "低于预期", "forecast": "+52% YoY", "previous": "+49% YoY", "country": "美国", "star": 4},
        candidate_nodes=["甲骨文", "CoreWeave", "AI算力资本开支"],
        snapshot_dir=snapshot_dir,
    ).to_dict()


def _sample_valid_pred_json(verdict: str = "低于预期") -> str:
    pred = {
        "surprise_verdict": verdict,
        "prior_expectation_anchor": "OCI 增速 52% YoY（2026-12-12 市场共识）",
        "core_transmission": "Capex 上调压制自由现金流，传导至算力租赁与上游服务器/芯片链。",
        "affected_assets": [
            {
                "asset": "甲骨文",
                "ticker": "ORCL",
                "tier": "first_order",
                "direction": "bearish",
                "confidence": 0.85,
                "horizon": "1d",
                "rationale": "直接业绩与现金流承压",
            },
            {
                "asset": "CoreWeave",
                "ticker": "CRWV",
                "tier": "second_order",
                "direction": "bearish",
                "confidence": 0.78,
                "horizon": "1d",
                "rationale": "新云算力资本开支与融资成本传导",
            },
        ],
        "watch_next": "业绩会资本开支与现金流指引",
    }
    return "```json\n" + json.dumps(pred, ensure_ascii=False) + "\n```"


class _FakeHTTPResp:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload, ensure_ascii=False)

    def json(self) -> dict:
        return self._payload


class TestG5(unittest.TestCase):
    def test_final_round(self):
        config = dict(backends.BACKEND_CONFIG["deepseek"], max_fc_rounds=1)
        call = dict(id="web",type="function",function=dict(name="search_web",arguments='{"query":"ORCL"}'))
        first = ({"tool_calls":[call],"reasoning_content":"carry"}, 2, 1, "")
        for replies,budget,error in [
            ([first,({"content":_sample_valid_pred_json()},3,1,"")],60,""),
            ([({},0,0,"connection reset")],60,"connection reset"),
            ([first],10,"budget exhausted")]:
            with mock.patch.object(schemas,"load_secret",return_value=""), mock.patch.object(
                    backends,"_tavily_search",return_value=({"results":[{"url":"https://example.org"}]},"")), mock.patch.object(
                    backends,"_deepseek_post_chat_raw",side_effect=replies) as api:
                result = backends.run_deepseek("question","G5",event=_make_sample_event(),
                                               timeout_sec=budget,config={"deepseek":config})
                self.assertEqual(api.call_count,len(replies))
                if error:
                    self.assertIn(error,result.error_msg)
                else:
                    self.assertIsNone(api.call_args.kwargs["tools"])
                    self.assertIn("https://example.org",api.call_args.kwargs["messages"][-2]["content"])
                    self.assertEqual((result.error_msg,result.tool_calls,result.prompt_tokens),("",1,5))

    def test_flat_and_neutral(self):
        for hz in ("30m","2h","12h","1d","2d","3d"):
            self.assertIn(hz,dashboard.HORIZONS)
            for direction,value,hit in [("bullish",0,False),("neutral",0.1,True),("bearish",0.1,None)]:
                item = {"windows":{hz:dict(signed_ret=value,hit=hit)}}
                self.assertEqual(dashboard._extract_horizon_metric(item,hz,direction),(value,None))

    def test_shared_fork_and_deep_flags(self):
        ev = _make_sample_event()
        with tempfile.TemporaryDirectory() as ws, mock.patch(
            "graph_ctx.expert_primer.ensure_codex_g3_expert_session", return_value="shared"
        ) as warm, mock.patch.object(backends, "find_codex_bin", return_value="codex"), mock.patch.object(
            backends.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"", b"")
        ) as cli:
            for mode in ("G3", "G5"):
                backends.run_codex("question", "codex_6luna", mode, event=ev, workspace_dir=ws)
            self.assertEqual(warm.call_args_list[0], warm.call_args_list[1])
            cmd = cli.call_args.args[0]
            self.assertEqual(cmd[cmd.index("-C")+1], ws)
            self.assertEqual(cli.call_args.kwargs["timeout"], 480)
            for flag in ("fork", "shared", 'web_search="live"', 'model_reasoning_effort="xhigh"'):
                self.assertIn(flag, cmd)
        agy = backends.build_hydrogen_command("G5", 480)
        self.assertIn("xhigh", agy)
        self.assertNotIn("--sandbox", agy)

    def test_thinking_graph_and_web(self):
        ev = _make_sample_event()
        calls = [dict(id=str(i), type="function", function=dict(name=name, arguments=json.dumps(args)))
                 for i, (name, args) in enumerate([
                     ("read_fast_node", {"node": "甲骨文"}), ("search_web", {"query": "ORCL"})])]
        messages = [({"tool_calls": calls, "reasoning_content": "carry"}, 5, 1, ""),
                    ({"content": _sample_valid_pred_json()}, 8, 2, "")]
        with mock.patch.object(schemas, "load_secret", return_value=""), mock.patch.object(
            backends, "_deepseek_post_chat_raw", side_effect=messages
        ) as post, mock.patch.object(backends, "_invoke_graph_tool", return_value=("graph", ["graph:ORCL"])) as graph, mock.patch.object(
            backends, "_tavily_search", return_value=({"results": [{"url": "https://example.org"}]}, "")
        ):
            r = backends.run_deepseek("question", "G5", event=ev)
        self.assertEqual(graph.call_args.kwargs["cutoff_ts"], ev["detected_at"])
        self.assertEqual(r.retrieved_refs, ["graph:ORCL", "https://example.org"])
        self.assertEqual((r.tool_calls, r.prompt_tokens, r.completion_tokens), (2, 13, 3))
        kwargs = post.call_args.kwargs
        self.assertEqual(kwargs["thinking"], {"type": "enabled"})
        self.assertEqual(kwargs["messages"][-3]["reasoning_content"], "carry")
        self.assertEqual({t["function"]["name"] for t in kwargs["tools"]},
                         {"list_graph_nodes", "read_fast_node", "read_slow_node", "search_web"})

    def test_mixed_dashboard(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            for key, modes in [("old", "G1,G2,G3,G4"), ("new", "G1,G2,G3,G4,G5")]:
                live_race.run_race(event=_make_sample_event(event_id=key), models="deepseek",
                                   modes=modes, mock=True, store_dir=root)
            page, stats = dashboard.build_dashboard(store_dir=root)
            self.assertEqual(stats["overall"]["total"], 9)
            self.assertIn('data-mode-filter="G5"', page.read_text())


class TestMatrixAndCLIBuilders(unittest.TestCase):
    def test_default_matrix_exact_18_entrants_no_g0(self) -> None:
        self.assertEqual(live_race.ALL_MODES, ("G1", "G2", "G3", "G4", "G5"))
        self.assertEqual(dashboard.CANONICAL_MODES, ("G1", "G2", "G3", "G4", "G5"))
        self.assertEqual(len(live_race.DEFAULT_MATRIX), 18)
        run_ids = [f"{m}__{md}" for m, md in live_race.DEFAULT_MATRIX]
        self.assertEqual(len(set(run_ids)), 18)
        self.assertFalse(any("__G0" in rid for rid in run_ids))

        for mode in ("G1", "G2", "G3"):
            for mf in ("deepseek", "hydrogen", "codex_6luna", "codex_63astra"):
                self.assertIn(f"{mf}__{mode}", run_ids)
        # G4 仅 3 位选手，6.3-Astra 不跑 G4
        self.assertIn("deepseek__G4", run_ids)
        self.assertIn("hydrogen__G4", run_ids)
        self.assertIn("codex_6luna__G4", run_ids)
        self.assertNotIn("codex_63astra__G4", run_ids)

    def test_subset_filtering(self) -> None:
        sub = live_race.select_entrants(models="deepseek", modes="G1,G3")
        self.assertEqual(sub, [("deepseek", "G1"), ("deepseek", "G3")])
        empty = live_race.select_entrants(models="codex_63astra", modes="G4")
        self.assertEqual(empty, [])

    def test_codex_command_flags(self) -> None:
        for non_g4 in ("G1", "G2", "G3"):
            cmd = backends.build_codex_command(
                "codex_6luna", non_g4, "/tmp/ws", "/tmp/out.md", codex_bin="/usr/bin/codex"
            )
            self.assertEqual(cmd[:2], ["/usr/bin/codex", "exec"])
            self.assertIn("--skip-git-repo-check", cmd)
            self.assertIn("--ephemeral", cmd)
            self.assertIn("--json", cmd)
            self.assertIn("read-only", cmd)
            self.assertIn('web_search="disabled"', cmd)
            self.assertIn('model_reasoning_effort="low"', cmd)
            self.assertIn("gpt-6-luna", cmd)
            self.assertEqual(cmd[-1], "-")

        cmd_astra = backends.build_codex_command("codex_63astra", "G3", "/tmp/g3_ws", "/tmp/out.md")
        self.assertIn("gpt-6.3-astra", cmd_astra)
        self.assertEqual(cmd_astra[cmd_astra.index("-C") + 1], "/tmp/g3_ws")
        self.assertIn('web_search="disabled"', cmd_astra)

        cmd_g4 = backends.build_codex_command("codex_6luna", "G4", "/tmp/empty", "/tmp/out.md")
        self.assertIn('web_search="live"', cmd_g4)
        self.assertIn('model_reasoning_effort="xhigh"', cmd_g4)

        custom_cfg = {"codex": {**backends.BACKEND_CONFIG["codex"], "effort_g4": "max"}}
        cmd_g4_max = backends.build_codex_command("codex_6luna", "G4", "/tmp/empty", "/tmp/out.md", config=custom_cfg)
        self.assertIn('model_reasoning_effort="max"', cmd_g4_max)

    def test_hydrogen_command_flags(self) -> None:
        for non_g4 in ("G1", "G2", "G3"):
            cmd = backends.build_hydrogen_command(
                non_g4, timeout_sec=180, agy_bin="/usr/bin/agy", prompt_text="hello"
            )
            self.assertEqual(cmd[0], "/usr/bin/agy")
            self.assertEqual(cmd[-2:], ["-p", "hello"])
            self.assertEqual(cmd[cmd.index("--effort") + 1], "low")
            self.assertEqual(cmd[cmd.index("--model") + 1], "gemini-4-hydrogen-low")
            self.assertEqual(cmd[cmd.index("--output-format") + 1], "stream-json")
            self.assertIn("--disable-slash-commands", cmd)
            self.assertEqual(cmd[cmd.index("--print-timeout") + 1], "180s")
            if non_g4 in ("G1", "G3"):
                self.assertIn("--sandbox", cmd)
            else:
                self.assertNotIn("--sandbox", cmd)
            if non_g4 == "G2":
                self.assertIn("--dangerously-skip-permissions", cmd)
            elif non_g4 == "G3":
                self.assertEqual(cmd[cmd.index("--mode") + 1], "auto")

        cmd_g4 = backends.build_hydrogen_command("G4", timeout_sec=480, agy_bin="/usr/bin/agy", prompt_text="deep")
        self.assertEqual(cmd_g4[-2:], ["-p", "deep"])
        self.assertEqual(cmd_g4[cmd_g4.index("--effort") + 1], "xhigh")
        self.assertEqual(cmd_g4[cmd_g4.index("--model") + 1], "gemini-4-hydrogen-xhigh")
        self.assertEqual(cmd_g4[cmd_g4.index("--print-timeout") + 1], "480s")
        self.assertNotIn("--sandbox", cmd_g4)

    def test_parsers_tool_calls_and_secret_redaction(self) -> None:
        # Codex JSONL 解析测试（覆盖 command_execution、file_read、web_search 与 RAG/图谱 ref 提取）
        jsonl = "\n".join(
            [
                json.dumps({"type": "item.started", "item": {"type": "command_execution", "command": "python3 rag_query.py ORCL"}}),
                json.dumps(
                    {
                        "type": "item.completed",
                        "item": {
                            "type": "command_execution",
                            "command": 'python3 rag_query.py "甲骨文 OCI"',
                            "aggregated_output": "[RAG_META] cutoff_ts=2026-12-14\n[RAG_REFS] wscn-vip-3784150, wscn-free-3757149\n...",
                        },
                    }
                ),
                json.dumps(
                    {
                        "type": "item.completed",
                        "item": {
                            "type": "file_read",
                            "path": "50_recent/views/甲骨文.md",
                        },
                    }
                ),
                json.dumps(
                    {
                        "type": "item.completed",
                        "item": {
                            "type": "web_search",
                            "results": [{"url": "https://example.com/orcl-1"}],
                        },
                    }
                ),
                json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": _sample_valid_pred_json()}}),
                json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1200, "output_tokens": 350}}),
            ]
        )
        fb, pt, ct, tc, refs, errs = backends.parse_codex_jsonl(jsonl)
        self.assertIn("低于预期", fb)
        self.assertEqual((pt, ct, tc), (1200, 350, 3))
        self.assertIn("wscn-vip-3784150", refs)
        self.assertIn("50_recent/views/甲骨文.md", refs)
        self.assertIn("https://example.com/orcl-1", refs)
        self.assertEqual(errs, [])

        # agy NDJSON / JSON 解析测试（跳过 started 仅计真实工具调用）
        agy_ndjson = "\n".join(
            [
                json.dumps({"type": "tool.started", "name": "read_file", "path": "README_AGENT.md"}),
                json.dumps({"type": "tool.completed", "name": "read_file", "path": "50_recent/views/甲骨文.md"}),
                json.dumps({"type": "command.completed", "command": "cat 20_mechanisms/AI算力传导.md"}),
                json.dumps(
                    {
                        "response": _sample_valid_pred_json("高于预期"),
                        "usage": {"input_tokens": 900, "output_tokens": 220},
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        txt, apt, act, atc, arefs = backends.parse_agy_json_output(agy_ndjson)
        self.assertIn("高于预期", txt)
        self.assertEqual((apt, act, atc), (900, 220, 2))
        self.assertIn("50_recent/views/甲骨文.md", arefs)
        self.assertIn("20_mechanisms/AI算力传导.md", arefs)

        # agy --output-format stream-json 真实事件流解析（去重 ACTIVE/DONE，不重复叠加 usage）
        agy_stream_json = "\n".join(
            [
                json.dumps(
                    {
                        "event": "init",
                        "init": {"model": "gemini-4-hydrogen-low", "tools": ["read_file", "search_web"]},
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "event": "step_update",
                        "step_update": {
                            "step_index": 2,
                            "state": "ACTIVE",
                            "step_type": "tool",
                            "tool_name": "read_file",
                            "tool_info": {"name": "read_file", "parameters": {"Path": "/tmp/ws/50_recent/views/黄金.md"}},
                        },
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "event": "step_update",
                        "step_update": {
                            "step_index": 2,
                            "state": "DONE",
                            "step_type": "tool",
                            "tool_name": "read_file",
                            "tool_info": {
                                "name": "read_file",
                                "parameters": {"Path": "/tmp/ws/50_recent/views/黄金.md"},
                                "output": "120 lines",
                            },
                        },
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "event": "step_update",
                        "step_update": {
                            "step_index": 3,
                            "state": "DONE",
                            "step_type": "tool",
                            "tool_name": "search_web",
                            "tool_info": {
                                "name": "search_web",
                                "parameters": {"query": "FOMC rate decision"},
                                "output": "Source: https://www.reuters.com/markets/fed-2026",
                            },
                        },
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "event": "step_update",
                        "step_update": {
                            "step_index": 4,
                            "state": "DONE",
                            "step_type": "agent_response",
                            "text_delta": "final",
                            "usage": {"input_tokens": 5000, "output_tokens": 300},
                        },
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "event": "result",
                        "result": {
                            "status": "SUCCESS",
                            "response": _sample_valid_pred_json("低于预期"),
                            "num_turns": 1,
                            "usage": {"input_tokens": 18000, "output_tokens": 950},
                        },
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        stxt, spt, sct, stc, srefs = backends.parse_agy_json_output(agy_stream_json)
        self.assertIn("低于预期", stxt)
        self.assertEqual((spt, sct, stc), (18000, 950, 2))
        self.assertIn("50_recent/views/黄金.md", srefs)
        self.assertIn("https://www.reuters.com/markets/fed-2026", srefs)

        # 密钥脱敏测试
        leaked = "Error with sk-1234567890abcdef and tvly-abcdef1234567890 and Bearer tok_secret_value_xyz"
        scrubbed = backends.redact_secrets(leaked, ["my-custom-secret-999"])
        self.assertNotIn("sk-1234567890abcdef", scrubbed)
        self.assertNotIn("tvly-abcdef1234567890", scrubbed)
        self.assertNotIn("tok_secret_value_xyz", scrubbed)


class TestRoute2Sandboxes(unittest.TestCase):
    def test_g2_sandbox_hardcoded_cutoff_no_graph_and_cli_execution(self) -> None:
        cutoff = "2026-12-14T21:30:00+08:00"
        ws = backends.build_g2_rag_workspace(cutoff_ts=cutoff, exclude_source_id="321")
        try:
            self.assertTrue(ws.name.startswith("live_eval_g2_ws_"))
            # 沙盒绝对不含 graph/
            children = {p.name for p in ws.iterdir()}
            self.assertTrue(children.issubset({"rag_query.py", "schemas.py", "rag"}))
            self.assertIn("rag_query.py", children)
            self.assertFalse((ws / "graph").exists())

            script = ws / "rag_query.py"
            content = script.read_text(encoding="utf-8")
            self.assertIn(f'LOCKED_CUTOFF_TS = "{cutoff}"', content)
            self.assertIn("EXCLUDED_SOURCE_ID = '321'", content)
            # 文件设为只读（无写权限）
            mode_bits = script.stat().st_mode
            self.assertEqual(mode_bits & stat.S_IWUSR, 0)

            # 验证强制拒绝篡改 --cutoff
            proc_tamper = subprocess.run(
                [sys.executable, str(script), "--cutoff", "2099-01-01T00:00:00+08:00", "甲骨文"],
                cwd=str(ws),
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertNotEqual(proc_tamper.returncode, 0)
            self.assertIn("cannot be overridden", proc_tamper.stderr)

            # 若本机已有只读 RAG SQLite 索引，实测跑一次 python3 rag_query.py 验证零泄漏截点生效
            rag_db = _LIVE_EVAL_ROOT / "rag" / "index" / "rag.sqlite"
            if rag_db.exists():
                proc_ok = subprocess.run(
                    [sys.executable, str(script), "甲骨文 OCI", "--top-k", "2", "--max-chars", "600"],
                    cwd=str(ws),
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual(proc_ok.returncode, 0, msg=proc_ok.stderr)
                self.assertIn(f"[RAG_META] cutoff_ts={cutoff}", proc_ok.stdout)
                self.assertIn("[RAG_REFS]", proc_ok.stdout)
        finally:
            backends._safe_rmtree(ws)
        self.assertFalse(ws.exists())

    def test_g2_codex_and_hydrogen_use_isolated_rag_sandbox_and_count_tools(self) -> None:
        ev = _make_sample_event()
        prompt = schemas.build_eval_prompt(ev, "G2", agentic_hint=backends.build_agentic_hint("codex_6luna", "G2"))
        self.assertIn("python3 rag_query.py", prompt)

        captured_codex: dict = {}

        def fake_codex_run(cmd, input=None, cwd=None, capture_output=True, timeout=None):  # noqa: A002
            cwd_path = pathlib.Path(cwd)
            captured_codex["cmd"] = list(cmd)
            captured_codex["cwd"] = cwd
            captured_codex["has_rag_query"] = (cwd_path / "rag_query.py").exists()
            captured_codex["has_graph"] = (cwd_path / "graph").exists()
            captured_codex["script_text"] = (cwd_path / "rag_query.py").read_text(encoding="utf-8")
            out_path = pathlib.Path(cmd[cmd.index("-o") + 1])
            out_path.write_text(_sample_valid_pred_json(), encoding="utf-8")
            stdout_jsonl = "\n".join(
                [
                    json.dumps(
                        {
                            "type": "item.completed",
                            "item": {
                                "type": "command_execution",
                                "command": 'python3 rag_query.py "甲骨文 OCI 共识"',
                                "aggregated_output": "[RAG_REFS] wscn-vip-3784150\n...",
                            },
                        }
                    ),
                    json.dumps(
                        {
                            "type": "item.completed",
                            "item": {
                                "type": "command_execution",
                                "command": 'python3 rag_query.py "CoreWeave 算力链"',
                                "aggregated_output": "[RAG_REFS] wscn-free-3757149\n...",
                            },
                        }
                    ),
                    json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1100, "output_tokens": 280}}),
                ]
            )
            return subprocess.CompletedProcess(cmd, 0, stdout_jsonl.encode("utf-8"), b"")

        with mock.patch.object(backends, "find_codex_bin", return_value="/usr/bin/codex"):
            with mock.patch.object(backends.subprocess, "run", side_effect=fake_codex_run):
                res_c = backends.run_codex(prompt=prompt, model_family="codex_6luna", mode="G2", event=ev, mock=False)

        self.assertEqual(res_c.error_msg, "")
        self.assertTrue(captured_codex["has_rag_query"])
        self.assertFalse(captured_codex["has_graph"])
        self.assertIn(f'LOCKED_CUTOFF_TS = "{ev["detected_at"]}"', captured_codex["script_text"])
        self.assertIn('web_search="disabled"', captured_codex["cmd"])
        self.assertEqual(res_c.tool_calls, 2)
        self.assertIn("wscn-vip-3784150", res_c.retrieved_refs)
        self.assertFalse(pathlib.Path(captured_codex["cwd"]).exists())  # 临时目录已清理

        captured_agy: dict = {}

        def fake_agy_run(cmd, **kwargs):  # noqa: A002
            cwd = kwargs.get("cwd")
            cwd_path = pathlib.Path(cwd)
            captured_agy["cmd"] = list(cmd)
            captured_agy["cwd"] = cwd
            captured_agy["has_rag_query"] = (cwd_path / "rag_query.py").exists()
            captured_agy["has_graph"] = (cwd_path / "graph").exists()
            out_json = json.dumps(
                {
                    "response": _sample_valid_pred_json(),
                    "usage": {"input_tokens": 800, "output_tokens": 210},
                    "tool_calls": [
                        {"name": "run_command", "command": 'python3 rag_query.py "甲骨文"', "output": "[RAG_REFS] doc_101"},
                    ],
                },
                ensure_ascii=False,
            )
            return subprocess.CompletedProcess(cmd, 0, out_json.encode("utf-8"), b"")

        with mock.patch.object(backends, "find_agy_bin", return_value="/usr/bin/agy"):
            with mock.patch.object(backends.subprocess, "run", side_effect=fake_agy_run):
                res_h = backends.run_hydrogen(prompt=prompt, mode="G2", event=ev, mock=False)

        self.assertEqual(res_h.error_msg, "")
        self.assertTrue(captured_agy["has_rag_query"])
        self.assertFalse(captured_agy["has_graph"])
        self.assertIn("--dangerously-skip-permissions", captured_agy["cmd"])
        self.assertEqual(res_h.tool_calls, 1)
        self.assertIn("doc_101", res_h.retrieved_refs)
        self.assertFalse(pathlib.Path(captured_agy["cwd"]).exists())

    def test_g3_sandbox_cwd_points_to_frozen_graph_and_no_web(self) -> None:
        with tempfile.TemporaryDirectory(prefix="live_eval_fake_g3_graph_") as td:
            g3_ws = pathlib.Path(td).resolve()
            (g3_ws / "00_start").mkdir()
            (g3_ws / "50_recent" / "views").mkdir(parents=True)
            (g3_ws / "10_concepts").mkdir()
            (g3_ws / "20_mechanisms").mkdir()
            (g3_ws / "README_AGENT.md").write_text("# Frozen Dual-Layer Financial Graph\n", encoding="utf-8")
            (g3_ws / "00_start" / "catalog_index.json").write_text("{}", encoding="utf-8")
            (g3_ws / "50_recent" / "views" / "甲骨文.md").write_text("# 甲骨文 快层视图\n", encoding="utf-8")

            ev = _make_sample_event(snapshot_dir="/tmp/fake_snapshot_20261214")
            prompt = schemas.build_eval_prompt(ev, "G3", agentic_hint=backends.build_agentic_hint("codex_6luna", "G3"))
            self.assertIn("50_recent/views/", prompt)
            self.assertIn("10_concepts/", prompt)
            self.assertIn("20_mechanisms/", prompt)
            self.assertNotIn('"tier"', prompt)
            # 验证 codex fork 命令构造
            fork_cmd = backends.build_codex_command(
                "codex_6luna", "G3", str(g3_ws), "/tmp/out.md", fork_session_id="sid-test-123"
            )
            self.assertIn("fork", fork_cmd)
            self.assertIn("sid-test-123", fork_cmd)
            self.assertIn("--ephemeral", fork_cmd)

            builder_calls = []

            def fake_build_readonly(cutoff_ts: str, snapshot_dir: str | None = None) -> str:
                builder_calls.append((cutoff_ts, snapshot_dir))
                return str(g3_ws)

            # 模拟懒加载 graph_ctx.workspace_builder.build_readonly_graph_workspace
            fake_mod = types.ModuleType("graph_ctx.workspace_builder")
            fake_mod.build_readonly_graph_workspace = fake_build_readonly  # type: ignore[attr-defined]

            captured = {}

            def fake_codex_g3(cmd, input=None, cwd=None, capture_output=True, timeout=None):  # noqa: A002
                captured["codex_cmd"] = list(cmd)
                captured["codex_cwd"] = cwd
                out_path = pathlib.Path(cmd[cmd.index("-o") + 1])
                out_path.write_text(_sample_valid_pred_json(), encoding="utf-8")
                jsonl = "\n".join(
                    [
                        json.dumps({"type": "item.completed", "item": {"type": "file_read", "path": "00_start/catalog_index.json"}}),
                        json.dumps({"type": "item.completed", "item": {"type": "file_read", "path": "50_recent/views/甲骨文.md"}}),
                        json.dumps({"type": "item.completed", "item": {"type": "file_read", "path": "20_mechanisms/AI算力资本开支传导.md"}}),
                        json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1800, "output_tokens": 310}}),
                    ]
                )
                return subprocess.CompletedProcess(cmd, 0, jsonl.encode("utf-8"), b"")

            def fake_agy_g3(cmd, **kwargs):  # noqa: A002
                cwd = kwargs.get("cwd")
                captured["agy_cmd"] = list(cmd)
                captured["agy_cwd"] = cwd
                out = json.dumps(
                    {
                        "response": _sample_valid_pred_json(),
                        "usage": {"input_tokens": 1500, "output_tokens": 290},
                        "tool_calls": [
                            {"name": "read_file", "path": "README_AGENT.md"},
                            {"name": "read_file", "path": "50_recent/views/甲骨文.md"},
                        ],
                    },
                    ensure_ascii=False,
                )
                return subprocess.CompletedProcess(cmd, 0, out.encode("utf-8"), b"")

            with mock.patch.dict(sys.modules, {"graph_ctx.workspace_builder": fake_mod}):
                with mock.patch.object(backends, "find_codex_bin", return_value="/usr/bin/codex"):
                    with mock.patch.object(backends.subprocess, "run", side_effect=fake_codex_g3):
                        res_c = backends.run_codex(prompt=prompt, model_family="codex_6luna", mode="G3", event=ev, mock=False)
                with mock.patch.object(backends, "find_agy_bin", return_value="/usr/bin/agy"):
                    with mock.patch.object(backends.subprocess, "run", side_effect=fake_agy_g3):
                        res_h = backends.run_hydrogen(prompt=prompt, mode="G3", event=ev, mock=False)

            self.assertEqual(len(builder_calls), 2)
            self.assertEqual(builder_calls[0], (ev["detected_at"], "/tmp/fake_snapshot_20261214"))
            # Codex cwd & -C 严格指向冻结图谱且禁联网
            self.assertEqual(res_c.error_msg, "")
            self.assertEqual(captured["codex_cwd"], str(g3_ws))
            self.assertEqual(captured["codex_cmd"][captured["codex_cmd"].index("-C") + 1], str(g3_ws))
            self.assertIn('web_search="disabled"', captured["codex_cmd"])
            self.assertEqual(res_c.tool_calls, 3)
            self.assertIn("50_recent/views/甲骨文.md", res_c.retrieved_refs)
            # Hydrogen cwd 严格指向冻结图谱且禁联网
            self.assertEqual(res_h.error_msg, "")
            self.assertEqual(captured["agy_cwd"], str(g3_ws))
            self.assertIn("--sandbox", captured["agy_cmd"])
            self.assertEqual(res_h.tool_calls, 2)
            self.assertIn("50_recent/views/甲骨文.md", res_h.retrieved_refs)
            # 冻结图谱目录未被误删
            self.assertTrue(g3_ws.exists())

    def test_real_graph_ctx_tools_api_and_workspace_builder_integration(self) -> None:
        """实弹对接真实 graph_ctx.workspace_builder 与 graph_ctx.tools_api（零 API 消耗）。"""
        ev = _make_sample_event()
        cutoff = ev["detected_at"]

        # 1) 验证真实加载 graph_ctx.tools_api.TOOL_SCHEMAS 并经由真实 dispatch_graph_tool 完成 DeepSeek G3 多轮 FC
        schemas_loaded = backends._load_g3_tool_schemas()
        self.assertEqual({t["function"]["name"] for t in schemas_loaded}, {"list_graph_nodes", "read_fast_node", "read_slow_node"})

        turn = {"n": 0}
        tool_outputs = []

        def fake_post(url, headers=None, json=None, timeout=None):  # noqa: A002
            turn["n"] += 1
            for m in json.get("messages", []):
                if m.get("role") == "tool":
                    tool_outputs.append(m.get("content", ""))
            if turn["n"] == 1:
                return _FakeHTTPResp(
                    200,
                    {
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": "",
                                    "tool_calls": [
                                        {
                                            "id": "real_g3_1",
                                            "type": "function",
                                            "function": {"name": "list_graph_nodes", "arguments": '{"keyword": "Oracle", "limit": 5}'},
                                        }
                                    ],
                                }
                            }
                        ],
                        "usage": {"prompt_tokens": 300, "completion_tokens": 25},
                    },
                )
            if turn["n"] == 2:
                return _FakeHTTPResp(
                    200,
                    {
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": "",
                                    "tool_calls": [
                                        {
                                            "id": "real_g3_2",
                                            "type": "function",
                                            "function": {"name": "read_fast_node", "arguments": '{"node_name": "甲骨文"}'},
                                        },
                                        {
                                            "id": "real_g3_3",
                                            "type": "function",
                                            "function": {"name": "read_slow_node", "arguments": '{"node_name": "甲骨文", "max_chars": 800}'},
                                        },
                                    ],
                                }
                            }
                        ],
                        "usage": {"prompt_tokens": 600, "completion_tokens": 35},
                    },
                )
            return _FakeHTTPResp(
                200,
                {
                    "choices": [{"message": {"role": "assistant", "content": _sample_valid_pred_json()}}],
                    "usage": {"prompt_tokens": 1100, "completion_tokens": 250},
                },
            )

        prompt_ds = schemas.build_eval_prompt(ev, "G3", agentic_hint=backends.build_agentic_hint("deepseek", "G3"))
        with mock.patch.object(schemas, "load_secret", return_value="sk-fake-real-g3-0001"):
            with mock.patch.object(backends.requests, "post", side_effect=fake_post):
                res_ds = backends.run_deepseek(prompt=prompt_ds, mode="G3", timeout_sec=60, event=ev, mock=False)

        self.assertEqual(res_ds.error_msg, "")
        self.assertEqual(res_ds.effort_override, "chat_fc")
        self.assertEqual(res_ds.tool_calls, 3)
        self.assertTrue(any("甲骨文" in o for o in tool_outputs))
        self.assertIsNotNone(schemas.extract_json_prediction(res_ds.raw_text))

        # 2) 验证真实调用 graph_ctx.workspace_builder.build_readonly_graph_workspace 构建冻结只读图谱并安全清理
        ws_path, meta = backends.build_g3_graph_workspace(cutoff_ts=cutoff)
        try:
            self.assertTrue(meta.get("owned"))
            self.assertTrue((ws_path / "README_AGENT.md").exists())
            self.assertTrue((ws_path / "00_start" / "catalog_index.json").exists())
            self.assertTrue((ws_path / "50_recent" / "views").is_dir())
            self.assertTrue((ws_path / "10_concepts").is_dir())
            self.assertTrue((ws_path / "20_mechanisms").is_dir())
        finally:
            backends.cleanup_g3_graph_workspace(ws_path)
        self.assertFalse(ws_path.exists())


class TestDeepSeekRoute2FCAndFallback(unittest.TestCase):
    def test_deepseek_g2_fc_multiturn_and_locked_cutoff(self) -> None:
        ev = _make_sample_event()
        prompt = schemas.build_eval_prompt(ev, "G2", agentic_hint=backends.build_agentic_hint("deepseek", "G2"))

        rag_calls = []

        def fake_rag(query: str, cutoff_ts: str, top_k: int = 6, max_chars: int = 8000, exclude_source_id=None) -> dict:
            self.assertEqual(exclude_source_id, ev["source_id"])
            rag_calls.append((query, cutoff_ts, top_k))
            return {
                "context_text": f"[RAG命中 query={query} cutoff={cutoff_ts}] 历史研报摘要...",
                "refs": [f"doc_{len(rag_calls)}"],
                "latency_sec": 0.01,
                "backend": "fake_rag",
            }

        turn = {"n": 0}

        def fake_post(url, headers=None, json=None, timeout=None):  # noqa: A002
            turn["n"] += 1
            self.assertIn("tools", json)
            self.assertEqual(json["tools"][0]["function"]["name"], "search_rag")
            if turn["n"] == 1:
                # 刻意在参数里塞入未来 cutoff_ts，验证系统硬传 event.detected_at 覆盖之
                return _FakeHTTPResp(
                    200,
                    {
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": "",
                                    "tool_calls": [
                                        {
                                            "id": "call_1",
                                            "type": "function",
                                            "function": {
                                                "name": "search_rag",
                                                "arguments": '{"query": "甲骨文 OCI 预期", "cutoff_ts": "2099-12-31T00:00:00+08:00"}',
                                            },
                                        }
                                    ],
                                }
                            }
                        ],
                        "usage": {"prompt_tokens": 300, "completion_tokens": 40},
                    },
                )
            if turn["n"] == 2:
                return _FakeHTTPResp(
                    200,
                    {
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": "",
                                    "tool_calls": [
                                        {
                                            "id": "call_2",
                                            "type": "function",
                                            "function": {
                                                "name": "search_rag",
                                                "arguments": '{"query": "CoreWeave 算力链"}',
                                            },
                                        }
                                    ],
                                }
                            }
                        ],
                        "usage": {"prompt_tokens": 550, "completion_tokens": 35},
                    },
                )
            return _FakeHTTPResp(
                200,
                {
                    "choices": [{"message": {"role": "assistant", "content": _sample_valid_pred_json()}}],
                    "usage": {"prompt_tokens": 900, "completion_tokens": 260},
                },
            )

        with mock.patch.object(schemas, "load_secret", return_value="sk-fake-ds-key-0001"):
            with mock.patch.object(backends.requests, "post", side_effect=fake_post):
                res = backends.run_deepseek(
                    prompt=prompt, mode="G2", timeout_sec=60, event=ev, mock=False, rag_retriever=fake_rag
                )

        self.assertEqual(res.error_msg, "")
        self.assertEqual(res.effort_override, "chat_fc")
        self.assertEqual(res.tool_calls, 2)
        self.assertEqual(len(rag_calls), 2)
        # 严格校验两次检索均锁定使用 event["detected_at"]，拒绝 2099 篡改
        self.assertTrue(all(c[1] == ev["detected_at"] for c in rag_calls))
        self.assertEqual(res.retrieved_refs, ["doc_1", "doc_2"])
        self.assertEqual(res.prompt_tokens, 1750)
        self.assertEqual(res.completion_tokens, 335)
        self.assertIsNotNone(schemas.extract_json_prediction(res.raw_text))

    def test_deepseek_g3_fc_multiturn_three_tools(self) -> None:
        ev = _make_sample_event(snapshot_dir="/tmp/snap_g3")
        prompt = schemas.build_eval_prompt(ev, "G3", agentic_hint=backends.build_agentic_hint("deepseek", "G3"))

        dispatch_calls = []

        def fake_dispatch(tool_name: str, arguments: dict, cutoff_ts: str, snapshot_dir: str | None = None) -> dict:
            dispatch_calls.append((tool_name, arguments, cutoff_ts, snapshot_dir))
            return {"tool": tool_name, "node": arguments.get("node", "甲骨文"), "summary": "ok", "refs": [f"node:{tool_name}"]}

        turn = {"n": 0}

        def fake_post(url, headers=None, json=None, timeout=None):  # noqa: A002
            turn["n"] += 1
            tool_names = {t["function"]["name"] for t in json["tools"]}
            self.assertEqual(tool_names, {"list_graph_nodes", "read_fast_node", "read_slow_node"})
            if turn["n"] == 1:
                return _FakeHTTPResp(
                    200,
                    {
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": "",
                                    "tool_calls": [
                                        {
                                            "id": "g_1",
                                            "type": "function",
                                            "function": {"name": "list_graph_nodes", "arguments": '{"query": "甲骨文"}'},
                                        }
                                    ],
                                }
                            }
                        ],
                        "usage": {"prompt_tokens": 320, "completion_tokens": 30},
                    },
                )
            if turn["n"] == 2:
                return _FakeHTTPResp(
                    200,
                    {
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": "",
                                    "tool_calls": [
                                        {
                                            "id": "g_2",
                                            "type": "function",
                                            "function": {"name": "read_fast_node", "arguments": '{"node": "甲骨文", "cutoff_ts": "2099-01-01"}'},
                                        },
                                        {
                                            "id": "g_3",
                                            "type": "function",
                                            "function": {"name": "read_slow_node", "arguments": '{"node": "甲骨文"}'},
                                        },
                                    ],
                                }
                            }
                        ],
                        "usage": {"prompt_tokens": 600, "completion_tokens": 50},
                    },
                )
            return _FakeHTTPResp(
                200,
                {
                    "choices": [{"message": {"role": "assistant", "content": _sample_valid_pred_json()}}],
                    "usage": {"prompt_tokens": 1000, "completion_tokens": 270},
                },
            )

        with mock.patch.object(schemas, "load_secret", return_value="sk-fake-ds-key-0002"):
            with mock.patch.object(backends.requests, "post", side_effect=fake_post):
                res = backends.run_deepseek(
                    prompt=prompt,
                    mode="G3",
                    timeout_sec=60,
                    event=ev,
                    mock=False,
                    graph_tool_dispatcher=fake_dispatch,
                )

        self.assertEqual(res.error_msg, "")
        self.assertEqual(res.effort_override, "chat_fc")
        self.assertEqual(res.tool_calls, 3)
        self.assertEqual([c[0] for c in dispatch_calls], ["list_graph_nodes", "read_fast_node", "read_slow_node"])
        self.assertTrue(all(c[2] == ev["detected_at"] for c in dispatch_calls))
        self.assertTrue(all(c[3] == "/tmp/snap_g3" for c in dispatch_calls))
        # 验证参数中试图夹带的 cutoff_ts 已被剥离
        self.assertNotIn("cutoff_ts", dispatch_calls[1][1])
        self.assertIsNotNone(schemas.extract_json_prediction(res.raw_text))

    def test_deepseek_g2_fc_error_auto_fallback_route1(self) -> None:
        ev = _make_sample_event()
        prompt = schemas.build_eval_prompt(ev, "G2", agentic_hint=backends.build_agentic_hint("deepseek", "G2"))

        fb_rag_calls = []

        def fake_rag(query: str, cutoff_ts: str, top_k: int = 8, max_chars: int = 10000, exclude_source_id=None) -> dict:
            self.assertEqual(exclude_source_id, ev["source_id"])
            fb_rag_calls.append((query, cutoff_ts))
            return {
                "context_text": f"[R1-FALLBACK-RAG cutoff={cutoff_ts}] 补跑注入语料",
                "refs": ["fallback_rag_doc_1"],
                "latency_sec": 0.01,
                "backend": "fake_rag",
            }

        http_calls = []

        def fake_post(url, headers=None, json=None, timeout=None):  # noqa: A002
            http_calls.append(json)
            if "tools" in json:
                # 模拟 FC 请求报错
                return _FakeHTTPResp(400, {"error": {"message": "function calling temporary error"}})
            # 路线 1 兜底补跑（不带 tools，prompt 中包含注入语料）
            self.assertIn("[R1-FALLBACK-RAG", json["messages"][-1]["content"])
            return _FakeHTTPResp(
                200,
                {
                    "choices": [{"message": {"role": "assistant", "content": _sample_valid_pred_json()}}],
                    "usage": {"prompt_tokens": 820, "completion_tokens": 230},
                },
            )

        with mock.patch.object(schemas, "load_secret", return_value="sk-fake-ds-key-0003"):
            with mock.patch.object(backends.requests, "post", side_effect=fake_post):
                res = backends.run_deepseek(
                    prompt=prompt, mode="G2", timeout_sec=60, event=ev, mock=False, rag_retriever=fake_rag
                )

        self.assertEqual(res.error_msg, "")
        self.assertEqual(res.effort_override, "chat_fc_fallback_r1")
        self.assertEqual(len(fb_rag_calls), 1)
        self.assertEqual(fb_rag_calls[0][1], ev["detected_at"])
        self.assertEqual(len(http_calls), 2)
        self.assertNotIn("tools", http_calls[1])
        self.assertIn("fallback_rag_doc_1", res.retrieved_refs)
        self.assertGreater(res.context_chars, 0)
        self.assertIsNotNone(schemas.extract_json_prediction(res.raw_text))

    def test_deepseek_g3_fc_exceed_max_rounds_auto_fallback_route1(self) -> None:
        ev = _make_sample_event()
        prompt = schemas.build_eval_prompt(ev, "G3", agentic_hint=backends.build_agentic_hint("deepseek", "G3"))

        compiler_calls = []

        def fake_compiler(event: dict, cutoff_ts: str, max_chars: int = 10000) -> dict:
            compiler_calls.append((event["event_id"], cutoff_ts))
            return {
                "context_text": f"[R1-FALLBACK-GRAPH cutoff={cutoff_ts}] 甲骨文->CoreWeave/DELL 二阶图谱上下文",
                "refs": ["node:甲骨文", "node:CoreWeave"],
                "latency_sec": 0.01,
                "backend": "fake_compiler",
            }

        def fake_dispatch(tool_name: str, arguments: dict, cutoff_ts: str) -> dict:
            return {"ok": True, "node": arguments.get("node", "甲骨文")}

        fc_turns = {"n": 0}

        def fake_post(url, headers=None, json=None, timeout=None):  # noqa: A002
            if "tools" in json:
                fc_turns["n"] += 1
                # 连续 5 轮持续调用工具，永不直接输出最终 JSON
                return _FakeHTTPResp(
                    200,
                    {
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": "",
                                    "tool_calls": [
                                        {
                                            "id": f"loop_{fc_turns['n']}",
                                            "type": "function",
                                            "function": {"name": "read_fast_node", "arguments": '{"node": "甲骨文"}'},
                                        }
                                    ],
                                }
                            }
                        ],
                        "usage": {"prompt_tokens": 200, "completion_tokens": 25},
                    },
                )
            # 超过 5 轮后触发路线 1 兜底补跑
            self.assertIn("[R1-FALLBACK-GRAPH", json["messages"][-1]["content"])
            return _FakeHTTPResp(
                200,
                {
                    "choices": [{"message": {"role": "assistant", "content": _sample_valid_pred_json()}}],
                    "usage": {"prompt_tokens": 950, "completion_tokens": 240},
                },
            )

        with mock.patch.object(schemas, "load_secret", return_value="sk-fake-ds-key-0004"):
            with mock.patch.object(backends.requests, "post", side_effect=fake_post):
                res = backends.run_deepseek(
                    prompt=prompt,
                    mode="G3",
                    timeout_sec=60,
                    event=ev,
                    mock=False,
                    graph_tool_dispatcher=fake_dispatch,
                    graph_compiler=fake_compiler,
                )

        self.assertEqual(fc_turns["n"], 5)
        self.assertEqual(len(compiler_calls), 1)
        self.assertEqual(compiler_calls[0][1], ev["detected_at"])
        self.assertEqual(res.error_msg, "")
        self.assertEqual(res.effort_override, "chat_fc_fallback_r1")
        self.assertEqual(res.tool_calls, 5)
        self.assertGreater(res.context_chars, 0)
        self.assertIn("node:CoreWeave", res.retrieved_refs)
        self.assertIsNotNone(schemas.extract_json_prediction(res.raw_text))

    def test_only_deepseek_uses_route1_fallback_flag_in_race(self) -> None:
        with tempfile.TemporaryDirectory(prefix="live_eval_ds_r1_") as td:
            store_dir = pathlib.Path(td) / "store"
            ev = _make_sample_event()
            race = live_race.run_race(
                event=ev,
                models="deepseek,hydrogen,codex_6luna",
                modes="G2,G3",
                mock=True,
                mock_behavior={"sleep_sec": 0.01},
                ds_fallback_route1=True,
                store_dir=store_dir,
            )
            by_id = {r["run_id"]: r for r in race["runs"]}
            # 仅 DeepSeek 标记 chat_fc_fallback_r1
            self.assertEqual(by_id["deepseek__G2"]["effort"], "chat_fc_fallback_r1")
            self.assertEqual(by_id["deepseek__G3"]["effort"], "chat_fc_fallback_r1")
            # Hydrogen 与 Codex 保持路线 2（effort="low"，自主 tool_calls > 0）
            for rid in ("hydrogen__G2", "hydrogen__G3", "codex_6luna__G2", "codex_6luna__G3"):
                self.assertEqual(by_id[rid]["effort"], "low")
                self.assertGreater(by_id[rid]["tool_calls"], 0)

    def test_deepseek_g4_two_round_tavily_reasoner(self) -> None:
        ev = _make_sample_event()
        prompt = schemas.build_eval_prompt(ev, "G4")
        call_log = []

        def fake_post(url, headers=None, json=None, timeout=None):  # noqa: A002
            call_log.append((url, json))
            if "deepseek.com" in url and json["model"] == "deepseek-v4-pro" and (json.get("thinking") or {}).get("type") == "disabled":
                return _FakeHTTPResp(
                    200,
                    {
                        "choices": [{"message": {"content": '["Oracle OCI Q2 consensus", "CoreWeave AI capex impact"]'}}],
                        "usage": {"prompt_tokens": 110, "completion_tokens": 25},
                    },
                )
            if "tavily.com" in url:
                self.assertEqual(json["search_depth"], "advanced")
                self.assertEqual(json["max_results"], 5)
                q = json["query"]
                return _FakeHTTPResp(
                    200,
                    {
                        "answer": f"Summary for {q}",
                        "results": [
                            {
                                "title": f"Article for {q}",
                                "url": f"https://news.test/{len(call_log)}",
                                "content": "Detailed consensus and capex analysis.",
                            }
                        ],
                    },
                )
            if "deepseek.com" in url and json["model"] == "deepseek-v4-pro" and (json.get("thinking") or {}).get("type") == "enabled":
                self.assertNotIn("temperature", json)
                return _FakeHTTPResp(
                    200,
                    {
                        "choices": [{"message": {"content": _sample_valid_pred_json()}}],
                        "usage": {"prompt_tokens": 1500, "completion_tokens": 400},
                    },
                )
            raise AssertionError(f"Unexpected POST: {url}")

        with mock.patch.object(schemas, "load_secret", side_effect=["sk-fake-deepseek-key-9999", "tvly-fake-key-8888"]):
            with mock.patch.object(backends.requests, "post", side_effect=fake_post):
                res = backends.run_deepseek(prompt=prompt, mode="G4", timeout_sec=60, event=ev, mock=False)

        self.assertEqual(res.error_msg, "")
        self.assertEqual(res.effort_override, "reasoner")
        self.assertEqual(res.prompt_tokens, 1610)
        self.assertEqual(res.completion_tokens, 425)
        self.assertEqual(res.tool_calls, 2)
        self.assertEqual(len(res.retrieved_refs), 2)
        parsed = schemas.extract_json_prediction(res.raw_text)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["surprise_verdict"], "低于预期")


class TestConcurrentRaceRouterAndDashboard(unittest.TestCase):
    def test_full_18_entrant_mock_race_and_dashboard_g1_g2_g3_g4_g5(self) -> None:
        with tempfile.TemporaryDirectory(prefix="live_eval_test_") as td:
            store_dir = pathlib.Path(td) / "store"
            ev = _make_sample_event()

            t_start = time.monotonic()
            race = live_race.run_race(
                event=ev,
                mock=True,
                mock_behavior={"sleep_sec": 0.08},
                store_dir=store_dir,
            )
            wall_sec = time.monotonic() - t_start

            # 1) 验证真并发：18 选手各睡 0.08s（串行需 >= 1.2s），并发应在远小于 0.9s 内完成
            self.assertLess(wall_sec, 0.9, f"Expected concurrent execution, got wall_sec={wall_sec:.3f}s")

            # 2) 验证全部 18 位选手成功且模式命名严格为 G1/G2/G3/G4/G5
            self.assertEqual(race["entrants_count"], 18)
            self.assertEqual(race["ok_count"], 18)
            self.assertEqual(race["timeout_count"], 0)
            self.assertEqual(race["error_count"], 0)

            runs = race["runs"]
            self.assertEqual(len(runs), 18)
            g1_runs = [r for r in runs if r["mode"] == "G1"]
            g2_runs = [r for r in runs if r["mode"] == "G2"]
            g3_runs = [r for r in runs if r["mode"] == "G3"]
            g4_runs = [r for r in runs if r["mode"] == "G4"]
            self.assertEqual(len(g1_runs), 4)
            self.assertEqual(len(g2_runs), 4)
            self.assertEqual(len(g3_runs), 4)
            self.assertEqual(len(g4_runs), 3)
            g5 = [r for r in runs if r["mode"] == "G5"]
            self.assertEqual({r["model_family"] for r in g5}, {"deepseek","hydrogen","codex_6luna"})
            for r in g5:
                self.assertNotIn('"tier"', json.dumps(r["prediction"]))
                self.assertTrue(any(ref.startswith("https://") for ref in r["retrieved_refs"]))
            self.assertNotIn("codex_63astra__G4", {r["run_id"] for r in runs})

            self.assertTrue(all(r["tool_calls"] == 0 for r in g1_runs))
            self.assertTrue(all(r["tool_calls"] >= 1 for r in g2_runs))
            self.assertTrue(all(r["tool_calls"] >= 1 for r in g3_runs))
            self.assertTrue(all(r["tool_calls"] >= 1 and len(r["retrieved_refs"]) >= 1 for r in g4_runs))

            # 3) 验证文件落盘：events / races / evolution_queue / dashboard.html
            race_path = store_dir / "races" / f"{ev['event_id']}.json"
            self.assertTrue(race_path.exists())
            q_items = post_race_router.list_queue(queue_path=store_dir / "evolution_queue.jsonl", status="pending")
            self.assertEqual(len(q_items), 1)
            self.assertEqual(q_items[0]["route"], "pipeline_a")

            # 4) 写入行情回填文件并塞入含 XSS 与 DS 路线1回退的第二个事件，验证看板完整渲染
            quotes_payload = {
                "event_id": ev["event_id"],
                "runs": {
                    "deepseek__G3": {
                        "assets": [
                            {
                                "asset": "甲骨文",
                                "ticker": "ORCL",
                                "direction": "bearish",
                                "entry_price": 176.50,
                                "ret_30m": -0.024,  # bearish + 下跌 => +2.40% 策略收益
                                "ret_2h": -0.038,
                                "ret_1d": -0.052,
                            },
                            {
                                "asset": "CoreWeave",
                                "ticker": "CRWV",
                                "entry_price": 42.10,
                                "ret_30m": -0.015,
                                "ret_2h": -0.020,
                            },
                        ]
                    },
                    "deepseek__G1": {
                        "assets": [
                            {
                                "asset": "甲骨文",
                                "ticker": "ORCL",
                                "direction": "bearish",
                                "entry_price": 176.50,
                                "ret_30m": 0.010,  # 反向亏损 -1.00%
                                "ret_2h": 0.015,
                                "ret_1d": -0.005,
                            }
                        ]
                    },
                },
            }
            (store_dir / "quotes" / f"{ev['event_id']}.json").write_text(
                json.dumps(quotes_payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )

            xss_ev = _make_sample_event(
                event_id="live-20261214-220000-wscn-900002",
                source_kind="vip_article",
                title='<script>alert("xss")</script> 法国预算危机与黄金定价',
            )
            live_race.run_race(
                event=xss_ev,
                models="deepseek",
                modes="G2,G3",
                mock=True,
                mock_behavior={"sleep_sec": 0.01},
                ds_fallback_route1=True,
                store_dir=store_dir,
            )

            dash_path, stats = dashboard.build_dashboard(store_dir=store_dir)
            self.assertTrue(dash_path.exists())
            html_content = dash_path.read_text(encoding="utf-8")

            # 零外部 CDN 校验
            self.assertIsNone(re.search(r'<link[^>]+https?://', html_content, re.I))
            self.assertIsNone(re.search(r'<script[^>]+src=', html_content, re.I))

            # XSS 已安全转义
            self.assertNotIn('<script>alert("xss")</script>', html_content)
            self.assertIn("&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;", html_content)

            # 统一口径 G1/G2/G3/G4/G5、无 G0、展示 tool_calls 与 DS 路线1回退标记
            self.assertIn("G1 (裸LLM)", html_content)
            self.assertIn("G2 (同源RAG)", html_content)
            self.assertIn("G3 (双层图谱)", html_content)
            self.assertIn("G4 (DeepResearch)", html_content)
            self.assertNotIn("mode-g0", html_content)
            self.assertNotIn(">G0<", html_content)
            self.assertIn("自主查图/检索", html_content)
            self.assertIn("DS 路线1回退", html_content)
            self.assertIn("chat_fc_fallback_r1", html_content)

            # 核心聚合统计校验
            self.assertEqual(stats["events_count"], 2)
            self.assertEqual(stats["completed_races_count"], 2)
            self.assertEqual(stats["overall"]["total"], 20)  # 18 + 2
            self.assertEqual(stats["overall"]["ok"], 20)
            self.assertEqual(stats["overall"]["fallback_r1_count"], 2)
            self.assertIsNotNone(stats["by_mode"]["G3"]["avg_returns"]["30m"])
            self.assertGreater(stats["by_mode"]["G3"]["avg_returns"]["30m"], 0.0)
            self.assertIn("不参跑", html_content)
            self.assertIn("Model × Mode 二维对比矩阵", html_content)
            self.assertIn("t_done+1m Open", html_content)

    def test_timeout_bad_json_and_exception_isolation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="live_eval_fault_") as td:
            store_dir = pathlib.Path(td) / "store"
            ev = _make_sample_event(event_id="live-20261214-230000-fault")
            faults = {
                "sleep_sec": 0.01,
                "codex_6luna__G4": {"force_timeout": True},
                "deepseek__G1": {"force_bad_json": True},
                "hydrogen__G2": {"force_exception": "simulated crash"},
            }
            race = live_race.run_race(
                event=ev,
                mock=True,
                mock_behavior=faults,
                store_dir=store_dir,
            )
            self.assertEqual(race["entrants_count"], 18)
            self.assertEqual(race["ok_count"], 15)
            self.assertEqual(race["timeout_count"], 1)
            self.assertEqual(race["error_count"], 2)

            by_id = {r["run_id"]: r for r in race["runs"]}
            self.assertEqual(by_id["codex_6luna__G4"]["status"], "timeout")
            self.assertEqual(by_id["deepseek__G1"]["status"], "error")
            self.assertIsNone(by_id["deepseek__G1"]["prediction"])
            self.assertEqual(by_id["hydrogen__G2"]["status"], "error")
            self.assertIn("simulated crash", by_id["hydrogen__G2"]["error_msg"])
            self.assertEqual(by_id["deepseek__G3"]["status"], "ok")
            self.assertIsNotNone(by_id["deepseek__G3"]["prediction"])

            _, stats = dashboard.build_dashboard(store_dir=store_dir)
            self.assertAlmostEqual(stats["overall"]["json_compliance"], 15 / 18, places=4)

    def test_post_race_router_routes_dedup_and_consume(self) -> None:
        with tempfile.TemporaryDirectory(prefix="live_eval_router_") as td:
            qpath = pathlib.Path(td) / "evolution_queue.jsonl"
            e_flash = _make_sample_event(event_id="evt-flash-1", source_kind="live_flash")
            e_cal = _make_sample_event(event_id="evt-cal-1", source_kind="macro_calendar")
            e_vip = _make_sample_event(event_id="evt-vip-1", source_kind="vip_article")

            r1 = post_race_router.enqueue_for_evolution(e_flash, queue_path=qpath)
            r2 = post_race_router.enqueue_for_evolution(e_cal, queue_path=qpath)
            r3 = post_race_router.enqueue_for_evolution(e_vip, queue_path=qpath)
            r1_dup = post_race_router.enqueue_for_evolution(e_flash, queue_path=qpath)

            self.assertEqual(r1["route"], "pipeline_a")
            self.assertEqual(r2["route"], "pipeline_a")
            self.assertEqual(r3["route"], "pipeline_b")
            self.assertTrue(r1_dup.get("already_queued"))

            pipe_a = post_race_router.list_queue(queue_path=qpath, status="pending", route="pipeline_a")
            pipe_b = post_race_router.list_queue(queue_path=qpath, status="pending", route="pipeline_b")
            self.assertEqual(len(pipe_a), 2)
            self.assertEqual(len(pipe_b), 1)

            updated = post_race_router.mark_consumed(["evt-flash-1", "evt-vip-1"], queue_path=qpath, note="done")
            self.assertEqual(updated, 2)
            pending_left = post_race_router.list_queue(queue_path=qpath, status="pending")
            self.assertEqual([x["event_id"] for x in pending_left], ["evt-cal-1"])

            st = post_race_router.queue_stats(queue_path=qpath)
            self.assertEqual(st["total"], 3)
            self.assertEqual(st["pending"], 1)
            self.assertEqual(st["consumed"], 2)

    def test_cli_live_race_smoke_with_ds_fallback_flag(self) -> None:
        with tempfile.TemporaryDirectory(prefix="live_eval_cli_") as td:
            tpath = pathlib.Path(td)
            ev_path = tpath / "evt.json"
            store_dir = tpath / "store"
            ev_path.write_text(json.dumps(_make_sample_event(), ensure_ascii=False), encoding="utf-8")

            script = pathlib.Path(__file__).resolve().parent / "live_race.py"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--event",
                    str(ev_path),
                    "--models",
                    "deepseek,hydrogen",
                    "--modes",
                    "G1,G2,G3",
                    "--mock",
                    "--ds-fallback-route1",
                    "--store-dir",
                    str(store_dir),
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            out = json.loads(proc.stdout)
            self.assertEqual(out["entrants"], 6)
            self.assertEqual(out["ok"], 6)
            self.assertTrue(out["ds_fallback_route1"])
            self.assertTrue(pathlib.Path(out["race_file"]).exists())
            self.assertTrue(pathlib.Path(out["dashboard_file"]).exists())
            self.assertEqual(out["evolution_route"], "pipeline_a")

            race_data = json.loads(pathlib.Path(out["race_file"]).read_text(encoding="utf-8"))
            by_id = {r["run_id"]: r for r in race_data["runs"]}
            self.assertEqual(by_id["deepseek__G1"]["effort"], "chat")
            self.assertEqual(by_id["deepseek__G2"]["effort"], "chat_fc_fallback_r1")
            self.assertEqual(by_id["deepseek__G3"]["effort"], "chat_fc_fallback_r1")
            self.assertEqual(by_id["hydrogen__G2"]["effort"], "low")
            self.assertEqual(by_id["hydrogen__G3"]["effort"], "low")

    def test_dashboard_parses_market_quote_tracker_schema(self) -> None:
        """验证与 market/quote_tracker.py 产出的 store/quotes/<event_id>.json 契约 100% 兼容（含 0.0 零收益与 pending 窗口）。"""
        with tempfile.TemporaryDirectory(prefix="live_eval_mkt_") as td:
            store_dir = pathlib.Path(td) / "store"
            ev = _make_sample_event(event_id="live-20261214-231500-mkt")
            live_race.run_race(
                event=ev,
                models="deepseek",
                modes="G3",
                mock=True,
                mock_behavior={"sleep_sec": 0.01},
                store_dir=store_dir,
            )
            quote_doc = {
                "event_id": ev["event_id"],
                "updated_at": "2026-12-14T22:10:00+08:00",
                "status": "partial",
                "run_count": 1,
                "runs": [
                    {
                        "run_id": "deepseek__G3",
                        "model_family": "deepseek",
                        "mode": "G3",
                        "assets": [
                            {
                                "asset": "甲骨文",
                                "hint_ticker": "ORCL",
                                "ticker": "ORCL",
                                "direction": "bearish",
                                "entry_status": "filled",
                                "entry_price": 175.0,
                                "entry_ts_iso": "2026-12-14T21:31:00+08:00",
                                "session_type": "continuous_intraday",
                                "windows": {
                                    "30m": {"status": "filled", "raw_ret": -0.02, "signed_ret": 0.02, "hit": True},
                                    "2h": {"status": "filled", "raw_ret": 0.0, "signed_ret": 0.0, "hit": False},
                                    "1d": {"status": "pending", "raw_ret": None, "signed_ret": None},
                                },
                            }
                        ],
                        "summary": {
                            "evaluated_assets": 1,
                            "unresolved_assets": 0,
                            "by_window": {
                                "30m": {"filled": 1, "pending": 0, "mean_signed_ret": 0.02, "hit_rate": 1.0},
                                "2h": {"filled": 1, "pending": 0, "mean_signed_ret": 0.0, "hit_rate": 0.0},
                                "1d": {"filled": 0, "pending": 1, "mean_signed_ret": None, "hit_rate": None},
                            },
                        },
                    }
                ],
            }
            (store_dir / "quotes" / f"{ev['event_id']}.json").write_text(
                json.dumps(quote_doc, ensure_ascii=False, indent=2), encoding="utf-8"
            )

            dash_path, stats = dashboard.build_dashboard(store_dir=store_dir)
            self.assertTrue(dash_path.exists())
            g3 = stats["by_mode"]["G3"]
            self.assertAlmostEqual(g3["avg_returns"]["30m"], 0.02, places=6)
            self.assertAlmostEqual(g3["win_rates"]["30m"], 1.0, places=6)
            self.assertAlmostEqual(g3["avg_returns"]["2h"], 0.0, places=6)
            self.assertIsNone(g3["win_rates"]["2h"])
            self.assertIsNone(g3["avg_returns"]["1d"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
