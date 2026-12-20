"""Part 2B 独立测试套件：离线单元测试 + Yahoo Finance 1m 在线实测。

运行方式：
  python3 workspaces/live_eval_20261214/market/test_market.py
  python3 workspaces/live_eval_20261214/market/test_market.py --offline-only
"""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import sys
import tempfile
import unittest
from typing import Any, Dict, List

_MARKET_DIR = pathlib.Path(__file__).resolve().parent
_LIVE_EVAL_ROOT = _MARKET_DIR.parent
for p in (str(_LIVE_EVAL_ROOT), str(_MARKET_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from schemas import BJT, UTC  # noqa: E402
from market.ticker_map import resolve_ticker  # noqa: E402
from market.quote_tracker import (  # noqa: E402
    backfill_all_races,
    compute_signed_return,
    evaluate_race_quotes,
    evaluate_signal_on_bars,
    fetch_1m_bars,
    find_entry_bar,
    parse_iso_to_utc,
    ts_to_bjt_iso,
)


def _make_bars(
    start_iso: str,
    minutes: int,
    start_price: float,
    step: float = 0.1,
    open_close_spread: float = 0.05,
) -> List[Dict[str, Any]]:
    """构造连续合成 1m K 线，open 与 close 刻意不同以验证严格取 Open 入场、取 Close 出场。"""
    t0 = int(parse_iso_to_utc(start_iso))
    bars: List[Dict[str, Any]] = []
    for i in range(minutes):
        ts = t0 + i * 60
        o = round(start_price + i * step, 4)
        c = round(o + open_close_spread, 4)
        bars.append({
            "ts_utc": ts,
            "iso_bjt": ts_to_bjt_iso(ts),
            "open": o,
            "high": round(max(o, c) + 0.02, 4),
            "low": round(min(o, c) - 0.02, 4),
            "close": c,
            "volume": 1000 + i,
        })
    return bars


class TestTickerMap(unittest.TestCase):
    def test_uk_index_and_bond_hints(self):
        for name in ("英国富时100指数", "富时100指数", "FTSE 100"):
            row = resolve_ticker(name, "FTSE")
            self.assertEqual((row["ticker"], row["asset_class"]), ("^FTSE", "index"))
        self.assertNotEqual(resolve_ticker("富时中国A50指数期货")["ticker"], "^FTSE")
        self.assertEqual(resolve_ticker("英国10年期国债", "GB10YT=X")["ticker"], "")

    def test_audit_symbols(self):
        for name, hint, code, inv in [
            ("加元", "CAD=X", "CAD=X", True), ("美元/加元","","CAD=X",False),
            ("USD/CAD","","CAD=X",False), ("美元/离岸人民币","USDCNH=X","CNY=X",False),
            ("美元兑离岸人民币","","CNY=X",False), ("美元兑人民币","","CNY=X",False),
            ("USD/CNH","","CNY=X",False), ("原油（WTI）","","CL=F",False),
            ("原油","CL=F","CL=F",False), ("标普能源板块ETF","XLE","XLE",False),
            ("标普能源ETF（XLE）","","XLE",False)]:
            row = resolve_ticker(name, hint)
            self.assertEqual((row["ticker"], row["invert_fx"]), (code,inv), name)
        for name in ("美债2年期收益率","2Y美债收益率"):
            row = resolve_ticker(name, "^TNX")
            self.assertEqual(row["ticker"],"ZT=F")
            self.assertTrue(row["invert_yield"])

    def test_core_ai_tech_mappings(self) -> None:
        cases = [
            ("NVIDIA", "NVDA", "equity", False),
            ("英伟达", "NVDA", "equity", False),
            ("甲骨文", "ORCL", "equity", False),
            ("Oracle", "ORCL", "equity", False),
            ("美光", "MU", "equity", False),
            ("Micron", "MU", "equity", False),
            ("CoreWeave", "CRWV", "equity", False),
            ("博通", "AVGO", "equity", False),
            ("Broadcom", "AVGO", "equity", False),
            ("AMD", "AMD", "equity", False),
            ("戴尔", "DELL", "equity", False),
            ("Dell", "DELL", "equity", False),
            ("软银", "9984.T", "equity", False),
            ("SoftBank", "9984.T", "equity", False),
            ("ASML", "ASML", "equity", False),
            ("TSMC", "TSM", "equity", False),
            ("台积电", "TSM", "equity", False),
            ("微软", "MSFT", "equity", False),
            ("Microsoft", "MSFT", "equity", False),
            ("谷歌", "GOOGL", "equity", False),
            ("Alphabet", "GOOGL", "equity", False),
            ("Meta", "META", "equity", False),
            ("亚马逊", "AMZN", "equity", False),
            ("苹果", "AAPL", "equity", False),
            ("特斯拉", "TSLA", "equity", False),
            ("SK海力士", "000660.KS", "equity", False),
            ("三星电子", "005930.KS", "equity", False),
            ("费城半导体指数SOX", "^SOX", "index", False),
            ("SOX", "^SOX", "index", False),
            ("半导体设备与材料", "SMH", "equity", False),
            ("GPU与AI加速器", "NVDA", "equity", False),
            ("HBM与存储芯片", "MU", "equity", False),
            ("云服务与超大规模云厂商", "MSFT", "equity", False),
            ("软件/SaaS/IGV", "IGV", "equity", False),
            ("纳斯达克100", "NQ=F", "futures", True),
            ("标普500", "ES=F", "futures", True),
        ]
        for name, expected_t, expected_cls, expected_24h in cases:
            with self.subTest(name=name):
                r = resolve_ticker(name)
                self.assertEqual(r["ticker"], expected_t)
                self.assertEqual(r["asset_class"], expected_cls)
                self.assertEqual(r["is_24h"], expected_24h)
                self.assertFalse(r["invert_yield"])

    def test_core_macro_fx_commodity_crypto_mappings(self) -> None:
        cases = [
            ("美元", "DX-Y.NYB", "index", True),
            ("DXY", "DX-Y.NYB", "index", True),
            ("美元兑日元", "JPY=X", "fx", True),
            ("日元", "JPY=X", "fx", True),
            ("欧元", "EURUSD=X", "fx", True),
            ("EURUSD", "EURUSD=X", "fx", True),
            ("美元兑人民币", "CNY=X", "fx", True),
            ("2Y美债", "ZT=F", "futures", True),
            ("黄金", "GC=F", "futures", True),
            ("白银", "SI=F", "futures", True),
            ("铜", "HG=F", "futures", True),
            ("铜与工业金属", "HG=F", "futures", True),
            ("原油", "BZ=F", "futures", True),
            ("Brent", "BZ=F", "futures", True),
            ("WTI原油", "CL=F", "futures", True),
            ("天然气", "NG=F", "futures", True),
            ("比特币", "BTC-USD", "crypto", True),
            ("BTC", "BTC-USD", "crypto", True),
            ("以太坊", "ETH-USD", "crypto", True),
            ("ETH", "ETH-USD", "crypto", True),
            ("高收益债", "HYG", "equity", False),
            ("VIX", "^VIX", "index", False),
            ("A股", "000300.SS", "index", False),
            ("沪深300", "000300.SS", "index", False),
            ("恒生指数", "^HSI", "index", False),
            ("港股", "^HSI", "index", False),
            ("日经225", "^N225", "index", False),
            ("法国CAC40", "^FCHI", "index", False),
            ("法国主权", "^FCHI", "index", False),
            ("红利资产", "510880.SS", "equity", False),
            # fetch_series.py 额外覆盖标的
            ("标普500等权ETF(RSP)", "RSP", "equity", False),
            ("上证综指", "000001.SS", "index", False),
            ("TTF天然气", "TTF=F", "futures", False),
            ("IBIT", "IBIT", "equity", False),
            ("韩国KOSPI", "^KS11", "index", False),
            ("印度Nifty 50", "^NSEI", "index", False),
            ("铀", "URA", "equity", False),
            ("电力与公用事业", "XLU", "equity", False),
            ("趋势跟随与CTA", "DBMF", "equity", False),
            ("中国债券", "CBON", "equity", False),
            ("金属与矿业", "XME", "equity", False),
        ]
        for name, expected_t, expected_cls, expected_24h in cases:
            with self.subTest(name=name):
                r = resolve_ticker(name)
                self.assertEqual(r["ticker"], expected_t)
                self.assertEqual(r["asset_class"], expected_cls)
                self.assertEqual(r["is_24h"], expected_24h)

    def test_yield_and_fx_inversion_semantics(self) -> None:
        # 1) 看多“美国国债”/“10Y美债” mapped to ^TNX → invert_yield=True（债价涨 = 收益率跌）
        r_bond = resolve_ticker("美国国债")
        self.assertEqual(r_bond["ticker"], "^TNX")
        self.assertEqual(r_bond["asset_class"], "yield")
        self.assertTrue(r_bond["invert_yield"])

        r_bond_hint = resolve_ticker("10Y美债", hint_ticker="^TNX")
        self.assertEqual(r_bond_hint["ticker"], "^TNX")
        self.assertTrue(r_bond_hint["invert_yield"])

        # 2) 看多“10Y美债收益率” mapped to ^TNX → invert_yield=False（收益率涨 = ^TNX 涨）
        r_yield = resolve_ticker("10Y美债收益率")
        self.assertEqual(r_yield["ticker"], "^TNX")
        self.assertEqual(r_yield["asset_class"], "yield")
        self.assertFalse(r_yield["invert_yield"])

        # 3) 明确指定美债期货 ZN=F → 直接追踪债价，invert_yield=False 且 is_24h=True
        r_zn = resolve_ticker("美国国债", hint_ticker="ZN=F")
        self.assertEqual(r_zn["ticker"], "ZN=F")
        self.assertEqual(r_zn["asset_class"], "futures")
        self.assertTrue(r_zn["is_24h"])
        self.assertFalse(r_zn["invert_yield"])

        # 4) 2Y美债 vs 2Y美债收益率（ZT=F 为债期）
        r_2y_bond = resolve_ticker("2Y美债")
        self.assertEqual(r_2y_bond["ticker"], "ZT=F")
        self.assertFalse(r_2y_bond["invert_yield"])

        r_2y_yield = resolve_ticker("2Y美债收益率")
        self.assertEqual(r_2y_yield["ticker"], "ZT=F")
        self.assertTrue(r_2y_yield["invert_yield"])

        # 5) 日元（invert_fx=True）vs 美元兑日元（invert_fx=False）
        r_jpy = resolve_ticker("日元")
        self.assertEqual(r_jpy["ticker"], "JPY=X")
        self.assertTrue(r_jpy["invert_fx"])

        r_usdjpy = resolve_ticker("美元兑日元")
        self.assertEqual(r_usdjpy["ticker"], "JPY=X")
        self.assertFalse(r_usdjpy["invert_fx"])

        # 6) 纳斯达克100 连续期货优先，同时保留 QQQ / ^NDX 直接解析
        r_ndx_pref = resolve_ticker("纳斯达克100", hint_ticker="^NDX")
        self.assertEqual(r_ndx_pref["ticker"], "NQ=F")
        self.assertIn("^NDX", r_ndx_pref["alt_tickers"])
        self.assertIn("QQQ", r_ndx_pref["alt_tickers"])
        self.assertEqual(resolve_ticker("QQQ")["ticker"], "QQQ")
        self.assertEqual(resolve_ticker("^NDX")["ticker"], "^NDX")

        # 7) 防止英文短词误命中子串（"pharma" 不命中 ARM，"metal" 不命中 META）
        self.assertEqual(resolve_ticker("global pharma")["ticker"], "")
        self.assertEqual(resolve_ticker("industrial metal")["ticker"], "")

    def test_china_equity_bond_and_hint_precedence_regressions(self) -> None:
        # 1) 显式交易所后缀代码优先于弱子串命中（如“长江电力”不应被“电力”劫持为 XLU）
        r_cyp = resolve_ticker("长江电力", hint_ticker="600900.SS")
        self.assertEqual(r_cyp["ticker"], "600900.SS")
        self.assertEqual(resolve_ticker("中证红利ETF", hint_ticker="515080.SS")["ticker"], "515080.SS")
        # .SH 自动归一为 Yahoo .SS
        self.assertEqual(resolve_ticker("贵州茅台", hint_ticker="600519.SH")["ticker"], "600519.SS")

        # 2) 非 Yahoo 后缀（如 .CSI）不得透传为原始 ticker 导致 404，应回退到红利低波 ETF
        r_div = resolve_ticker("红利低波指数", hint_ticker="H30269.CSI")
        self.assertEqual(r_div["ticker"], "512890.SS")
        self.assertEqual(resolve_ticker("未知指数", hint_ticker="H99999.CSI")["ticker"], "")

        # 3) 中金所国债期货简称 T/TL/TF/TS 在债券语境下绝不误映射为美股 AT&T (T)
        r_cn_long = resolve_ticker("中国长期国债", hint_ticker="T")
        self.assertEqual(r_cn_long["ticker"], "511090.SS")
        self.assertFalse(r_cn_long["invert_yield"])
        r_cn_rate = resolve_ticker("中国长期利率债")
        self.assertEqual(r_cn_rate["ticker"], "511090.SS")
        self.assertFalse(r_cn_rate["invert_yield"])
        r_cn_10y = resolve_ticker("中国10年期国债（长端利率债）")
        self.assertEqual(r_cn_10y["ticker"], "511260.SS")
        self.assertFalse(r_cn_10y["invert_yield"])
        # 收益率语境下债券 ETF 正确标注 invert_yield=True
        r_cn_10y_y = resolve_ticker("中国10年期国债收益率", hint_ticker="511260.SS")
        self.assertEqual(r_cn_10y_y["ticker"], "511260.SS")
        self.assertTrue(r_cn_10y_y["invert_yield"])

        # 4) A股核心行业与信用债 ETF 映射（不误映射到 NVDA / XLU）
        self.assertEqual(resolve_ticker("中短期限高等级信用债")["ticker"], "511030.SS")
        self.assertEqual(resolve_ticker("白酒")["ticker"], "512690.SS")
        self.assertEqual(resolve_ticker("食品饮料（消费龙头）")["ticker"], "159928.SZ")
        self.assertEqual(resolve_ticker("家用电器")["ticker"], "159996.SZ")
        self.assertEqual(resolve_ticker("证券板块（券商）")["ticker"], "512000.SS")
        self.assertEqual(resolve_ticker("A股AI算力链")["ticker"], "588000.SS")
        self.assertEqual(resolve_ticker("红利/高股息资产（银行、公用事业、运营商）")["ticker"], "510880.SS")


class TestQuoteTrackerOffline(unittest.TestCase):
    def test_as_of_bounds_entry_session_and_cached_prices(self):
        t = 1800000000
        opened = t + 86400 + 7200
        bars = [dict(ts_utc=x, open=10, close=11)
                for x in (t, opened, opened + 60, opened + 10800)]

        def evaluate(now, prior=None):
            return evaluate_signal_on_bars(ts_to_bjt_iso(t - 30), "bullish", bars,
                                           as_of_utc=now, prior_eval=prior)

        later = evaluate(opened + 10800)
        self.assertEqual(later["windows"]["1d"]["exit_ts_utc"], opened + 60)
        for prior in (None, later):
            self.assertEqual(evaluate(t - 1, prior)["entry_status"], "pending")
            for now in (opened, opened + 60):
                self.assertEqual(evaluate(now, prior)["windows"]["1d"]["status"], "pending")

    def test_closed_daily_and_entry_maturity(self):
        from market.quote_tracker import _resolve_window_exit, _need_daily
        entry = 1800000000
        for delta in [86400,172800,259200,345600,604800]:
            target = entry + delta
            daily = [dict(ts_utc=target+t,open=10,close=11) for t in (-28800,3600)]
            for is_24h in (True,False):
                def exit_at(now):
                    return _resolve_window_exit("w",delta,entry,[],[],is_24h=is_24h,
                                                as_of_utc=now,daily_bars=daily)
                self.assertEqual(exit_at(target+86400)["status"],"pending")
                self.assertEqual(exit_at(target+90000)["exit_ts_utc"],target+3600)
        prior = {"entry_ts_utc":entry}
        self.assertFalse(_need_daily([],entry-7200,entry+86000,prior))
        self.assertTrue(_need_daily([{"ts_utc":entry+85000}],entry-7200,entry+86400,prior))

    def test_persistent_empty_minutes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            t = "2026-12-14T10:00:00+08:00"
            run = dict(run_id="x", status="ok", finished_at=t,
                       prediction=dict(affected_assets=[dict(asset="铁矿石",ticker="TIO=F",direction="bullish")]))
            (root/"x.json").write_text(json.dumps(dict(runs=[run])))
            for days,status in [(0,"pending"),(1,"pending"),(3,"no_intraday_coverage")]:
                result = evaluate_race_quotes("x", races_dir=root, quotes_dir=root/"quotes",
                    fetcher=lambda *_:[], as_of_utc=parse_iso_to_utc(t)+days*86400)
                self.assertEqual(result["runs"][0]["assets"][0]["entry_status"],status)
            self.assertEqual(result["pending_count"],0)

    def test_entry_next_minute_open_and_multi_window_returns(self) -> None:
        # 构造从 2026-12-14T22:25:00+08:00 起连续 25 小时（1500 根 1m K 线）
        # bar i: open = 100.0 + 0.1*i, close = open + 0.05
        bars = _make_bars("2026-12-14T22:25:00+08:00", minutes=1500, start_price=100.0, step=0.1, open_close_spread=0.05)

        # t_done = 22:30:17 → floor_minute = 22:30:00 → 必须严格取 22:31:00（第 6 根）的 Open
        t_done_iso = "2026-12-14T22:30:17+08:00"
        as_of = parse_iso_to_utc("2026-12-16T00:00:00+08:00")

        res_bull = evaluate_signal_on_bars(
            t_done_iso,
            "bullish",
            bars,
            ticker="NVDA",
            asset_name="英伟达",
            asset_class="equity",
            is_24h=False,
            as_of_utc=as_of,
        )
        # index 6 → 22:31:00, open = 100.6, close = 100.65
        self.assertEqual(res_bull["entry_status"], "filled")
        self.assertEqual(res_bull["entry_ts_iso"], "2026-12-14T22:31:00+08:00")
        self.assertAlmostEqual(res_bull["entry_price"], 100.6, places=6)
        self.assertAlmostEqual(res_bull["entry_delay_sec"], 43.0, places=3)
        self.assertEqual(res_bull["session_type"], "continuous_intraday")

        # +30m = index 36 (23:01:00): open = 103.6, close = 103.65
        w30 = res_bull["windows"]["30m"]
        self.assertEqual(w30["status"], "filled")
        self.assertEqual(w30["exit_ts_iso"], "2026-12-14T23:01:00+08:00")
        self.assertAlmostEqual(w30["exit_price"], 103.65, places=6)
        expected_raw_30m = round((103.65 - 100.6) / 100.6, 6)
        self.assertAlmostEqual(w30["raw_ret"], expected_raw_30m, places=6)
        self.assertAlmostEqual(w30["signed_ret"], expected_raw_30m, places=6)
        self.assertTrue(w30["hit"])

        # +2h = index 126 (00:31:00): close = 112.65
        w2h = res_bull["windows"]["2h"]
        self.assertEqual(w2h["status"], "filled")
        self.assertAlmostEqual(w2h["exit_price"], 112.65, places=6)
        self.assertAlmostEqual(w2h["signed_ret"], round((112.65 - 100.6) / 100.6, 6), places=6)

        # +1d = index 1446 (次日 22:31:00): close = 244.65
        w1d = res_bull["windows"]["1d"]
        self.assertEqual(w1d["status"], "filled")
        self.assertAlmostEqual(w1d["exit_price"], 244.65, places=6)
        self.assertAlmostEqual(w1d["signed_ret"], round((244.65 - 100.6) / 100.6, 6), places=6)

        # Bearish 应严格取反
        res_bear = evaluate_signal_on_bars(
            t_done_iso, "bearish", bars, ticker="NVDA", as_of_utc=as_of
        )
        self.assertAlmostEqual(res_bear["windows"]["30m"]["signed_ret"], -expected_raw_30m, places=6)
        self.assertFalse(res_bear["windows"]["30m"]["hit"])

        # Neutral 应为 None
        res_neu = evaluate_signal_on_bars(
            t_done_iso, "neutral", bars, ticker="NVDA", as_of_utc=as_of
        )
        self.assertIsNone(res_neu["windows"]["30m"]["signed_ret"])
        self.assertIsNone(res_neu["windows"]["30m"]["hit"])

        # 边界检查：t_done 刚好落在整分 `:00` 时仍必须取下一分钟 Open
        entry_exact = find_entry_bar(bars, parse_iso_to_utc("2026-12-14T22:30:00+08:00"))
        self.assertEqual(entry_exact["entry_ts_iso"], "2026-12-14T22:31:00+08:00")
        self.assertAlmostEqual(entry_exact["entry_delay_sec"], 60.0, places=3)

    def test_yield_and_fx_signed_returns(self) -> None:
        # 收益率 ^TNX 从 4.50 下跌至 4.41（每分钟 -0.003，30m 跌 -0.09 即 -2%，-9 bps）
        bars_tnx = _make_bars(
            "2026-12-14T22:30:00+08:00", minutes=40, start_price=4.503, step=-0.003, open_close_spread=0.0
        )
        as_of = parse_iso_to_utc("2026-12-14T23:30:00+08:00")
        t_done = "2026-12-14T22:30:10+08:00"  # entry = index 1 (22:31:00, open=4.500), +30m = index 31 (4.410)

        # 看多“美国国债” → invert_yield=True → 收益率下跌意味着债价上涨 → signed_ret 为正 (+2%)
        r_bond = evaluate_signal_on_bars(
            t_done,
            "bullish",
            bars_tnx,
            ticker="^TNX",
            asset_name="美国国债",
            asset_class="yield",
            invert_yield=True,
            as_of_utc=as_of,
        )
        self.assertAlmostEqual(r_bond["windows"]["30m"]["raw_ret"], -0.02, places=5)
        self.assertAlmostEqual(r_bond["windows"]["30m"]["signed_ret"], +0.02, places=5)
        self.assertAlmostEqual(r_bond["windows"]["30m"]["bps_change"], -9.0, places=2)
        self.assertTrue(r_bond["windows"]["30m"]["hit"])

        # 看多“10Y美债收益率” → invert_yield=False → 收益率下跌 → signed_ret 为负 (-2%)
        r_yield = evaluate_signal_on_bars(
            t_done,
            "bullish",
            bars_tnx,
            ticker="^TNX",
            asset_name="10Y美债收益率",
            asset_class="yield",
            invert_yield=False,
            as_of_utc=as_of,
        )
        self.assertAlmostEqual(r_yield["windows"]["30m"]["signed_ret"], -0.02, places=5)
        self.assertFalse(r_yield["windows"]["30m"]["hit"])

        # 看多“日元” → invert_fx=True → USD/JPY 下跌 2% 代表日元升值 → signed_ret 为正 (+2%)
        self.assertAlmostEqual(
            compute_signed_return(-0.02, "bullish", invert_fx=True), 0.02, places=6
        )

    def test_weekend_gap_overnight_next_open_and_next_trading_day_close(self) -> None:
        # 周五尾盘 07:00~08:59 BJT (120根) + 周末休市跳空 + 周一盘中 17:00~22:59 BJT (360根)
        fri_bars = _make_bars("2026-12-12T07:00:00+08:00", minutes=120, start_price=100.0, step=0.05, open_close_spread=0.0)
        mon_bars = _make_bars("2026-12-14T17:00:00+08:00", minutes=360, start_price=110.0, step=0.02, open_close_spread=0.0)
        bars = fri_bars + mon_bars

        # 场景 A：周六下午 14:00 出研判 → 入场自动落到周一首根开盘 17:00，标记 overnight_next_open
        res_sat = evaluate_signal_on_bars(
            "2026-12-12T14:00:30+08:00",
            "bullish",
            bars,
            ticker="ORCL",
            asset_class="equity",
            is_24h=False,
            as_of_utc=parse_iso_to_utc("2026-12-14T23:59:00+08:00"),
        )
        self.assertEqual(res_sat["entry_status"], "filled")
        self.assertEqual(res_sat["entry_ts_iso"], "2026-12-14T17:00:00+08:00")
        self.assertAlmostEqual(res_sat["entry_price"], 110.0, places=6)
        self.assertEqual(res_sat["session_type"], "overnight_next_open")
        self.assertGreater(res_sat["entry_delay_sec"], 50 * 3600)
        self.assertEqual(res_sat["windows"]["30m"]["status"], "filled")
        self.assertEqual(res_sat["windows"]["2h"]["status"], "filled")
        # 周一 17:00 + 24h = 周二 17:00，此时仅到周一 23:59 → +1d 必须为 pending
        self.assertEqual(res_sat["windows"]["1d"]["status"], "pending")
        self.assertIsNone(res_sat["windows"]["1d"]["raw_ret"])
        self.assertIsNone(res_sat["windows"]["1d"]["signed_ret"])

        # 场景 B：周一开盘前 3 分钟出研判（虽延迟仅 180s，但处于周末休市跳空内）→ 仍应标记 overnight_next_open
        res_preopen = evaluate_signal_on_bars(
            "2026-12-14T16:57:00+08:00",
            "bullish",
            bars,
            ticker="ORCL",
            as_of_utc=parse_iso_to_utc("2026-12-14T20:00:00+08:00"),
        )
        self.assertEqual(res_preopen["entry_ts_iso"], "2026-12-14T17:00:00+08:00")
        self.assertEqual(res_preopen["session_type"], "overnight_next_open")

        # 场景 C：周五盘中 07:10 出研判（continuous_intraday），跨周末看 +1d：
        # 1) 周一盘中 18:00（周一尚未收盘）→ +1d 保持 pending
        res_fri_mid = evaluate_signal_on_bars(
            "2026-12-12T07:10:05+08:00",
            "bullish",
            bars,
            ticker="ORCL",
            is_24h=False,
            as_of_utc=parse_iso_to_utc("2026-12-14T18:00:00+08:00"),
        )
        self.assertEqual(res_fri_mid["session_type"], "continuous_intraday")
        self.assertEqual(res_fri_mid["windows"]["30m"]["status"], "filled")
        self.assertEqual(res_fri_mid["windows"]["1d"]["status"], "pending")

        # 2) 周二 01:00（周一 22:59 已收盘超过 1h）→ +1d 取周一收盘价（next_trading_day_close）
        res_fri_closed = evaluate_signal_on_bars(
            "2026-12-12T07:10:05+08:00",
            "bullish",
            bars,
            ticker="ORCL",
            is_24h=False,
            as_of_utc=parse_iso_to_utc("2026-12-15T01:00:00+08:00"),
        )
        w1d = res_fri_closed["windows"]["1d"]
        self.assertEqual(w1d["status"], "filled")
        self.assertEqual(w1d["exit_basis"], "next_trading_day_close")
        self.assertEqual(w1d["exit_ts_iso"], mon_bars[-1]["iso_bjt"])
        self.assertAlmostEqual(w1d["exit_price"], mon_bars[-1]["close"], places=6)

    def test_pending_and_incremental_backfill_pipeline(self) -> None:
        # 在独立临时目录验证 store/races → evaluate_race_quotes → 多阶段 backfill → store/quotes/<event_id>.json
        nvda_bars = _make_bars("2026-12-14T22:25:00+08:00", minutes=1500, start_price=120.0, step=0.05, open_close_spread=0.0)
        tnx_bars = _make_bars("2026-12-14T22:25:00+08:00", minutes=1500, start_price=4.50, step=-0.0002, open_close_spread=0.0)

        fake_db = {"NVDA": nvda_bars, "^TNX": tnx_bars}

        def fake_fetcher(ticker: str, range_str: str) -> List[Dict[str, Any]]:
            return list(fake_db[ticker])

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            races_dir = root / "races"
            quotes_dir = root / "quotes"
            races_dir.mkdir(parents=True)

            event_id = "live-20261214-223000-test"
            race_payload = {
                "event_id": event_id,
                "runs": [
                    {
                        "event_id": event_id,
                        "run_id": "deepseek__G2",
                        "model_family": "deepseek",
                        "mode": "G2",
                        "effort": "chat",
                        "cutoff_ts": "2026-12-14T22:30:00+08:00",
                        "started_at": "2026-12-14T22:30:01+08:00",
                        "finished_at": "2026-12-14T22:30:12+08:00",
                        "latency_sec": 11.0,
                        "status": "ok",
                        "prediction": {
                            "surprise_verdict": "高于预期",
                            "prior_expectation_anchor": "test",
                            "core_transmission": "test",
                            "affected_assets": [
                                {
                                    "asset": "英伟达",
                                    "ticker": "",
                                    "tier": "first_order",
                                    "direction": "bullish",
                                    "confidence": 0.9,
                                    "horizon": "1d",
                                    "rationale": "一阶算力需求超预期",
                                },
                                {
                                    "asset": "美国国债",
                                    "ticker": "^TNX",
                                    "tier": "second_order",
                                    "direction": "bullish",
                                    "confidence": 0.7,
                                    "horizon": "1d",
                                    "rationale": "避险买盘压低长端收益率",
                                },
                            ],
                        },
                    }
                ],
            }
            (races_dir / f"{event_id}.json").write_text(
                json.dumps(race_payload, ensure_ascii=False), encoding="utf-8"
            )

            # Stage 1：赛跑结束 10 分钟后评估 → 入场价已锁定，全部 22 个窗口（2标的 × 11窗口）均 pending
            res1 = evaluate_race_quotes(
                event_id,
                races_dir=races_dir,
                quotes_dir=quotes_dir,
                as_of_utc=parse_iso_to_utc("2026-12-14T22:40:00+08:00"),
                fetcher=fake_fetcher,
            )
            self.assertEqual(res1["status"], "pending")
            self.assertEqual(res1["pending_count"], 22)
            self.assertTrue((quotes_dir / f"{event_id}.json").exists())
            locked_nvda_entry = res1["runs"][0]["assets"][0]["entry_price"]
            self.assertAlmostEqual(locked_nvda_entry, 120.3, places=6)

            # Stage 2：45 分钟后 backfill → +30m 补齐（2 个 filled），+2h/+1d 仍 pending（4 个 pending）
            bf2 = backfill_all_races(
                races_dir=races_dir,
                quotes_dir=quotes_dir,
                as_of_utc=parse_iso_to_utc("2026-12-14T23:15:00+08:00"),
                fetcher=fake_fetcher,
            )
            self.assertEqual(bf2["updated"], 1)
            self.assertEqual(bf2["still_pending"], 1)
            q2 = json.loads((quotes_dir / f"{event_id}.json").read_text(encoding="utf-8"))
            self.assertEqual(q2["status"], "partial")
            self.assertEqual(q2["completed_windows"], 2)
            self.assertEqual(q2["pending_count"], 20)
            # 确认组合策略收益为正（NVDA 上涨 + 美国国债收益率下行）
            win30_summary = q2["runs"][0]["summary"]["by_window"]["30m"]
            self.assertGreater(win30_summary["mean_signed_ret"], 0)
            self.assertEqual(win30_summary["directional_count"], 2)
            self.assertEqual(win30_summary["hit_rate"], 1.0)

            # Stage 3：8 天后 backfill，即使早期 1m K 线已滚动裁剪，仍保留先前锁定的 entry_price 并经日线兜底补齐 2d/3d/4d/1w 全部窗口
            def rolled_fetcher(ticker: str, range_str: str) -> List[Dict[str, Any]]:
                # 丢弃最早 60 分钟 K 线模拟历史滚动过期
                return list(fake_db[ticker][60:])

            def fake_daily_fetcher(ticker: str) -> List[Dict[str, Any]]:
                base_p = 140.0 if ticker == "NVDA" else 4.20
                step = 1.5 if ticker == "NVDA" else -0.05
                out = []
                for day_off in range(0, 10):
                    ts = int(parse_iso_to_utc("2026-12-14T22:30:00+08:00")) + day_off * 86400
                    px = round(base_p + step * day_off, 4)
                    out.append({"ts_utc": ts, "open": px, "high": px, "low": px, "close": px, "volume": 1000})
                return out

            # The first daily bar starting after the 1w target is still incomplete.
            interim = evaluate_race_quotes(event_id, races_dir=races_dir, quotes_dir=quotes_dir,
                as_of_utc=parse_iso_to_utc("2026-12-23T01:00:00+08:00"),
                fetcher=rolled_fetcher, daily_fetcher=fake_daily_fetcher, save=False)
            self.assertEqual(interim["runs"][0]["assets"][0]["windows"]["1w"]["status"], "pending")
            bf3 = backfill_all_races(
                races_dir=races_dir,
                quotes_dir=quotes_dir,
                as_of_utc=parse_iso_to_utc("2026-12-24T01:00:00+08:00"),
                fetcher=rolled_fetcher,
                daily_fetcher=fake_daily_fetcher,
            )
            self.assertEqual(bf3["updated"], 1)
            self.assertEqual(bf3["still_pending"], 0)
            q3 = json.loads((quotes_dir / f"{event_id}.json").read_text(encoding="utf-8"))
            self.assertEqual(q3["status"], "complete")
            self.assertEqual(q3["pending_count"], 0)
            self.assertAlmostEqual(q3["runs"][0]["assets"][0]["entry_price"], locked_nvda_entry, places=6)
            for wname in ("2d", "3d", "4d", "1w"):
                self.assertEqual(q3["runs"][0]["assets"][0]["windows"][wname]["status"], "filled")

            # Stage 4：再次 backfill 应跳过已完成的事件
            bf4 = backfill_all_races(
                races_dir=races_dir,
                quotes_dir=quotes_dir,
                as_of_utc=parse_iso_to_utc("2026-12-24T02:00:00+08:00"),
                fetcher=rolled_fetcher,
                daily_fetcher=fake_daily_fetcher,
            )
            self.assertEqual(bf4["skipped_complete"], 1)
            self.assertEqual(bf4["updated"], 0)

    def test_backfill_shares_cache_across_events(self) -> None:
        nvda_bars = _make_bars("2026-12-14T22:25:00+08:00", minutes=120, start_price=120.0, step=0.05)
        calls: Dict[str, int] = {}

        def counting_fetcher(ticker: str, range_str: str) -> List[Dict[str, Any]]:
            calls[ticker] = calls.get(ticker, 0) + 1
            return list(nvda_bars)

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            races_dir = root / "races"
            quotes_dir = root / "quotes"
            races_dir.mkdir(parents=True)
            for idx in (1, 2, 3):
                eid = f"live-20261214-22300{idx}-test"
                payload = {
                    "event_id": eid,
                    "runs": [{
                        "event_id": eid,
                        "run_id": "deepseek__G1",
                        "model_family": "deepseek",
                        "mode": "G1",
                        "finished_at": "2026-12-14T22:30:10+08:00",
                        "status": "ok",
                        "prediction": {
                            "surprise_verdict": "高于预期",
                            "affected_assets": [{"asset": "英伟达", "ticker": "NVDA", "direction": "bullish"}],
                        },
                    }],
                }
                (races_dir / f"{eid}.json").write_text(json.dumps(payload), encoding="utf-8")

            bf = backfill_all_races(
                races_dir=races_dir,
                quotes_dir=quotes_dir,
                as_of_utc=parse_iso_to_utc("2026-12-14T23:10:00+08:00"),
                fetcher=counting_fetcher,
            )
            self.assertEqual(bf["updated"], 3)
            self.assertEqual(calls.get("NVDA"), 1)


def run_online_connectivity_check() -> bool:
    """在线实测拉取 NVDA、GC=F、BTC-USD 的 1m K 线，打印最近 3 根 K 线时间与价格。"""
    print("\n=== 在线连通实测：Yahoo Finance 1m K 线 ===")
    targets = [("NVDA", "5d"), ("GC=F", "5d"), ("BTC-USD", "5d")]
    all_ok = True
    for ticker, rng in targets:
        try:
            bars = fetch_1m_bars(ticker, range_str=rng, use_cache=False)
            assert len(bars) >= 3, f"{ticker} 返回 K 线数量不足: {len(bars)}"
            # 校验时间升序与必填字段
            for i, b in enumerate(bars[-5:]):
                for key in ("ts_utc", "iso_bjt", "open", "high", "low", "close", "volume"):
                    assert key in b, f"{ticker} 缺少字段 {key}"
                assert b["open"] > 0 and b["close"] > 0, f"{ticker} 价格非法: {b}"
                if i > 0:
                    assert bars[-5 + i]["ts_utc"] > bars[-5 + i - 1]["ts_utc"], "时间未严格升序"

            print(f"[OK] {ticker:8s} 共拉取 {len(bars):5d} 根 1m K 线，最近 3 根：")
            for b in bars[-3:]:
                print(
                    f"     {b['iso_bjt']}  O={b['open']:.4f}  H={b['high']:.4f}  "
                    f"L={b['low']:.4f}  C={b['close']:.4f}  V={b['volume']}"
                )
        except Exception as e:
            all_ok = False
            print(f"[FAIL] {ticker}: {e}")
    return all_ok


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    ap = argparse.ArgumentParser(description="Part 2B 行情追踪与收益率评测测试套件")
    ap.add_argument("--offline-only", action="store_true", help="仅运行离线单元测试，不访问外网")
    args = ap.parse_args()

    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    runner = unittest.TextTestRunner(verbosity=2)
    res = runner.run(suite)
    offline_ok = res.wasSuccessful()

    online_ok = True
    if not args.offline_only:
        online_ok = run_online_connectivity_check()

    return 0 if (offline_ok and online_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
