"""Part 1 (watcher/) 独立隔离单元测试（全程使用 tempfile 沙盒，不触碰真实 store/）。"""
from __future__ import annotations

import datetime
import json
import os
import pathlib
import sys
import tempfile
import unittest

_WATCHER_DIR = pathlib.Path(__file__).resolve().parent
_LIVE_EVAL_ROOT = _WATCHER_DIR.parent
for _p in (str(_LIVE_EVAL_ROOT), str(_WATCHER_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import schemas  # type: ignore  # noqa: E402
from watcher.trigger_rules import (  # type: ignore  # noqa: E402
    NodeCatalog,
    evaluate_flash_trigger,
    evaluate_macro_trigger,
    is_digest_or_preview_flash,
    is_noise_flash,
    is_valid_macro_value,
)
from watcher.live_watcher import (  # type: ignore  # noqa: E402
    LiveWatcher,
    WatcherConfig,
    find_latest_snapshot_dir,
)


class TestTriggerRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = NodeCatalog()

    def test_catalog_loads_slow_and_active_expectation_nodes(self) -> None:
        self.assertGreaterEqual(len(self.catalog.all_nodes), 200)
        self.assertGreaterEqual(len(self.catalog.active_expectation_nodes), 40)
        self.assertIn("甲骨文", self.catalog.active_expectation_nodes)
        self.assertIn("CoreWeave", self.catalog.active_expectation_nodes)
        self.assertIn("黄金", self.catalog.active_expectation_nodes)
        self.assertIn("原油与Brent/WTI", self.catalog.active_expectation_nodes)

    def test_noise_filter_blocks_pure_price_ticks_and_closing_wraps(self) -> None:
        noise_cases = [
            ("", "现货黄金日内涨超1.2%，报3780美元/盎司。"),
            ("国际金价周五反弹1.3%", "周五（12月11日）纽约尾盘，现货黄金涨1.31%，报3731.87美元/盎司，本周累计下跌1.68%。"),
            ("纳斯达克100指数收涨1.3%", "标普500指数收涨19.60点，涨幅0.28%，报7066.17点，本周累计下跌3.16%。"),
            ("", "英伟达盘中跌超2.5%，现报182美元。"),
            ("", "比特币短线跳水，跌破90000美元/枚。"),
            ("美股三大指数集体收涨", "美股三大指数集体收涨，道指涨0.4%，纳指涨0.8%。"),
            ("", "现货黄金短线暴涨40美元，触及3800美元/盎司。"),
            (
                "国际金价在美国CPI发布日跌3.9%，白银跌8.1%",
                "周四（12月10日，美联储加息的次日）纽约尾盘，现货黄金跌3.91%，刷新日低至3681.65美元/盎司。",
            ),
            (
                "美股开盘：纳斯达克100指数涨0.1%，中概指数涨2.3%",
                "美股盘初，英伟达跌0.1%，戴尔跌8.7%，CoreWeave、美光至多涨2.3%。",
            ),
        ]
        for title, body in noise_cases:
            with self.subTest(title=title, body=body[:30]):
                self.assertTrue(is_noise_flash(title, body))
                dec = evaluate_flash_trigger(title, body, score=2, catalog=self.catalog)
                self.assertFalse(dec.triggered)
                self.assertTrue(dec.is_noise)
                self.assertEqual(dec.rule, "noise_filtered")

    def test_digest_preview_and_real_world_false_positive_guards(self) -> None:
        # 1) 每日早餐/要闻汇总/日程提醒绝不触发 G1–G4 赛跑（但不算纯点位水文）
        digest_cases = [
            (
                "华尔街见闻早餐 | 2026年12月11日",
                "AI担忧叠加美联储加息前景，美股重挫3%，英伟达跌超5%，美国11月CPI公布。",
            ),
            (
                "早间要闻汇总",
                "创业板指半日跌超2%，美联储官员再谈通胀与利率前景。",
            ),
            (
                "提醒：日内请重点关注（以下均为北京时间）",
                "① 08:30 2026年度TGA颁奖典礼在美国洛杉矶举行；② 17:00 IEA公布月度原油市场报告。",
            ),
        ]
        for title, body in digest_cases:
            with self.subTest(digest=title):
                self.assertTrue(is_digest_or_preview_flash(title, body))
                dec = evaluate_flash_trigger(title, body, score=3, catalog=self.catalog)
                self.assertFalse(dec.triggered)
                self.assertFalse(dec.is_noise)
                self.assertEqual(dec.rule, "digest_or_preview")

        # 2) TGA 游戏颁奖典礼不得误匹配财政部一般账户 TGA；真实 TGA 流动性变动应正常匹配
        nodes_game, _ = self.catalog.match("2026年度TGA颁奖典礼在美国洛杉矶举行")
        self.assertNotIn("财政部一般账户TGA", nodes_game)
        nodes_treasury, _ = self.catalog.match("美国财政部发债推升TGA余额至8500亿美元，抽干银行准备金。")
        self.assertIn("财政部一般账户TGA", nodes_treasury)

        # 3) 华为消费电子/汽车合作不误触，华为昇腾/芯片制裁硬事件应正常触发
        dec_hw_phone = evaluate_flash_trigger(
            "华为、苹果正面交锋，折叠屏手机市场将迎72小时对决",
            "华为、小米、苹果将接连发布各自的折叠屏旗舰手机。",
            score=1,
            catalog=self.catalog,
        )
        self.assertFalse(dec_hw_phone.triggered)

        dec_hw_ascend = evaluate_flash_trigger(
            "华为昇腾新一代算力芯片发布",
            "华为正式发布昇腾910C AI芯片，并上修2027年国产算力出货指引。",
            score=1,
            catalog=self.catalog,
        )
        self.assertTrue(dec_hw_ascend.triggered)
        self.assertEqual(dec_hw_ascend.rule, "rule2_whitelist")

        # 4) 法国财政部支持海外镍矿收购不误触“法国预算”，真实预算/不信任投票应触发
        dec_fr_nickel = evaluate_flash_trigger(
            "法国准备为NBM收购新喀里多尼亚镍交易提供支持",
            "法国财政部就收购镍生产商发表声明称交易条款将通过审核并敲定。",
            score=1,
            catalog=self.catalog,
        )
        self.assertFalse(dec_fr_nickel.triggered)

        dec_fr_budget = evaluate_flash_trigger(
            "法国2027年预算案在国民议会通过",
            "法国国民议会投票通过2027年财政预算案，缓解主权债赤字危机。",
            score=1,
            catalog=self.catalog,
        )
        self.assertTrue(dec_fr_budget.triggered)
        self.assertEqual(dec_fr_budget.rule, "rule2_whitelist")

    def test_dollar_amount_does_not_false_match_usd_node(self) -> None:
        dec = evaluate_flash_trigger(
            "某初创公司完成融资",
            "某生物科技初创公司完成100亿美元股权投资合作，用于实验室建设。",
            score=2,
            catalog=self.catalog,
        )
        self.assertNotIn("美元", dec.candidate_nodes)
        self.assertFalse(dec.triggered)

    def test_rule2_oracle_earnings_and_coreweave_cds(self) -> None:
        # 1) 甲骨文财报（即使 score=1 也应硬触发 Rule 2）
        dec_orcl = evaluate_flash_trigger(
            "甲骨文Q2财报不及预期并上修资本开支指引",
            "甲骨文第二财季营收140.6亿美元不及市场预期，同时管理层将全年资本开支指引上修至250亿美元，盘后股价暴跌11%。",
            score=1,
            catalog=self.catalog,
        )
        self.assertTrue(dec_orcl.triggered)
        self.assertEqual(dec_orcl.rule, "rule2_whitelist")
        self.assertIn("甲骨文", dec_orcl.trigger_reason)
        self.assertIn("甲骨文", dec_orcl.candidate_nodes)

        # 2) CoreWeave CDS 突发（score=1 也应硬触发 Rule 2）
        dec_crwv = evaluate_flash_trigger(
            "CoreWeave信用风险飙升",
            "CoreWeave 5年期CDS飙升至1620bp，2031年到期无担保债收益率飙升引发市场违约担忧。",
            score=1,
            catalog=self.catalog,
        )
        self.assertTrue(dec_crwv.triggered)
        self.assertEqual(dec_crwv.rule, "rule2_whitelist")
        self.assertIn("CoreWeave", dec_crwv.trigger_reason)
        self.assertIn("CoreWeave", dec_crwv.candidate_nodes)
        self.assertIn("AI相关企业CDS", dec_crwv.candidate_nodes)

        # 3) 特朗普关税实质动作 vs 纯观点评论
        dec_tariff_act = evaluate_flash_trigger(
            "特朗普宣布新关税",
            "特朗普正式签署行政令，宣布对进口半导体产品加征25%关税。",
            score=1,
            catalog=self.catalog,
        )
        self.assertTrue(dec_tariff_act.triggered)
        self.assertEqual(dec_tariff_act.rule, "rule2_whitelist")

        dec_tariff_fluff = evaluate_flash_trigger(
            "机构点评",
            "某券商策略师在研报中指出，特朗普关税前景仍存在一定不确定性，建议保持观望。",
            score=1,
            catalog=self.catalog,
        )
        self.assertFalse(dec_tariff_fluff.triggered)

        # 4) 英文短缩写边界保护（不应被子串误伤）
        dec_ascii = evaluate_flash_trigger(
            "Music festival update",
            "Community music album launch attracts metallic sculpture fans and cannabis startups.",
            score=2,
            catalog=self.catalog,
        )
        self.assertFalse(dec_ascii.triggered)

    def test_rule3_score2_active_expectation_node_hit(self) -> None:
        title = "美国参议院表决通过临时拨款法案"
        body = "美国国会参议院以82票赞成通过临时拨款法案，避免联邦政府在午夜陷入停摆。"
        dec_hi = evaluate_flash_trigger(title, body, score=2, catalog=self.catalog)
        self.assertTrue(dec_hi.triggered)
        self.assertEqual(dec_hi.rule, "rule3_node_hit")
        self.assertIn("债务上限与政府停摆", dec_hi.active_expectation_hits)
        self.assertIn("债务上限与政府停摆", dec_hi.candidate_nodes)

        # score=1 不满足 Rule 3，且不含 Rule 2 白名单对象 -> 不触发
        dec_lo = evaluate_flash_trigger(title, body, score=1, catalog=self.catalog)
        self.assertFalse(dec_lo.triggered)
        self.assertEqual(dec_lo.rule, "below_threshold")

    def test_rule1_macro_evaluation(self) -> None:
        self.assertFalse(is_valid_macro_value(""))
        self.assertFalse(is_valid_macro_value("--"))
        self.assertFalse(is_valid_macro_value("待公布"))
        self.assertTrue(is_valid_macro_value("3.1%"))

        # 3星美国CPI实际值落地 -> 触发
        dec_ok = evaluate_macro_trigger(
            {
                "country": "美国",
                "title": "11月未季调CPI年率",
                "star": 3,
                "actual": "3.1",
                "forecast": "2.9",
                "previous": "2.8",
            },
            self.catalog,
        )
        self.assertTrue(dec_ok.triggered)
        self.assertEqual(dec_ok.rule, "rule1_macro")
        self.assertTrue(dec_ok.trigger_reason.startswith("calendar_star>=3:美国"))
        self.assertIn("通货膨胀", dec_ok.candidate_nodes)

        # 3星但 actual 为空 -> 不触发
        dec_empty = evaluate_macro_trigger(
            {"country": "美国", "title": "11月未季调CPI年率", "star": 3, "actual": "", "forecast": "2.9"},
            self.catalog,
        )
        self.assertFalse(dec_empty.triggered)

        # 2星即使落地 -> 不触发
        dec_low_star = evaluate_macro_trigger(
            {"country": "美国", "title": "红皮书商业零售销售年率", "star": 2, "actual": "5.2", "forecast": "5.0"},
            self.catalog,
        )
        self.assertFalse(dec_low_star.triggered)

        # 3星非核心国别且无预期值 -> 不触发
        dec_non_core = evaluate_macro_trigger(
            {"country": "秘鲁", "title": "月度经济活动指标", "star": 3, "actual": "2.1", "forecast": ""},
            self.catalog,
        )
        self.assertFalse(dec_non_core.triggered)


class TestLiveWatcherSandbox(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = pathlib.Path(self._tmp.name)
        self.store_dir = self.tmp_root / "store"
        self.snap_root = self.tmp_root / "snapshots"
        (self.snap_root / "2026-12-11").mkdir(parents=True)
        (self.snap_root / "2026-12-12_v2337").mkdir(parents=True)
        # 显式拉开 mtime 确保最新快照排序确定
        os.utime(self.snap_root / "2026-12-11", (1700000000, 1700000000))
        os.utime(self.snap_root / "2026-12-12_v2337", (1700009999, 1700009999))
        self.fixed_now = datetime.datetime(2026, 12, 14, 21, 30, 5, tzinfo=schemas.BJT)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _make_watcher(
        self,
        lives_items,
        macro_items,
        vip_items,
        vip_bodies=None,
        dry_run=False,
        max_age_minutes=0,
        on_trigger_cmd="",
    ) -> LiveWatcher:
        vip_bodies = vip_bodies or {}
        cfg = WatcherConfig(
            store_dir=self.store_dir,
            snapshots_root=self.snap_root,
            dry_run=dry_run,
            max_age_minutes=max_age_minutes,
            on_trigger_cmd=on_trigger_cmd,
        )
        return LiveWatcher(
            config=cfg,
            headers_provider=lambda: ({"User-Agent": "test"}, True),
            fetch_lives_fn=lambda headers, **kw: (list(lives_items), []),
            fetch_macro_fn=lambda headers, **kw: (list(macro_items), []),
            fetch_vip_fn=lambda headers, **kw: (list(vip_items), []),
            fetch_vip_body_fn=lambda aid, headers, **kw: vip_bodies.get(str(aid), ("默认VIP正文内容", True)),
            now_fn=lambda: self.fixed_now,
        )

    def test_end_to_end_poll_dedup_macro_transition_and_vip_pipeline_b(self) -> None:
        # Poll 1:
        # - 1 条纯点位水文（应被拦截，不进语料流也不触发）
        # - 1 条普通非高冲击快讯（应进语料流，不触发）
        # - 1 条甲骨文财报突发（应进语料流并触发 Rule 2）
        # - 1 条 CoreWeave CDS 突发（应进语料流并触发 Rule 2）
        # - 1 条 3星美国CPI（actual 为空 -> 记录 pending，不触发）
        # - 1 篇 VIP 深度研报（应进语料流 + evolution_queue 管线B，不触发快讯赛跑）
        lives_p1 = [
            {
                "id": "9001",
                "title": "",
                "body": "现货黄金日内涨超1.5%，现报3790美元/盎司。",
                "score": 2,
                "channel": "commodity-channel",
                "published_at": "2026-12-14T21:25:00+08:00",
                "author": "见闻快讯",
                "url": "https://wallstreetcn.com/livenews/9001",
            },
            {
                "id": "9002",
                "title": "某地举办冬季冰雪节",
                "body": "当地文旅部门预计元旦假期旅游人次同比增长12%。",
                "score": 1,
                "channel": "global-channel",
                "published_at": "2026-12-14T21:26:00+08:00",
                "author": "见闻快讯",
                "url": "https://wallstreetcn.com/livenews/9002",
            },
            {
                "id": "9003",
                "title": "甲骨文Q2财报营收不及预期",
                "body": "甲骨文第二财季营收140.6亿美元低于预期，同时大幅上修全年资本开支指引至250亿美元。",
                "score": 2,
                "channel": "us-stock-channel",
                "published_at": "2026-12-14T21:28:00+08:00",
                "author": "见闻快讯",
                "url": "https://wallstreetcn.com/livenews/9003",
            },
            {
                "id": "9004",
                "title": "CoreWeave 5年期CDS飙升",
                "body": "CoreWeave 5年期CDS飙升至1620bp，市场对算力租约违约风险担忧加剧。",
                "score": 1,
                "channel": "bond-channel",
                "published_at": "2026-12-14T21:29:00+08:00",
                "author": "见闻快讯",
                "url": "https://wallstreetcn.com/livenews/9004",
            },
        ]
        macro_p1 = [
            {
                "id": "5001",
                "country": "美国",
                "title": "11月未季调CPI年率",
                "star": 3,
                "actual": "",
                "forecast": "2.9",
                "previous": "2.8",
                "revised": "",
                "unit": "%",
                "published_at": "2026-12-14T21:30:00+08:00",
                "url": "https://wallstreetcn.com/calendar",
            }
        ]
        vip_p1 = [
            {
                "id": "7001",
                "title": "算力基建信用周期深度复盘：甲骨文与CoreWeave资产负债表拆解",
                "summary": "深度拆解新云与传统云巨头资本开支融资结构。",
                "author": "弋文涛",
                "published_at": "2026-12-14T20:00:00+08:00",
                "url": "https://wallstreetcn.com/articles/7001",
                "vip_type": "gold",
                "body": "",
                "full_readable": False,
            }
        ]

        w1 = self._make_watcher(
            lives_p1,
            macro_p1,
            vip_p1,
            vip_bodies={"7001": ("这是一篇完整的VIP深度研报全文，重点分析甲骨文和CoreWeave的CDS定价。", True)},
        )
        r1 = w1.poll_once()

        self.assertEqual(r1["lives"]["noise_filtered"], 1)
        self.assertEqual(r1["lives"]["valid_for_corpus"], 4)
        self.assertEqual(r1["lives"]["triggered"], 2)
        self.assertEqual(r1["macro"]["pending_empty_actual"], 1)
        self.assertEqual(r1["macro"]["triggered"], 0)
        self.assertEqual(r1["vip"]["new"], 1)
        self.assertEqual(r1["vip"]["queued_pipeline_b"], 1)
        self.assertEqual(len(r1["triggered_events"]), 2)

        # 验证快照路径锁定到最新目录
        expected_snap = str((self.snap_root / "2026-12-12_v2337").resolve())
        for ev in r1["triggered_events"]:
            self.assertEqual(ev["snapshot_dir"], expected_snap)

        # 验证落盘文件
        event_files = sorted((self.store_dir / "events").glob("*.json"))
        self.assertEqual(len(event_files), 2)
        corpus_lines = (self.store_dir / "corpus_stream.jsonl").read_text(encoding="utf-8").splitlines()
        # 3 条有效快讯 + 1 篇 VIP 研报 = 4 条
        self.assertEqual(len(corpus_lines), 5)
        for ln in corpus_lines:
            rec = json.loads(ln)
            for req_key in ("doc_id", "source_kind", "title", "author", "published_at", "url", "body_text"):
                self.assertIn(req_key, rec)
                self.assertTrue(str(rec[req_key]).strip(), f"字段 {req_key} 不应为空")

        evo_lines = (self.store_dir / "evolution_queue.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(evo_lines), 1)
        evo_rec = json.loads(evo_lines[0])
        self.assertEqual(evo_rec["route"], "pipeline_b")
        self.assertEqual(evo_rec["pipeline"], "B")
        self.assertEqual(evo_rec["event_id"], "evo-vip-7001")
        self.assertEqual(evo_rec["source_kind"], "vip_article")
        self.assertEqual(evo_rec["status"], "pending")
        self.assertTrue(evo_rec["full_readable"])
        self.assertIn("甲骨文", evo_rec["candidate_nodes"])

        # 跨模块契约自检：确认 corpus_stream.jsonl 与 evolution_queue.jsonl 100% 兼容 rag/ 与 runners/
        _prev_dwb = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            from rag import corpus as rag_corpus  # type: ignore
            from runners import post_race_router  # type: ignore
        finally:
            sys.dont_write_bytecode = _prev_dwb

        for ln in corpus_lines:
            doc = rag_corpus.stream_doc(json.loads(ln))
            self.assertTrue(doc.doc_id)
            self.assertTrue(doc.body_text)
        b_items = post_race_router.list_queue(
            queue_path=self.store_dir / "evolution_queue.jsonl", status="pending", route="pipeline_b"
        )
        self.assertEqual(len(b_items), 1)
        self.assertEqual(b_items[0]["event_id"], "evo-vip-7001")

        # Poll 2（重启新实例从 watcher_state.json 恢复）：
        # - 相同快讯 ID 与 VIP ID 不得重复触发或重复写入语料流
        # - 3 星美国 CPI actual 由空变为 "3.2" -> 精准捕获落地瞬间并触发 Rule 1！
        macro_p2 = [dict(macro_p1[0], actual="3.2")]
        w2 = self._make_watcher(lives_p1, macro_p2, vip_p1)
        r2 = w2.poll_once()

        self.assertEqual(r2["lives"]["new"], 0)
        self.assertEqual(r2["lives"]["triggered"], 0)
        self.assertEqual(r2["vip"]["new"], 0)
        self.assertEqual(r2["macro"]["newly_landed"], 1)
        self.assertEqual(r2["macro"]["transitioned_from_pending"], 1)
        self.assertEqual(r2["macro"]["triggered"], 1)

        macro_ev = r2["triggered_events"][0]
        self.assertEqual(macro_ev["source_kind"], "macro_calendar")
        self.assertEqual(macro_ev["calendar_meta"]["actual"], "3.2")
        self.assertEqual(macro_ev["calendar_meta"]["forecast"], "2.9")
        self.assertEqual(macro_ev["calendar_meta"]["previous"], "2.8")
        self.assertEqual(macro_ev["calendar_meta"]["star"], 3)
        self.assertTrue(macro_ev["calendar_meta"]["transitioned_from_pending"])
        self.assertIn("通货膨胀", macro_ev["candidate_nodes"])

        # Poll 3（同 ID 再次轮询）：零重复触发、零重复入库
        w3 = self._make_watcher(lives_p1, macro_p2, vip_p1)
        r3 = w3.poll_once()
        self.assertEqual(r3["lives"]["new"], 0)
        self.assertEqual(r3["macro"]["newly_landed"], 0)
        self.assertEqual(r3["macro"]["triggered"], 0)
        self.assertEqual(r3["vip"]["new"], 0)
        self.assertEqual(r3["corpus_records_prepared"], 0)
        self.assertEqual(len(list((self.store_dir / "events").glob("*.json"))), 3)

    def test_dry_run_never_writes_store(self) -> None:
        lives = [
            {
                "id": "8101",
                "title": "美光财报超预期",
                "body": "美光发布Q1财报，HBM营收超预期并上修全年资本开支指引。",
                "score": 2,
                "channel": "tech-channel",
                "published_at": "2026-12-14T21:20:00+08:00",
                "author": "见闻快讯",
                "url": "https://wallstreetcn.com/livenews/8101",
            }
        ]
        w = self._make_watcher(lives, [], [], dry_run=True)
        r = w.poll_once()
        self.assertEqual(r["lives"]["triggered"], 1)
        self.assertFalse(self.store_dir.exists())

    def test_on_trigger_cmd_callback_and_stale_guard(self) -> None:
        marker = self.tmp_root / "callback_marker.txt"
        cb_cmd = (
            f"{sys.executable} -c "
            f"\"import os,sys,pathlib; pathlib.Path(r'{marker}').write_text("
            f"os.environ.get('LIVE_EVENT_ID','') + '|' + sys.argv[1], encoding='utf-8')\" "
            f"{{event_path}}"
        )
        lives = [
            # 1) 刚发生的高冲击事件（应触发 + 调回调）
            {
                "id": "8201",
                "title": "ASML光刻机出口管制升级",
                "body": "美商务部BIS发布新规，对ASML先进光刻机对华实施进一步出口管制制裁。",
                "score": 2,
                "channel": "tech-channel",
                "published_at": "2026-12-14T21:25:00+08:00",
                "author": "见闻快讯",
                "url": "https://wallstreetcn.com/livenews/8201",
            },
            # 2) 3小时前的旧高冲击事件（daemon max_age_minutes=60 应只写语料流，不触发赛跑）
            {
                "id": "8202",
                "title": "美联储宣布加息25bp",
                "body": "美联储FOMC宣布加息25个基点，鲍威尔称通胀仍具黏性。",
                "score": 2,
                "channel": "global-channel",
                "published_at": "2026-12-14T18:00:00+08:00",
                "author": "见闻快讯",
                "url": "https://wallstreetcn.com/livenews/8202",
            },
        ]
        w = self._make_watcher(lives, [], [], max_age_minutes=60, on_trigger_cmd=cb_cmd)
        r = w.poll_once()

        self.assertEqual(r["lives"]["valid_for_corpus"], 2)
        self.assertEqual(r["lives"]["stale_skipped"], 1)
        self.assertEqual(r["lives"]["triggered"], 1)
        self.assertEqual(len(r["callbacks"]), 1)
        self.assertEqual(r["callbacks"][0]["returncode"], 0)
        self.assertTrue(marker.exists())
        ev_id, ev_path = marker.read_text(encoding="utf-8").split("|", 1)
        self.assertEqual(ev_id, r["triggered_events"][0]["event_id"])
        self.assertEqual(ev_path, r["triggered_paths"][0])

    def test_vip_heavy_article_never_triggers_race_or_callback(self) -> None:
        marker = self.tmp_root / "vip_cb_should_not_exist.txt"
        cb_cmd = (
            f"{sys.executable} -c \"import pathlib; pathlib.Path(r'{marker}').write_text('BAD')\" {{event_path}}"
        )
        vip_items = [
            {
                "id": "7999",
                "title": "甲骨文财报暴雷与CoreWeave CDS飙升深度复盘：美联储加息冲击推演",
                "summary": "深度拆解甲骨文资本开支指引上修与美联储加息对算力信用的二阶传导。",
                "author": "弋文涛",
                "published_at": "2026-12-14T21:29:00+08:00",
                "url": "https://wallstreetcn.com/articles/7999",
                "vip_type": "gold",
                "body": "",
                "full_readable": False,
            }
        ]
        w = self._make_watcher(
            [],
            [],
            vip_items,
            vip_bodies={"7999": ("深度研报正文：甲骨文财报不及预期，CoreWeave 5年期CDS飙升至1620bp，美联储宣布加息25bp。", True)},
            on_trigger_cmd=cb_cmd,
        )
        r = w.poll_once()
        # VIP 深度研报绝对不触发 G1–G4 赛跑、不写 store/events/、不调回调
        self.assertEqual(len(r["triggered_events"]), 0)
        self.assertEqual(len(r["callbacks"]), 0)
        self.assertEqual(len(list((self.store_dir / "events").glob("*.json"))), 0)
        self.assertFalse(marker.exists())
        # 但必须写入 corpus_stream.jsonl 与 evolution_queue.jsonl(route="pipeline_b")
        self.assertEqual(r["vip"]["new"], 1)
        self.assertEqual(r["vip"]["queued_pipeline_b"], 1)
        self.assertEqual(r["corpus_records_prepared"], 1)
        evo_rec = json.loads((self.store_dir / "evolution_queue.jsonl").read_text(encoding="utf-8").strip())
        self.assertEqual(evo_rec["route"], "pipeline_b")

    def test_delayed_macro_pending_to_landed_not_skipped_as_stale(self) -> None:
        # 场景：3星美国非农原定 90 分钟前发布（当时 actual 为空），本轮刚延迟落地 -> 仍必须触发！
        macro_pending = [
            {
                "id": "5999",
                "country": "美国",
                "title": "11月季调后非农就业人口",
                "star": 3,
                "actual": "",
                "forecast": "18.0",
                "previous": "15.2",
                "revised": "",
                "unit": "万人",
                "published_at": "2026-12-14T20:00:00+08:00",
                "url": "https://wallstreetcn.com/calendar",
            }
        ]
        w1 = self._make_watcher([], macro_pending, [], max_age_minutes=60)
        r1 = w1.poll_once()
        self.assertEqual(r1["macro"]["pending_empty_actual"], 1)
        self.assertEqual(r1["macro"]["triggered"], 0)

        macro_landed = [dict(macro_pending[0], actual="26.5")]
        w2 = self._make_watcher([], macro_landed, [], max_age_minutes=60)
        r2 = w2.poll_once()
        self.assertEqual(r2["macro"]["transitioned_from_pending"], 1)
        self.assertEqual(r2["macro"]["stale_skipped"], 0)
        self.assertEqual(r2["macro"]["triggered"], 1)

    def test_real_snapshot_dir_resolution(self) -> None:
        real_snap = find_latest_snapshot_dir()
        self.assertTrue(real_snap)
        self.assertTrue(pathlib.Path(real_snap).is_dir())

    def test_audit_pairs(self):
        from watcher.live_watcher import normalized_flash, duplicate_flash
        from itertools import combinations
        def dup(a, b):
            return duplicate_flash(normalized_flash(a), normalized_flash(b))
        self.assertTrue(dup("12月15日，外交部发言人主持例行记者会", "财联社12月15日电，外交部发言人主持例行记者会"))
        self.assertTrue(dup("【新版本发布】ＡＩ Flash 950DT", "AI Flash950DT"))
        root = pathlib.Path(__file__).resolve().parents[1] / "store/events"
        positive = [(3215419,3215420),(3215576,3215577),(3215147,3215148),(3214927,3214930)]
        negative = [*combinations(range(3215646,3215650),2),(3214964,3214966),(3214679,3214682)]
        bodies = {}
        for a,b in positive + negative:
            for key in (a,b):
                path = next(root.glob(f"*-{key}.json"), None)
                if not path:
                    self.skipTest("local audit fixtures absent")
                bodies[key] = json.loads(path.read_text())["body"]
            self.assertEqual(dup(bodies[a],bodies[b]), (a,b) in positive, (a,b))

    def test_same_release_cross_feed(self):
        from unittest.mock import patch
        from watcher.trigger_rules import TriggerDecision
        flash = dict(id="3216867", body="英国央行政策利率 4%，预期 4.25%，前值 4%。", score=3)
        macro = dict(id="1600107", country="英国", title="央行政策利率", star=4,
                     actual="4.00", unit="%", forecast="4.25", previous="4")
        with patch("watcher.live_watcher.evaluate_flash_trigger", return_value=TriggerDecision(True,"flash")):
            report = self._make_watcher([flash],[macro],[]).poll_once()
            self.assertEqual(len(report["triggered_events"]), 1)
            self.assertEqual(report["macro"]["duplicate_skipped"], 1)
            self.assertEqual(len((self.store_dir/"corpus_stream.jsonl").read_text().splitlines()), 2)
            self.fixed_now += datetime.timedelta(minutes=16)
            self.assertEqual(self._make_watcher([], [dict(macro,id="2")], []).poll_once()["macro"]["triggered"], 1)
            self.fixed_now += datetime.timedelta(minutes=1)
            report = self._make_watcher([dict(flash,id="3"),
                dict(flash,id="4",body="英国央行政策利率 4.5%，预期 4.25%，前值 4%。")], [], []).poll_once()
            self.assertEqual([e["source_id"] for e in report["triggered_events"]], ["4"])

    def test_cpi_components_still_race(self):
        from unittest.mock import patch
        from watcher.trigger_rules import TriggerDecision
        items = [dict(id=str(i), body=f"日本11月CPI{part}同比 2.5%，预期 2.5%，前值 2.3%。")
                 for i,part in enumerate(("", "(除生鲜食品)", "(除生鲜食品及能源)"),1)]
        with patch("watcher.live_watcher.evaluate_flash_trigger", return_value=TriggerDecision(True,"flash")):
            self.assertEqual(self._make_watcher(items,[],[]).poll_once()["lives"]["triggered"],3)

    def test_gate_and_trigger_window(self):
        from unittest.mock import patch
        from watcher.agent_gate import _parse_bool
        from watcher.trigger_rules import is_digest_or_preview_flash
        self.assertFalse(_parse_bool("false"))
        self.assertTrue(_parse_bool(True))
        for bad in (None, 1, "yes"):
            with self.assertRaises(ValueError):
                _parse_bool(bad)
        for title in ("周二美股盘前你需要了解的全球要闻","盘前全球要闻","盘前要闻","早盘要闻"):
            self.assertTrue(is_digest_or_preview_flash(title,""))
        item = dict(title="甲骨文财报", body="甲骨文宣布上调资本开支指引", score=3)
        for sid,minutes,ok,expected in [(1,0,False,0),(2,1,True,1),(3,15,True,0),(4,1,True,1)]:
            self.fixed_now += datetime.timedelta(minutes=minutes)
            w = self._make_watcher([dict(item,id=str(sid))], [], [])
            w.config.use_agent_gate = True
            with patch("watcher.agent_gate.judge_flash_with_agent",return_value={"ok":ok,"trigger":True}):
                result = w.poll_once()["lives"]
            self.assertEqual(result["gate_error"], int(not ok))
            self.assertEqual(result["triggered"], expected)
        self.assertEqual(len((self.store_dir/"corpus_stream.jsonl").read_text().splitlines()),4)

    def test_cross_channel_flash_dedup_handles_bracket_title_and_whitespace_variants(self) -> None:
        # 复现 3214877/3214878（【标题】前缀改写）与 3214927/3214930（英文前后空格增删导致 [:80] 截断错位）
        lives = [
            {
                "id": "8001",
                "title": "海光信息：正式发布新一代DCU产品“深算四号（DCU-4G）”",
                "body": "海光信息公告，深算四号采用多芯粒架构，主要面向大模型训练、高通量推理及多智能体协作等应用场景，支持与海光CPU一致性互联。",
                "score": 2,
                "channel": "a-stock-channel",
                "published_at": "2026-12-14T21:20:00+08:00",
            },
            {
                "id": "8002",
                "title": "",
                "body": "【海光信息：正式发布新一代DCU产品“深算四号（DCU-4G）”】海光信息公告，深算四号采用多芯粒架构，主要面向大模型训练、高通量推理及多智能体协作等应用场景，支持与海光CPU一致性互联。",
                "score": 2,
                "channel": "global-channel",
                "published_at": "2026-12-14T21:20:30+08:00",
            },
            {
                "id": "8003",
                "title": "DeepSeek更新Flash模型版本",
                "body": "DeepSeek官网消息，DeepSeek V4.1 Flash 通过英伟达和昇腾 950DT 联合训练，现已迭代至最新版本 DeepSeek-V4.1-Flash-1214，官方网页端、APP 与 API 模型已同步变更。",
                "score": 2,
                "channel": "tech-channel",
                "published_at": "2026-12-14T21:21:00+08:00",
            },
            {
                "id": "8004",
                "title": "DeepSeek更新Flash模型版本",
                "body": "DeepSeek官网消息，DeepSeek V4.1 Flash通过英伟达和昇腾950DT联合训练，现已迭代至最新版本DeepSeek-V4.1-Flash-1214，官方网页端、APP与API模型已同步变更。",
                "score": 2,
                "channel": "global-channel",
                "published_at": "2026-12-14T21:25:00+08:00",
            },
            # 复现 3215147/3215148：同条甲骨文财报在 49 字后插入“分析师”三字
            {
                "id": "8005",
                "title": "甲骨文第二财季云基建营收100.4亿美元，分析师预期90.6亿美元",
                "body": "甲骨文第二财季云基建营收100.4亿美元，分析师预期90.6亿美元。第二财季营收220.9亿美元，预期213.1亿美元。",
                "score": 2,
                "channel": "global-channel",
                "published_at": "2026-12-15T05:05:34+08:00",
            },
            {
                "id": "8006",
                "title": "甲骨文第二财季云基建营收100.4亿美元，分析师预期90.6亿美元",
                "body": "甲骨文第二财季云基建营收100.4亿美元，分析师预期90.6亿美元。 第二财季营收220.9亿美元，分析师预期213.1亿美元。",
                "score": 2,
                "channel": "a-stock-channel",
                "published_at": "2026-12-15T05:06:17+08:00",
            },
        ]
        w = self._make_watcher(lives, [], [])
        rep = w.poll_once()
        self.assertEqual(rep["lives"]["new"], 6)
        self.assertEqual(rep["lives"]["valid_for_corpus"], 6)
        self.assertEqual(len((self.store_dir / "corpus_stream.jsonl").read_text().splitlines()), 6)
        self.assertEqual(rep["lives"]["triggered"], 3)
        self.assertEqual(len(rep["triggered_events"]), 3)
        self.assertEqual([e["source_id"] for e in rep["triggered_events"]], ["8001", "8003", "8005"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
