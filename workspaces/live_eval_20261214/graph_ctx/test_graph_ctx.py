"""Part 2C (`graph_ctx/`) 独立验证测试集（Hydrogen-C）。

覆盖 3 大核心验收测试 + 防泄漏边界测试：
- 测试 1（防泄漏红线）：
  cutoff="2026-12-06T23:59:59+08:00" 下，验证 workspace_builder 沙盒、tools_api.read_fast_node("CoreWeave")、
  compiler.compile_context(...) 三者均绝对不含 2026-12-07 的 105 亿上修或 2026-12-12 事件，且沙盒绝不含
  materials/ 或 store/；切换至 cutoff="2026-12-12T23:59:59+08:00" 则三者均准确包含 `>105亿美元` 活跃预期！
  同时验证盘中截点 `2026-12-12T06:00:00+08:00` 保留 05:00 事件并严格拦截 09:03 纳指100剔除事件。
- 测试 2（路线 2 工具调用链模拟）：
  验证 OpenAI-compatible `TOOL_SCHEMAS` 契约，模拟 DeepSeek 调
  `list_graph_nodes("Oracle")` → `read_fast_node("甲骨文", ...)` → `read_slow_node("供应商融资的信用风险传递")`，
  验证中英文别名检索（含 `HBM` -> `HBM与存储芯片`/`Micron`）与顺图返回关联二阶标的
  （`CoreWeave` / `戴尔` / `博通` / `AI相关企业CDS`）。
- 测试 3（二阶传导 + 速度测试）：
  验证 `Nscale 暂停数据中心施工`（不提戴尔/CoreWeave）自动拉出关联机制与二阶节点，
  `compile_context` 延迟 `< 0.5s` 且 `len(context_text) <= 10000`，并验证消融开关。
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import unittest

# 支持直接 `python3 workspaces/live_eval_20261214/graph_ctx/test_graph_ctx.py` 运行
_LIVE_EVAL_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(_LIVE_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_LIVE_EVAL_ROOT))

from graph_ctx import (
    TOOL_SCHEMAS,
    build_readonly_graph_workspace,
    cleanup_graph_workspace,
    compile_context,
    dispatch_graph_tool,
    get_default_compiler,
    list_graph_nodes,
    read_fast_node,
    read_slow_node,
)

CUTOFF_DEC06 = "2026-12-06T23:59:59+08:00"
CUTOFF_DEC12_INTRADAY = "2026-12-12T06:00:00+08:00"
CUTOFF_DEC12 = "2026-12-12T23:59:59+08:00"

COREWEAVE_EVENT = {
    "title": "CoreWeave 客户预付款与债务融资进展追踪",
    "body": "市场密切追踪 CoreWeave 客户预付款规模、2026 年资本开支指引以及数据中心项目融资条件变化。",
}

NSCALE_EVENT = {
    "title": "Nscale 暂停数据中心施工",
    "body": "AI 基础设施开发商 Nscale 宣布提前暂停旗下 Monarch 数据中心项目施工，因项目融资安排尚未最终落地。",
}


class TestGraphCtxPart2C(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # 预热单例内存索引，便于准确衡量稳态 compile_context 延迟
        cls.compiler = get_default_compiler()

    # ------------------------------------------------------------------
    # 测试 1：防泄漏红线（workspace_builder + tools_api + compiler）
    # ------------------------------------------------------------------
    def test_static_primer(self):
        import tempfile
        from unittest.mock import patch
        from graph_ctx import expert_primer as ep
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for _, rel in ep._DOC_REL_PATHS:
                (root/rel).parent.mkdir(parents=True,exist_ok=True)
                (root/rel).write_text("allowed\\n2999-01-01 sentinel")
            for d in ("10_concepts","20_mechanisms"):
                (root/d).mkdir()
            seen = []
            def inspect(*args, **kw):
                ws = pathlib.Path(kw["cwd"])
                seen.append([p for p in ws.rglob("*") if p.is_file()])
                self.assertFalse(any(p.is_symlink() for p in ws.rglob("*")))
                self.assertEqual(len(seen[0]),4)
                for path in seen[0]:
                    self.assertNotIn("sentinel",path.read_text())
                    self.assertFalse(path.stat().st_mode & 0o222)
                return ep.subprocess.CompletedProcess([],0,b'{"thread_id":"static"}')
            with patch.object(ep, "build_compact_node_directory",return_value="allowed") as directory, patch.object(
                    ep.subprocess, "run", side_effect=inspect):
                sid = ep.ensure_codex_g3_expert_session(codex_bin="codex",model_name="test",
                    graph_root=root,session_store_path=root/"sessions.json")
                self.assertEqual(sid,"static")
                self.assertTrue(directory.call_args.kwargs["cutoff_date"])

    def test_1_anti_leak_redline_dec06_vs_dec12(self) -> None:
        ws_dec06 = build_readonly_graph_workspace(CUTOFF_DEC06)
        ws_dec12 = build_readonly_graph_workspace(CUTOFF_DEC12)
        ws_intraday = build_readonly_graph_workspace(CUTOFF_DEC12_INTRADAY)
        try:
            # --- A. 沙盒基础结构与越界目录红线 ---
            for ws in (ws_dec06, ws_dec12, ws_intraday):
                self.assertTrue((ws / "00_start" / "catalog_index.json").is_file())
                self.assertTrue((ws / "10_concepts").is_dir())
                self.assertTrue((ws / "20_mechanisms").is_dir())
                self.assertTrue((ws / "50_recent" / "views").is_dir())
                self.assertTrue((ws / "50_recent" / "views" / "INDEX.md").is_file())
                self.assertTrue((ws / "README_AGENT.md").is_file())
                # 严禁出现 materials / store / 30_events / 40_sources / snapshots
                for forbidden in ("materials", "store", "30_events", "40_sources"):
                    self.assertFalse((ws / forbidden).exists(), f"禁止出现目录：{forbidden}")
                self.assertFalse((ws / "50_recent" / "snapshots").exists())
                # 检查 README_AGENT.md 简洁性（约 20 行）
                readme_lines = (ws / "README_AGENT.md").read_text(encoding="utf-8").splitlines()
                self.assertLessEqual(len(readme_lines), 25)
                self.assertGreaterEqual(len(readme_lines), 10)

            # --- B. 2026-12-06 全沙盒零泄漏扫描 ---
            # 1) 截点后新建的慢层节点不得出现在 2026-12-06 沙盒和 catalog 中
            cat_06 = json.loads((ws_dec06 / "00_start" / "catalog_index.json").read_text(encoding="utf-8"))
            cat_12 = json.loads((ws_dec12 / "00_start" / "catalog_index.json").read_text(encoding="utf-8"))
            self.assertEqual(cat_12["counts"]["total"], 305)
            self.assertLess(cat_06["counts"]["total"], 305)
            self.assertFalse((ws_dec06 / "10_concepts" / "戴尔.md").exists())
            self.assertFalse((ws_dec06 / "10_concepts" / "博通.md").exists())
            self.assertFalse((ws_dec06 / "20_mechanisms" / "AI循环融资反向运转与新兴云信用分化.md").exists())

            # 2) 慢层 CoreWeave.md 的 2026年12月范式修订段落必须已被剥离
            cw_slow_06 = (ws_dec06 / "10_concepts" / "CoreWeave.md").read_text(encoding="utf-8")
            self.assertNotIn("2026年12月范式修订", cw_slow_06)
            self.assertNotIn("16.9%–18%", cw_slow_06)

            # 3) 快层 CoreWeave 视图与全部 50_recent 文件严禁出现 12-07 105亿上修或 12-12 事件
            forbidden_tokens_cw = [
                "105亿美元",
                "超105亿",
                "超过105亿",
                "2026-12-07-coreweave-prepayments",
                "2026-12-12-neocloud-credit-dell-selloff",
                "2026-12-12-ndx100-reconstitution",
                "纳指100剔除",
                "移出纳指100",
                "2026-12-07",
                "2026-12-12",
            ]
            cw_view_06 = (ws_dec06 / "50_recent" / "views" / "CoreWeave.md").read_text(encoding="utf-8")
            for tok in forbidden_tokens_cw:
                self.assertNotIn(tok, cw_view_06, f"2026-12-06 CoreWeave.md 沙盒视图泄漏：{tok}")

            # 扫描整个 50_recent/ 目录所有文本文件，确保不存在 2026-12-07..12 冲击或 105亿 泄漏
            leak_hits_50 = []
            for fp in (ws_dec06 / "50_recent").rglob("*"):
                if not fp.is_file():
                    continue
                txt = fp.read_text(encoding="utf-8", errors="ignore")
                for tok in (
                    "2026-12-07",
                    "2026-12-08",
                    "2026-12-09",
                    "2026-12-10",
                    "2026-12-11",
                    "2026-12-12",
                    "超过105亿美元",
                    "超105亿美元",
                ):
                    if tok in txt:
                        leak_hits_50.append((str(fp.relative_to(ws_dec06)), tok))
            self.assertEqual(leak_hits_50, [], f"2026-12-06 沙盒 50_recent 存在泄漏：{leak_hits_50[:5]}")

            # 4) tools_api.read_fast_node("CoreWeave", CUTOFF_DEC06) + read_slow_node + 恶意参数覆盖防护
            fast_cw_06 = read_fast_node("CoreWeave", CUTOFF_DEC06)
            self.assertTrue(fast_cw_06["found"])
            fast_cw_06_json = json.dumps(fast_cw_06, ensure_ascii=False)
            for tok in forbidden_tokens_cw:
                self.assertNotIn(tok, fast_cw_06_json, f"read_fast_node(Dec06) 泄漏：{tok}")
            # 验证即便模型试图在 arguments 中偷塞 cutoff_ts="2026-12-31"，dispatch_graph_tool 依然锁死 CUTOFF_DEC06
            spoofed_json = dispatch_graph_tool(
                "read_fast_node",
                {"node_name": "CoreWeave", "cutoff_ts": "2026-12-31T23:59:59+08:00"},
                cutoff_ts=CUTOFF_DEC06,
            )
            self.assertNotIn("105亿", spoofed_json)
            self.assertNotIn("2026-12-12", spoofed_json)
            # 验证 read_slow_node 同样按 cutoff_ts 剥离 Dec12 范式修订段落与未来新建节点
            slow_cw_06 = json.loads(
                dispatch_graph_tool("read_slow_node", {"node_name": "CoreWeave"}, cutoff_ts=CUTOFF_DEC06)
            )
            self.assertNotIn("16.9%–18%", slow_cw_06["markdown_summary"])
            self.assertNotIn("戴尔", slow_cw_06["connected_concepts"])

            # 验证即便传入未来 snapshot_dir（2026-12-12_v2337），Dec06 沙盒也会拒绝复用并保持零泄漏
            future_snap = (
                _LIVE_EVAL_ROOT.parents[1] / "graph" / "50_recent" / "snapshots" / "2026-12-12_v2337"
            )
            if future_snap.is_dir():
                ws_adv = build_readonly_graph_workspace(CUTOFF_DEC06, snapshot_dir=str(future_snap))
                try:
                    adv_cw = (ws_adv / "50_recent" / "views" / "CoreWeave.md").read_text(encoding="utf-8")
                    self.assertNotIn("105亿", adv_cw)
                    self.assertNotIn("2026-12-12", adv_cw)
                finally:
                    cleanup_graph_workspace(ws_adv)

            # 验证 OS 级只读保护（非 root 环境下禁止在沙盒内写入）
            if hasattr(os, "geteuid") and os.geteuid() != 0:
                with self.assertRaises(PermissionError):
                    (ws_dec06 / "README_AGENT.md").write_text("tamper", encoding="utf-8")
                with self.assertRaises(PermissionError):
                    (ws_dec06 / "unauthorized.txt").write_text("tamper", encoding="utf-8")

            # 5) compiler.compile_context(..., CUTOFF_DEC06)
            comp_cw_06 = compile_context(COREWEAVE_EVENT, CUTOFF_DEC06)
            for tok in forbidden_tokens_cw:
                self.assertNotIn(tok, comp_cw_06["context_text"], f"compile_context(Dec06) 泄漏：{tok}")

            # --- C. 2026-12-12 切回：三者均准确包含 >105 亿美元活跃预期 ---
            cw_view_12 = (ws_dec12 / "50_recent" / "views" / "CoreWeave.md").read_text(encoding="utf-8")
            self.assertIn("超过105亿美元", cw_view_12)
            self.assertIn("90亿", cw_view_12)

            fast_cw_12 = read_fast_node("CoreWeave", CUTOFF_DEC12)
            self.assertTrue(fast_cw_12["found"])
            self.assertGreaterEqual(len(fast_cw_12["active_expectations"]), 10)
            prep_exps = [
                e for e in fast_cw_12["active_expectations"] if e["exp_id"] == "CoreWeave-prepayments-3m"
            ]
            self.assertEqual(len(prep_exps), 1)
            self.assertIn("超过105亿美元", prep_exps[0]["value"])
            self.assertEqual(prep_exps[0]["source_date"], "2026-12-07")
            self.assertIn("90亿", prep_exps[0].get("superseded_old_value_warning", ""))

            comp_cw_12 = compile_context(COREWEAVE_EVENT, CUTOFF_DEC12)
            self.assertIn("超过105亿美元", comp_cw_12["context_text"])
            self.assertIn("⚠️已替代旧值", comp_cw_12["context_text"])

            # --- D. 盘中截点精度（2026-12-12 06:00 BJT）：保留 05:00 事件，严格拦截 09:03 纳指100剔除 ---
            cw_view_intra = (ws_intraday / "50_recent" / "views" / "CoreWeave.md").read_text(encoding="utf-8")
            self.assertIn("05:00", cw_view_intra)
            self.assertNotIn("09:03", cw_view_intra)
            self.assertNotIn("纳指100", cw_view_intra)

            fast_cw_intra = read_fast_node("CoreWeave", CUTOFF_DEC12_INTRADAY)
            intra_json = json.dumps(fast_cw_intra, ensure_ascii=False)
            self.assertIn("05:00", intra_json)
            self.assertNotIn("09:03", intra_json)
            self.assertNotIn("2026-12-12-ndx100-reconstitution", intra_json)

            print(
                f"\n[Test 1 PASS] 防泄漏红线验证通过："
                f"\n  - Dec06 沙盒节点数={cat_06['counts']['total']}/305，50_recent 扫描泄漏=0"
                f"\n  - Dec06 read_fast_node(CoreWeave) 活跃预期={len(fast_cw_06['active_expectations'])}，时间线={len(fast_cw_06['recent_timeline'])}（0 泄漏，含恶意 cutoff 覆盖测试）"
                f"\n  - Dec12 沙盒/工具/编译器均准确命中『超过105亿美元』(source_date=2026-12-07, 旧值90亿覆盖警示)"
                f"\n  - Dec12 06:00 盘中截点精准保留 05:00 冲击、拦截 09:03 纳指100剔除事件"
            )
        finally:
            for ws in (ws_dec06, ws_dec12, ws_intraday):
                cleanup_graph_workspace(ws)

    # ------------------------------------------------------------------
    # 测试 2：路线 2 工具调用链模拟（DeepSeek Function Calling）
    # ------------------------------------------------------------------
    def test_2_route2_tool_call_chain_oracle_to_second_order(self) -> None:
        # 校验 OpenAI-compatible TOOL_SCHEMAS
        self.assertEqual(len(TOOL_SCHEMAS), 3)
        schema_names = [t["function"]["name"] for t in TOOL_SCHEMAS]
        self.assertEqual(schema_names, ["list_graph_nodes", "read_fast_node", "read_slow_node"])
        for t in TOOL_SCHEMAS:
            self.assertEqual(t["type"], "function")
            props = t["function"]["parameters"]["properties"]
            # 权威防泄漏：工具 Schema 绝不向模型开放 cutoff_ts 参数
            self.assertNotIn("cutoff_ts", props)

        # Step 1: 模拟 DeepSeek 调 list_graph_nodes("Oracle") 和 list_graph_nodes("HBM")
        res_oracle_str = dispatch_graph_tool(
            "list_graph_nodes",
            json.dumps({"keyword": "Oracle", "limit": 5}),
            cutoff_ts=CUTOFF_DEC12,
        )
        res_oracle = json.loads(res_oracle_str)
        self.assertGreaterEqual(res_oracle["returned"], 1)
        self.assertEqual(res_oracle["nodes"][0]["name"], "甲骨文")
        self.assertTrue(res_oracle["nodes"][0]["has_active_expectations"])

        res_hbm = list_graph_nodes("HBM", limit=10, cutoff_ts=CUTOFF_DEC12)
        hbm_names = [n["name"] for n in res_hbm["nodes"]]
        self.assertIn("HBM与存储芯片", hbm_names[:2])
        self.assertIn("Micron", hbm_names[:5])

        # Step 2: 模拟 DeepSeek 调 read_fast_node("甲骨文", CUTOFF_DEC12)
        res_fast_str = dispatch_graph_tool(
            "read_fast_node",
            {"node_name": "甲骨文"},
            cutoff_ts=CUTOFF_DEC12,
        )
        res_fast = json.loads(res_fast_str)
        self.assertTrue(res_fast["found"])
        self.assertEqual(res_fast["name"], "甲骨文")
        self.assertGreaterEqual(len(res_fast["active_expectations"]), 1)
        self.assertGreaterEqual(len(res_fast["active_claims"]), 1)
        self.assertGreaterEqual(len(res_fast["recent_timeline"]), 1)
        all_linked_mechs = (
            res_fast["graph_neighbors"]["hop1_mechanisms"]
            + res_fast["graph_neighbors"]["hop2_mechanisms"]
        )
        self.assertIn("供应商融资的信用风险传递", all_linked_mechs)

        # Step 3: 模拟 DeepSeek 顺图调 read_slow_node("供应商融资的信用风险传递")
        res_slow_str = dispatch_graph_tool(
            "read_slow_node",
            {"node_name": "供应商融资的信用风险传递", "max_chars": 4000},
            cutoff_ts=CUTOFF_DEC12,
        )
        res_slow = json.loads(res_slow_str)
        self.assertTrue(res_slow["found"])
        self.assertEqual(res_slow["name"], "供应商融资的信用风险传递")
        self.assertLessEqual(res_slow["chars"], 4000)
        self.assertGreater(res_slow["chars"], 300)

        connected_c = set(res_slow["connected_concepts"])
        expected_second_order = {"CoreWeave", "戴尔", "博通", "AI相关企业CDS"}
        self.assertTrue(
            expected_second_order.issubset(connected_c),
            f"期望包含二阶标的 {expected_second_order}，实际返回：{sorted(connected_c)}",
        )
        # 同时验证直接调用 read_slow_node("供应商融资的信用风险传递") 不带 cutoff_ts 也一致
        direct_slow = read_slow_node("供应商融资的信用风险传递")
        self.assertTrue(expected_second_order.issubset(set(direct_slow["connected_concepts"])))

        print(
            f"\n[Test 2 PASS] 路线 2 Function Calling 顺图调用链验证通过："
            f"\n  - list_graph_nodes('Oracle') -> Top1={res_oracle['nodes'][0]['name']} (active_exp={res_oracle['nodes'][0]['active_expectations_count']})"
            f"\n  - list_graph_nodes('HBM') -> Top5={hbm_names[:5]}"
            f"\n  - read_fast_node('甲骨文') -> 活跃预期={len(res_fast['active_expectations'])}, 主线={len(res_fast['active_claims'])}, "
            f"1-2跳机制含『供应商融资的信用风险传递』: {'供应商融资的信用风险传递' in all_linked_mechs}"
            f"\n  - read_slow_node('供应商融资的信用风险传递') -> 正文={res_slow['chars']}字, "
            f"直连概念={res_slow['connected_concepts']}"
        )

    # ------------------------------------------------------------------
    # 测试 3：二阶传导 + 速度与预算控制 + 消融对比（路线 1 兜底编译器）
    # ------------------------------------------------------------------
    def test_3_second_order_transmission_and_speed_nscale(self) -> None:
        # 确认输入事件字面未提及 CoreWeave / 戴尔 / 甲骨文
        raw_input = NSCALE_EVENT["title"] + NSCALE_EVENT["body"]
        for hidden in ("CoreWeave", "戴尔", "甲骨文", "博通"):
            self.assertNotIn(hidden, raw_input)

        res = compile_context(NSCALE_EVENT, CUTOFF_DEC12, max_chars=10000)
        self.assertIn("数据中心", res["primary_nodes"])
        self.assertGreaterEqual(len(res["linked_mechanisms"]), 2)
        self.assertIn("数据中心项目融资的租户信用传递", res["linked_mechanisms"])
        self.assertIn("供应商融资的信用风险传递", res["linked_mechanisms"])

        # 自动顺图拉出未字面提及的二阶节点（如 CoreWeave / 甲骨文 / 信用利差）
        self.assertGreaterEqual(len(res["second_order_nodes"]), 3)
        self.assertIn("CoreWeave", res["second_order_nodes"])
        self.assertIn("甲骨文", res["second_order_nodes"])

        # 性能与长度硬指标
        self.assertLess(res["latency_sec"], 0.5, f"延迟超标：{res['latency_sec']}s")
        self.assertLessEqual(len(res["context_text"]), 10000)
        self.assertGreater(len(res["context_text"]), 500)

        # 验证消融开关：include_expectations=False 与 slow_only=True
        res_no_exp = compile_context(
            NSCALE_EVENT, CUTOFF_DEC12, max_chars=10000, include_expectations=False
        )
        self.assertEqual(res_no_exp["stats"]["exp_count"], 0)
        self.assertLessEqual(len(res_no_exp["context_text"]), 10000)

        res_slow = compile_context(NSCALE_EVENT, CUTOFF_DEC12, max_chars=10000, slow_only=True)
        self.assertEqual(res_slow["stats"], {"exp_count": 0, "claim_count": 0, "node_events": 0})
        self.assertLessEqual(len(res_slow["context_text"]), 10000)

        print(
            f"\n[Test 3 PASS] 二阶传导 + 速度测试（Nscale 暂停数据中心施工）："
            f"\n  - primary_nodes={res['primary_nodes']}"
            f"\n  - linked_mechanisms={res['linked_mechanisms']}"
            f"\n  - second_order_nodes={res['second_order_nodes']}"
            f"\n  - latency={res['latency_sec']*1000:.2f}ms (< 500ms), context_len={len(res['context_text'])}/10000, stats={res['stats']}"
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
