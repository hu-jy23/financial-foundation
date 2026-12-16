"""中文节点/资产名 → Yahoo Finance Ticker 高准确度映射模块。

覆盖：
- `fetch_series.py` 全部既有 Yahoo/FRED 锚定标的
- 12 月图谱核心节点（AI/科技、利率/美债、外汇、大宗、加密、主要股指与行业 ETF）
- 明确的资产类别（equity/futures/fx/crypto/yield/index）、24h 属性与收益率反向标注（invert_yield）
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# ---- Yahoo Finance 标的元数据目录 ----
# ticker -> {asset_class, is_24h, canonical_name, alt_tickers}
TICKER_CATALOG: Dict[str, Dict[str, Any]] = {
    # === AI / 科技 / 半导体 ===
    "NVDA": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "英伟达 (NVIDIA)",
        "alt_tickers": [],
    },
    "ORCL": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "甲骨文 (Oracle)",
        "alt_tickers": [],
    },
    "MU": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "美光科技 (Micron)",
        "alt_tickers": [],
    },
    "CRWV": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "CoreWeave",
        "alt_tickers": [],
    },
    "AVGO": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "博通 (Broadcom)",
        "alt_tickers": [],
    },
    "AMD": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "AMD",
        "alt_tickers": [],
    },
    "DELL": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "戴尔科技 (Dell)",
        "alt_tickers": [],
    },
    "9984.T": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "软银集团 (SoftBank)",
        "alt_tickers": ["SFTBY"],
    },
    "ASML": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "ASML",
        "alt_tickers": ["ASML.AS"],
    },
    "TSM": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "台积电 (TSMC)",
        "alt_tickers": ["2330.TW"],
    },
    "MSFT": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "微软 (Microsoft)",
        "alt_tickers": [],
    },
    "GOOGL": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "谷歌 (Alphabet)",
        "alt_tickers": ["GOOG"],
    },
    "META": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "Meta",
        "alt_tickers": [],
    },
    "AMZN": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "亚马逊 (Amazon)",
        "alt_tickers": [],
    },
    "AAPL": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "苹果 (Apple)",
        "alt_tickers": [],
    },
    "TSLA": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "特斯拉 (Tesla)",
        "alt_tickers": [],
    },
    "000660.KS": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "SK海力士",
        "alt_tickers": [],
    },
    "005930.KS": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "三星电子",
        "alt_tickers": [],
    },
    "^SOX": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "费城半导体指数 (SOX)",
        "alt_tickers": ["SMH", "SOXX"],
    },
    "SMH": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "半导体设备与材料 ETF (SMH)",
        "alt_tickers": ["SOXX", "^SOX"],
    },
    "IGV": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "北美科技软件 ETF (IGV)",
        "alt_tickers": [],
    },
    "VRT": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "维谛技术 / 散热与液冷 (VRT)",
        "alt_tickers": [],
    },
    "ANET": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "Arista / 网络互联 (ANET)",
        "alt_tickers": [],
    },
    "EQIX": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "Equinix / 数据中心 (EQIX)",
        "alt_tickers": ["DLR"],
    },
    "SMCI": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "超微电脑 (SMCI)",
        "alt_tickers": [],
    },
    "ARM": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "ARM",
        "alt_tickers": [],
    },
    "INTC": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "英特尔 (Intel)",
        "alt_tickers": [],
    },
    "PLTR": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "Palantir",
        "alt_tickers": [],
    },
    "CRWD": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "CrowdStrike / 网络安全",
        "alt_tickers": [],
    },
    "COIN": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "Coinbase",
        "alt_tickers": [],
    },
    "MSTR": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "Strategy / MicroStrategy",
        "alt_tickers": [],
    },
    "0700.HK": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "腾讯控股",
        "alt_tickers": ["TCEHY"],
    },
    "BABA": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "阿里巴巴",
        "alt_tickers": ["9988.HK"],
    },
    "BIDU": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "百度",
        "alt_tickers": ["9888.HK"],
    },
    "0981.HK": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "中芯国际",
        "alt_tickers": ["688981.SS"],
    },
    "688256.SS": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "寒武纪 / 国产算力",
        "alt_tickers": [],
    },
    # === 美股与全球股指（连续期货优先用于 24h 追踪） ===
    "NQ=F": {
        "asset_class": "futures",
        "is_24h": True,
        "canonical_name": "纳斯达克100期货 (NQ=F)",
        "alt_tickers": ["^NDX", "QQQ"],
    },
    "^NDX": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "纳斯达克100指数 (^NDX)",
        "alt_tickers": ["NQ=F", "QQQ"],
    },
    "QQQ": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "纳斯达克100 ETF (QQQ)",
        "alt_tickers": ["NQ=F", "^NDX"],
    },
    "ES=F": {
        "asset_class": "futures",
        "is_24h": True,
        "canonical_name": "标普500期货 (ES=F)",
        "alt_tickers": ["^GSPC", "SPY", "RSP"],
    },
    "^FTSE": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "英国富时100指数 (^FTSE)",
        "alt_tickers": [],
    },
    "^GSPC": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "标普500指数 (^GSPC)",
        "alt_tickers": ["ES=F", "SPY"],
    },
    "SPY": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "标普500 ETF (SPY)",
        "alt_tickers": ["ES=F", "^GSPC"],
    },
    "RSP": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "标普500等权 ETF (RSP)",
        "alt_tickers": ["ES=F", "^GSPC"],
    },
    "YM=F": {
        "asset_class": "futures",
        "is_24h": True,
        "canonical_name": "道琼斯工业期货 (YM=F)",
        "alt_tickers": ["^DJI", "DIA"],
    },
    "^DJI": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "道琼斯工业指数 (^DJI)",
        "alt_tickers": ["YM=F", "DIA"],
    },
    "RTY=F": {
        "asset_class": "futures",
        "is_24h": True,
        "canonical_name": "罗素2000期货 (RTY=F)",
        "alt_tickers": ["IWM", "^RUT"],
    },
    "000300.SS": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "沪深300指数",
        "alt_tickers": ["000001.SS", "510300.SS"],
    },
    "000001.SS": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "上证综指",
        "alt_tickers": ["000300.SS"],
    },
    "000688.SS": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "科创50指数",
        "alt_tickers": [],
    },
    "399006.SZ": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "创业板指",
        "alt_tickers": [],
    },
    "510880.SS": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "红利资产 ETF (510880.SS)",
        "alt_tickers": ["512890.SS", "515080.SS"],
    },
    "512890.SS": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "红利低波 ETF (512890.SS)",
        "alt_tickers": ["510880.SS"],
    },
    "588000.SS": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "科创50 ETF (588000.SS)",
        "alt_tickers": ["000688.SS"],
    },
    "159928.SZ": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "中证主要消费 ETF (159928.SZ)",
        "alt_tickers": [],
    },
    "512690.SS": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "中证酒 ETF (512690.SS)",
        "alt_tickers": ["159928.SZ"],
    },
    "159996.SZ": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "家用电器 ETF (159996.SZ)",
        "alt_tickers": [],
    },
    "512000.SS": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "券商 ETF (512000.SS)",
        "alt_tickers": [],
    },
    "512800.SS": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "中证银行 ETF (512800.SS)",
        "alt_tickers": [],
    },
    "^HSI": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "恒生指数",
        "alt_tickers": ["3033.HK", "KWEB"],
    },
    "3033.HK": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "恒生科技 ETF (3033.HK)",
        "alt_tickers": ["^HSI"],
    },
    "KWEB": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "中概互联 ETF (KWEB)",
        "alt_tickers": ["^HSI"],
    },
    "^N225": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "日经225指数",
        "alt_tickers": ["EWJ"],
    },
    "^FCHI": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "法国CAC40指数",
        "alt_tickers": ["EWQ"],
    },
    "^GDAXI": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "德国DAX指数",
        "alt_tickers": [],
    },
    "^STOXX50E": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "欧洲斯托克50指数",
        "alt_tickers": [],
    },
    "^KS11": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "韩国KOSPI指数",
        "alt_tickers": [],
    },
    "^NSEI": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "印度Nifty 50指数",
        "alt_tickers": [],
    },
    "^VIX": {
        "asset_class": "index",
        "is_24h": False,
        "canonical_name": "CBOE VIX 波动率指数",
        "alt_tickers": ["VIXY"],
    },
    # === 外汇 ===
    "DX-Y.NYB": {
        "asset_class": "index",
        "is_24h": True,
        "canonical_name": "美元指数 (DXY)",
        "alt_tickers": ["UUP"],
    },
    "JPY=X": {
        "asset_class": "fx",
        "is_24h": True,
        "canonical_name": "美元兑日元 (USD/JPY)",
        "alt_tickers": [],
    },
    "EURUSD=X": {
        "asset_class": "fx",
        "is_24h": True,
        "canonical_name": "欧元兑美元 (EUR/USD)",
        "alt_tickers": [],
    },
    "CNY=X": {
        "asset_class": "fx",
        "is_24h": True,
        "canonical_name": "美元兑人民币 (USD/CNY)",
        "alt_tickers": ["CNH=X"],
    },
    "GBPUSD=X": {
        "asset_class": "fx",
        "is_24h": True,
        "canonical_name": "英镑兑美元 (GBP/USD)",
        "alt_tickers": [],
    },
    "AUDUSD=X": {
        "asset_class": "fx",
        "is_24h": True,
        "canonical_name": "澳元兑美元 (AUD/USD)",
        "alt_tickers": [],
    },
    # === 利率 / 债券 / 信用 ===
    "^TNX": {
        "asset_class": "yield",
        "is_24h": False,
        "canonical_name": "10Y美债收益率 (^TNX)",
        "alt_tickers": ["ZN=F", "TLT", "IEF"],
    },
    "^TYX": {
        "asset_class": "yield",
        "is_24h": False,
        "canonical_name": "30Y美债收益率 (^TYX)",
        "alt_tickers": ["ZB=F", "TLT"],
    },
    "^FVX": {
        "asset_class": "yield",
        "is_24h": False,
        "canonical_name": "5Y美债收益率 (^FVX)",
        "alt_tickers": ["ZF=F"],
    },
    "^IRX": {
        "asset_class": "yield",
        "is_24h": False,
        "canonical_name": "3M美债收益率 (^IRX)",
        "alt_tickers": ["SHY"],
    },
    "ZN=F": {
        "asset_class": "futures",
        "is_24h": True,
        "canonical_name": "10Y美债期货 (ZN=F)",
        "alt_tickers": ["^TNX", "IEF", "TLT"],
    },
    "ZT=F": {
        "asset_class": "futures",
        "is_24h": True,
        "canonical_name": "2Y美债期货 (ZT=F)",
        "alt_tickers": ["SHY"],
    },
    "ZB=F": {
        "asset_class": "futures",
        "is_24h": True,
        "canonical_name": "30Y美债期货 (ZB=F)",
        "alt_tickers": ["^TYX", "TLT"],
    },
    "ZF=F": {
        "asset_class": "futures",
        "is_24h": True,
        "canonical_name": "5Y美债期货 (ZF=F)",
        "alt_tickers": ["^FVX"],
    },
    "TLT": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "20+年美债 ETF (TLT)",
        "alt_tickers": ["ZB=F", "^TNX"],
    },
    "IEF": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "7-10年美债 ETF (IEF)",
        "alt_tickers": ["ZN=F", "^TNX"],
    },
    "SHY": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "1-3年美债 ETF (SHY)",
        "alt_tickers": ["ZT=F"],
    },
    "TIP": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "通胀保值国债 ETF (TIP)",
        "alt_tickers": [],
    },
    "HYG": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "高收益债 ETF (HYG)",
        "alt_tickers": ["JNK"],
    },
    "LQD": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "投资级公司债 ETF (LQD)",
        "alt_tickers": [],
    },
    "CBON": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "中国债券 ETF (CBON)",
        "alt_tickers": ["511260.SS", "511090.SS"],
    },
    "511260.SS": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "10年国债 ETF (511260.SS)",
        "alt_tickers": ["511090.SS", "CBON"],
    },
    "511090.SS": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "30年国债 ETF (511090.SS)",
        "alt_tickers": ["511260.SS", "CBON"],
    },
    "511030.SS": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "公司债 ETF (511030.SS)",
        "alt_tickers": ["CBON"],
    },
    # === 大宗商品 / 能源 / 行业 ETF ===
    "GC=F": {
        "asset_class": "futures",
        "is_24h": True,
        "canonical_name": "COMEX黄金期货 (GC=F)",
        "alt_tickers": ["GLD"],
    },
    "GLD": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "SPDR黄金信托 (GLD)",
        "alt_tickers": ["GC=F"],
    },
    "SI=F": {
        "asset_class": "futures",
        "is_24h": True,
        "canonical_name": "COMEX白银期货 (SI=F)",
        "alt_tickers": ["SLV"],
    },
    "HG=F": {
        "asset_class": "futures",
        "is_24h": True,
        "canonical_name": "COMEX铜期货 (HG=F)",
        "alt_tickers": ["COPX"],
    },
    "BZ=F": {
        "asset_class": "futures",
        "is_24h": True,
        "canonical_name": "Brent原油期货 (BZ=F)",
        "alt_tickers": ["CL=F", "USO"],
    },
    "CL=F": {
        "asset_class": "futures",
        "is_24h": True,
        "canonical_name": "WTI原油期货 (CL=F)",
        "alt_tickers": ["BZ=F", "USO"],
    },
    "NG=F": {
        "asset_class": "futures",
        "is_24h": True,
        "canonical_name": "美国天然气期货 (NG=F)",
        "alt_tickers": ["TTF=F"],
    },
    "TTF=F": {
        "asset_class": "futures",
        "is_24h": False,
        "canonical_name": "欧洲TTF天然气期货 (TTF=F)",
        "alt_tickers": ["NG=F"],
    },
    "URA": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "Global X 铀矿 ETF (URA)",
        "alt_tickers": [],
    },
    "XLU": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "美国电力与公用事业 ETF (XLU)",
        "alt_tickers": [],
    },
    "DBMF": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "管理期货 CTA ETF (DBMF)",
        "alt_tickers": [],
    },
    "XME": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "金属与矿业 ETF (XME)",
        "alt_tickers": [],
    },
    "XLF": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "美国金融/银行 ETF (XLF)",
        "alt_tickers": [],
    },
    "VNQ": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "美国 REITs ETF (VNQ)",
        "alt_tickers": [],
    },
    # === 加密货币 ===
    "BTC-USD": {
        "asset_class": "crypto",
        "is_24h": True,
        "canonical_name": "比特币 (BTC-USD)",
        "alt_tickers": ["IBIT"],
    },
    "IBIT": {
        "asset_class": "equity",
        "is_24h": False,
        "canonical_name": "iShares比特币信托 (IBIT)",
        "alt_tickers": ["BTC-USD"],
    },
    "ETH-USD": {
        "asset_class": "crypto",
        "is_24h": True,
        "canonical_name": "以太坊 (ETH-USD)",
        "alt_tickers": [],
    },
}

YIELD_TICKERS = {"^TNX", "^TYX", "^FVX", "^IRX"}
BOND_PRICE_TICKERS = {"ZN=F", "ZT=F", "ZB=F", "ZF=F", "TLT", "IEF", "SHY", "TIP", "CBON", "511260.SS", "511090.SS", "511030.SS"}

# 当资产名为以下连续期货优先指数时，即使模型 hint 了现货指数代码，也优先用连续期货做 24h 追踪
FUTURES_PREFERRED_OVERRIDES = {
    "NQ=F": {"^NDX", "NDX"},
    "ES=F": {"^GSPC", "GSPC", "SPX"},
}

# ---- 别名表：alias -> (ticker, default_invert_yield, default_invert_fx) ----
# 说明：
# - invert_yield=True：当标的按“债券价格”表述（如“美国国债”“10Y美债”）但代码为收益率（^TNX）时，
#   看多债券 = 看空收益率；或按“收益率”表述（如“2Y美债收益率”）但代码为债期（ZT=F）时，看多收益率 = 看空债期。
# - invert_fx=True：当标的按“日元”“人民币”单体货币表述而 Yahoo 代码为 USD/JPY (JPY=X) / USD/CNY (CNY=X) 时，
#   看多日元/人民币 = 看空 USD/JPY 或 USD/CNY。
ALIAS_SPECS: List[Tuple[str, bool, bool, List[str]]] = [
    # --- AI / 科技 / 半导体 ---
    ("NVDA", False, False, [
        "NVIDIA", "英伟达", "辉达", "NVDA", "GPU与AI加速器", "GPU", "AI加速器",
        "人工智能算力", "AI算力", "算力芯片", "AI芯片",
    ]),
    ("ORCL", False, False, ["甲骨文", "甲骨文公司", "Oracle", "ORCL"]),
    ("MU", False, False, [
        "美光", "美光科技", "Micron", "Micron Technology", "MU",
        "HBM与存储芯片", "HBM", "存储芯片", "DRAM",
    ]),
    ("CRWV", False, False, ["CoreWeave", "CRWV", "核心织网"]),
    ("AVGO", False, False, [
        "博通", "Broadcom", "AVGO", "定制AI芯片与ASIC", "定制AI芯片", "ASIC",
    ]),
    ("AMD", False, False, ["AMD", "超威半导体", "超威"]),
    ("DELL", False, False, ["戴尔", "戴尔科技", "Dell", "Dell Technologies", "DELL", "AI服务器"]),
    ("9984.T", False, False, ["软银", "软银集团", "SoftBank", "SoftBank Group", "9984.T", "9984"]),
    ("ASML", False, False, ["ASML", "阿斯麦", "光刻机"]),
    ("TSM", False, False, [
        "TSMC", "台积电", "台湾积体电路", "TSM", "2330.TW",
        "晶圆制造与先进制程", "先进制程", "先进封装与CoWoS", "CoWoS",
    ]),
    ("MSFT", False, False, [
        "微软", "Microsoft", "MSFT", "云服务与超大规模云厂商",
        "超大规模云厂商", "云服务", "云厂商", "Hyperscaler",
    ]),
    ("GOOGL", False, False, ["谷歌", "Alphabet", "Google", "GOOGL", "GOOG"]),
    ("META", False, False, ["Meta", "META", "脸书", "Facebook"]),
    ("AMZN", False, False, ["亚马逊", "Amazon", "AMZN", "AWS"]),
    ("AAPL", False, False, ["苹果", "Apple", "AAPL"]),
    ("TSLA", False, False, ["特斯拉", "Tesla", "TSLA"]),
    ("000660.KS", False, False, ["SK海力士", "SK hynix", "SKHynix", "海力士", "SKH", "000660.KS", "000660"]),
    ("005930.KS", False, False, ["三星电子", "三星", "Samsung", "Samsung Electronics", "SAMSUNG", "005930.KS", "005930"]),
    ("^SOX", False, False, [
        "费城半导体指数SOX", "费城半导体指数", "费城半导体", "半导体指数", "SOX", "^SOX", "PHLX半导体",
    ]),
    ("SMH", False, False, ["半导体设备与材料", "半导体设备", "半导体ETF", "芯片设备", "SMH"]),
    ("IGV", False, False, ["软件", "SaaS", "IGV", "软件/SaaS", "软件/SaaS/IGV", "软件与SaaS", "美股软件", "软件ETF"]),
    ("VRT", False, False, ["Vertiv", "维谛技术", "散热与液冷", "液冷", "VRT"]),
    ("ANET", False, False, ["Arista", "ANET", "光模块、交换机与网络互联", "光模块", "交换机"]),
    ("EQIX", False, False, ["Equinix", "数据中心", "IDC", "EQIX"]),
    ("SMCI", False, False, ["超微电脑", "Super Micro", "SMCI"]),
    ("ARM", False, False, ["ARM", "安谋"]),
    ("INTC", False, False, ["英特尔", "Intel", "INTC"]),
    ("PLTR", False, False, ["Palantir", "PLTR"]),
    ("CRWD", False, False, ["CrowdStrike", "网络安全", "CRWD"]),
    ("COIN", False, False, ["Coinbase", "COIN", "数字资产交易所与托管"]),
    ("MSTR", False, False, ["MicroStrategy", "Strategy", "MSTR", "企业财库持币"]),
    ("0700.HK", False, False, ["腾讯", "腾讯控股", "Tencent", "0700.HK"]),
    ("BABA", False, False, ["阿里巴巴", "阿里", "Alibaba", "BABA", "9988.HK"]),
    ("BIDU", False, False, ["百度", "Baidu", "BIDU", "9888.HK"]),
    ("0981.HK", False, False, ["中芯国际", "SMIC", "0981.HK", "688981.SS"]),
    ("688256.SS", False, False, ["寒武纪", "国产算力", "688256.SS"]),
    # --- 股指与宽基 ---
    ("NQ=F", False, False, [
        "纳斯达克100", "纳斯达克100指数", "纳指100", "纳指期货", "纳指", "纳斯达克",
        "Nasdaq 100", "Nasdaq100", "NDX", "NQ", "NQ=F", "纳斯达克指数",
    ]),
    ("^NDX", False, False, ["^NDX"]),
    ("QQQ", False, False, ["QQQ", "纳指ETF", "纳斯达克100ETF"]),
    ("ES=F", False, False, [
        "标普500", "标普500指数", "标普500与等权指数", "标普期货", "标普",
        "S&P 500", "S&P500", "SP500", "SPX", "ES", "ES=F", "美股大盘", "美股",
    ]),
    ("^GSPC", False, False, ["^GSPC"]),
    ("SPY", False, False, ["SPY", "标普500ETF"]),
    ("RSP", False, False, ["RSP", "标普500等权", "标普500等权ETF", "标普500等权ETF(RSP)", "等权标普"]),
    ("YM=F", False, False, ["道琼斯", "道指", "道指期货", "Dow Jones", "YM=F", "DJI"]),
    ("^DJI", False, False, ["^DJI"]),
    ("RTY=F", False, False, ["罗素2000", "美股小盘股", "Russell 2000", "RTY=F", "IWM"]),
    ("000300.SS", False, False, ["A股", "A股市场", "沪深300", "沪深300指数", "CSI300", "CSI 300", "000300.SS", "中国股市"]),
    ("000001.SS", False, False, ["上证综指", "上证指数", "沪指", "000001.SS"]),
    ("000688.SS", False, False, ["科创50", "科创50指数", "000688.SS"]),
    ("399006.SZ", False, False, ["创业板指", "创业板", "399006.SZ"]),
    ("510880.SS", False, False, [
        "红利资产", "红利资产与高股息指数", "红利ETF", "高股息", "高股息资产", "高股息指数",
        "A股红利", "中国红利股票", "中国高股息股票", "510880.SS", "510880",
    ]),
    ("512890.SS", False, False, ["红利低波", "红利低波指数", "中证红利低波", "红利低波ETF", "512890.SS"]),
    ("588000.SS", False, False, [
        "科创50ETF", "中国科技成长股", "中国AI科技股", "A股AI算力链", "A股AI及科技成长",
        "A股AI", "A股科技", "588000.SS",
    ]),
    ("159928.SZ", False, False, [
        "消费ETF", "中证主要消费ETF", "主要消费", "食品饮料", "消费龙头", "消费龙头股",
        "A股消费", "159928.SZ",
    ]),
    ("512690.SS", False, False, ["白酒", "中证白酒", "中证白酒指数", "白酒板块", "酒ETF", "512690.SS"]),
    ("159996.SZ", False, False, ["家用电器", "白色家电", "家电板块", "家电ETF", "159996.SZ"]),
    ("512000.SS", False, False, ["券商ETF", "证券板块", "券商板块", "券商", "512000.SS"]),
    ("512800.SS", False, False, ["中证银行", "中证银行指数", "A股银行", "A股银行板块", "银行ETF", "512800.SS"]),
    ("^HSI", False, False, ["恒生指数", "恒指", "港股", "港股市场", "恒生指数与恒生科技指数", "HSI", "^HSI", "香港股市"]),
    ("3033.HK", False, False, ["恒生科技", "恒生科技指数", "HSTECH", "3033.HK"]),
    ("KWEB", False, False, ["中概互联", "中概股", "KWEB"]),
    ("^N225", False, False, ["日经225", "日经225指数", "日经指数", "日经", "日股", "日本股市", "Nikkei 225", "Nikkei", "N225", "^N225"]),
    ("^FCHI", False, False, ["法国CAC40", "CAC40", "CAC 40", "法国股市", "法国主权", "法国主权债", "法国预算", "^FCHI", "FCHI"]),
    ("^GDAXI", False, False, ["德国DAX", "DAX", "德国股市", "^GDAXI"]),
    ("^STOXX50E", False, False, ["欧洲斯托克50", "欧股", "欧元区股市", "Euro Stoxx 50", "^STOXX50E"]),
    ("^KS11", False, False, ["韩国KOSPI", "韩国综合股价指数KOSPI", "韩国KOSPI指数", "KOSPI", "韩国股市", "^KS11"]),
    ("^NSEI", False, False, ["印度Nifty 50", "印度Nifty 50指数", "Nifty 50", "Nifty50", "印度股市", "^NSEI"]),
    ("^VIX", False, False, ["VIX", "^VIX", "恐慌指数", "CBOE VIX", "CBOE VIX 指数", "隐含波动率与实现波动率", "波动率风险溢价", "波动率指数"]),
    # --- 外汇 ---
    ("DX-Y.NYB", False, False, [
        "美元", "美元指数", "DXY", "美元指数DXY", "美元指数DXY与广义美元指数",
        "美元广义指数", "DX-Y.NYB", "USD", "美指",
    ]),
    ("JPY=X", False, False, ["美元兑日元", "USDJPY", "USD/JPY", "JPY=X", "美日", "美日汇率"]),
    ("JPY=X", False, True, ["日元", "JPY", "日元汇率", "日本银行与YCC"]),
    ("EURUSD=X", False, False, ["欧元", "欧元兑美元", "欧元与欧元体系", "EURUSD", "EUR/USD", "EUR", "EURUSD=X", "欧美", "欧元汇率"]),
    ("CAD=X", False, True, ["加元", "加拿大元", "CAD"]),
    ("CAD=X", False, False, ["美元/加元", "美元兑加元", "USD/CAD", "USDCAD", "CAD=X"]),
    ("CNY=X", False, False, ["美元/离岸人民币", "美元/人民币", "美元兑人民币", "美元兑离岸人民币", "USDCNY", "USD/CNY", "USDCNH", "USD/CNH", "CNY=X", "CNH=X"]),
    ("CNY=X", False, True, ["人民币", "离岸人民币", "在岸人民币", "人民币与离岸人民币", "CNY", "CNH", "RMB"]),
    ("GBPUSD=X", False, False, ["英镑", "英镑兑美元", "GBPUSD", "GBP/USD", "GBPUSD=X"]),
    ("AUDUSD=X", False, False, ["澳元", "澳元兑美元", "AUDUSD", "AUD/USD", "AUDUSD=X"]),
    # --- 利率与债券 ---
    ("^TNX", False, False, [
        "10Y美债收益率", "10年期美债收益率", "十年期美债收益率", "美债10Y收益率",
        "美债收益率", "美国10年期国债收益率", "10Y收益率", "US10Y Yield", "10Y Yield",
        "TNX", "^TNX", "DGS10", "长端美债收益率", "实际利率", "期限溢价",
    ]),
    ("^TNX", True, False, [
        "美国国债", "10Y美债", "美债10Y", "10年期美债", "十年期美债",
        "美债", "美国10年期国债", "US10Y", "美债价格", "10Y国债",
    ]),
    ("ZN=F", False, False, ["10Y美债期货", "10年期美债期货", "十年期美债期货", "美债期货", "ZN", "ZN=F"]),
    ("ZT=F", False, False, ["2Y美债", "2年期美债", "两年期美债", "美债2Y", "2Y美债期货", "2年期美债期货", "短端美债", "ZT", "ZT=F", "US2Y"]),
    ("ZT=F", True, False, [
        "美债2年期收益率", "2Y美债收益率", "2年期美债收益率", "两年期美债收益率", "美债2Y收益率",
        "美国2年期国债收益率", "DGS2", "短端美债收益率", "货币政策冲击的期限结构传导",
        "政策利率与目标区间", "联邦基金期货",
    ]),
    ("^TYX", False, False, ["30Y美债收益率", "30年期美债收益率", "美债30Y收益率", "^TYX", "TYX"]),
    ("^TYX", True, False, ["30Y美债", "30年期美债", "美债30Y"]),
    ("ZB=F", False, False, ["30Y美债期货", "30年期美债期货", "ZB=F"]),
    ("^FVX", False, False, ["5Y美债收益率", "5年期美债收益率", "^FVX", "FVX"]),
    ("^FVX", True, False, ["5Y美债", "5年期美债", "美债5Y"]),
    ("ZF=F", False, False, ["5Y美债期货", "5年期美债期货", "ZF=F"]),
    ("^IRX", False, False, ["3M美债收益率", "3个月美债收益率", "^IRX", "IRX"]),
    ("TLT", False, False, ["TLT", "20年期美债ETF", "长久期美债", "长债ETF", "长端美债"]),
    ("IEF", False, False, ["IEF", "7-10年美债ETF", "中期美债ETF"]),
    ("SHY", False, False, ["SHY", "1-3年美债ETF", "短期美债ETF"]),
    ("TIP", False, False, ["TIPS", "美国通胀保值国债TIPS", "通胀保值国债", "TIP"]),
    ("HYG", False, False, ["高收益债", "美国高收益债", "垃圾债", "高收益信用债", "高收益债ETF", "HYG", "JNK", "信用利差", "AI相关企业CDS"]),
    ("LQD", False, False, ["投资级公司债", "投资级债", "IG债", "LQD"]),
    ("CBON", False, False, ["中国国债", "中国债券", "中国国债与政策性金融债", "中国债券ETF", "CBON"]),
    ("511260.SS", False, False, [
        "10年国债ETF", "中国10年期国债", "10年期国债期货", "中国10Y国债", "中国国债10Y", "511260.SS",
    ]),
    ("511090.SS", False, False, [
        "30年国债ETF", "30年期中国国债ETF", "中国30年期国债", "30年期国债期货",
        "中国长期国债", "中国长期利率债", "长期利率债", "511090.SS",
    ]),
    ("511030.SS", False, False, [
        "公司债ETF", "中高等级公司债ETF", "中国高等级信用债", "中短期限高等级信用债",
        "中短久期高等级信用债", "高等级信用债", "中国高等级中短期信用债", "511030.SS",
    ]),
    # --- 大宗商品 / 能源 / 行业 ETF ---
    ("GC=F", False, False, [
        "黄金", "现货黄金", "COMEX黄金", "COMEX黄金期货", "黄金期货", "国际金价", "金价",
        "Gold", "XAU", "XAUUSD", "GC", "GC=F", "央行购金与黄金需求结构",
    ]),
    ("GLD", False, False, ["SPDR黄金信托GLD", "黄金ETF", "GLD"]),
    ("SI=F", False, False, [
        "白银", "白银与贵金属", "现货白银", "COMEX白银", "COMEX白银期货", "白银期货",
        "贵金属", "Silver", "XAG", "XAGUSD", "SI", "SI=F",
    ]),
    ("HG=F", False, False, [
        "铜", "铜与工业金属", "COMEX铜", "COMEX铜期货", "铜期货", "沪铜", "伦铜", "LME铜",
        "工业金属", "Copper", "HG", "HG=F", "铜冶炼加工费",
    ]),
    ("BZ=F", False, False, [
        "原油", "布伦特原油", "布油", "Brent", "Brent原油", "Brent期货", "原油与Brent/WTI",
        "原油与Brent／WTI", "原油供给冲击的宏观传导", "国际油价", "油价",
        "OPEC与闲置产能", "战略储备与能源安全", "BZ", "BZ=F",
    ]),
    ("CL=F", False, False, ["原油（WTI）", "WTI原油", "WTI", "美油", "西德州原油", "WTI期货", "NYMEX原油", "CL", "CL=F"]),
    ("NG=F", False, False, ["天然气", "美国天然气", "天然气与LNG", "LNG", "天然气期货", "Natural Gas", "Henry Hub", "NG", "NG=F"]),
    ("TTF=F", False, False, ["TTF", "TTF天然气", "TTF天然气期货", "欧洲天然气", "TTF=F"]),
    ("URA", False, False, ["铀", "铀矿", "铀矿ETF", "Global X 铀矿 ETF(URA)", "核电", "URA"]),
    ("XLU", False, False, ["电力与公用事业", "电力、电网与发电容量", "美国公用事业/电力 ETF(XLU)", "电力", "电网", "公用事业", "智能配电网", "XLU"]),
    ("DBMF", False, False, ["趋势跟随与CTA", "管理期货", "管理期货 CTA ETF(DBMF)", "CTA", "DBMF"]),
    ("XME", False, False, ["金属与矿业", "金属与矿业 ETF(XME)", "铝与电力成本", "铁矿石与钢铁", "煤炭与焦煤", "XME"]),
    ("XLF", False, False, ["商业银行业", "银行股", "美股银行", "金融股", "XLF"]),
    ("VNQ", False, False, ["REITs", "REITs与基础设施资产", "美国房地产", "VNQ"]),
    # --- 加密货币 ---
    ("BTC-USD", False, False, [
        "比特币", "Bitcoin", "BTC", "BTC-USD", "BTCUSD", "比特币/BTC",
        "加密货币", "数字货币", "比特币挖矿、区块奖励与矿工", "比特币密码安全与升级重定价",
    ]),
    ("IBIT", False, False, ["IBIT", "比特币ETF", "现货加密ETF", "现货比特币ETF", "iShares 比特币信托 IBIT"]),
    ("ETH-USD", False, False, ["以太坊", "以太币", "Ethereum", "ETH", "ETH-USD", "ETHUSD", "以太坊与智能合约平台"]),
]

_YIELD_KEYWORDS = ("收益率", "利率", "yield", "rate", "bps", "利差", "oas")
_BOND_PRICE_KEYWORDS = ("国债", "美债", "债券", "treasury", "bond", "note", "债价", "债期", "利率债", "信用债")
_YAHOO_EXCHANGE_SUFFIXES = (
    "SS|SZ|HK|T|KS|KQ|TW|TWO|L|DE|PA|AS|MI|MC|SW|TO|AX|SI|NS|BO|NYB|CBT|CMX|NYM"
)
_VALID_YAHOO_RE = re.compile(
    rf"^(?:\^[A-Z0-9.\-]{{1,12}}|[A-Z0-9]{{1,6}}(?:=[FX]|-USD|-USDT|\.(?:{_YAHOO_EXCHANGE_SUFFIXES}))?|[0-9]{{4,6}}\.(?:SS|SZ|HK|T|KS|TW)|DX-Y\.NYB)$"
)
_EXPLICIT_EXCHANGE_TICKER_RE = re.compile(
    rf"^(?:\^[A-Z0-9.\-]{{1,12}}|[A-Z0-9]{{1,6}}(?:=[FX]|-USD|-USDT|\.(?:{_YAHOO_EXCHANGE_SUFFIXES}))|[0-9]{{4,6}}\.(?:SS|SZ|HK|T|KS|TW)|DX-Y\.NYB)$"
)
# 中金所国债期货简称（T/TL/TF/TS）易与美股代码（如 T=AT&T）冲突，命中债券语境时禁止作为美股 raw ticker
_CFFEX_BOND_FUTURES_CODES = frozenset({"T", "TL", "TF", "TS"})


def _norm(text: str) -> str:
    """标准化中英文别名（全角转半角、去空白与装饰符号、小写）。"""
    if not text:
        return ""
    s = text.strip()
    trans = str.maketrans({
        "／": "/",
        "（": "(",
        "）": ")",
        "　": " ",
        "—": "-",
        "–": "-",
    })
    s = s.translate(trans).lower()
    s = re.sub(r"[\s_\-]+", "", s)
    return s


# 构建索引
_EXACT_MAP: Dict[str, Tuple[str, bool, bool]] = {}
_NORM_MAP: Dict[str, Tuple[str, bool, bool]] = {}
# (pattern_key, is_cjk, ticker, inv_y, inv_fx)
_SUBSTRING_CANDIDATES: List[Tuple[str, bool, str, bool, bool]] = []


def _build_indexes() -> None:
    seen_sub = set()
    for ticker, inv_y, inv_fx, aliases in ALIAS_SPECS:
        for a in aliases:
            key_exact = a.strip().lower()
            if key_exact and key_exact not in _EXACT_MAP:
                _EXACT_MAP[key_exact] = (ticker, inv_y, inv_fx)
            key_norm = _norm(a)
            if key_norm and key_norm not in _NORM_MAP:
                _NORM_MAP[key_norm] = (ticker, inv_y, inv_fx)
            has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in key_norm)
            if has_cjk and len(key_norm) >= 2:
                if (key_norm, True) not in seen_sub:
                    seen_sub.add((key_norm, True))
                    _SUBSTRING_CANDIDATES.append((key_norm, True, ticker, inv_y, inv_fx))
            elif not has_cjk and len(key_exact) >= 3:
                if (key_exact, False) not in seen_sub:
                    seen_sub.add((key_exact, False))
                    _SUBSTRING_CANDIDATES.append((key_exact, False, ticker, inv_y, inv_fx))
    # 长词优先匹配（如“美元兑日元”先于“美元/日元”，“10Y美债收益率”先于“10Y美债”，“WTI原油”先于“原油”）
    _SUBSTRING_CANDIDATES.sort(key=lambda x: len(x[0]), reverse=True)


_build_indexes()


def _infer_ticker_meta(ticker: str) -> Dict[str, Any]:
    """返回 catalog 元数据；对未收录但合法的 Yahoo 代码按规则推断。"""
    if ticker in TICKER_CATALOG:
        return dict(TICKER_CATALOG[ticker])
    t = ticker.upper()
    if t in YIELD_TICKERS:
        return {"asset_class": "yield", "is_24h": False, "canonical_name": t, "alt_tickers": []}
    if t.endswith("=F"):
        return {"asset_class": "futures", "is_24h": True, "canonical_name": t, "alt_tickers": []}
    if t.endswith("=X"):
        return {"asset_class": "fx", "is_24h": True, "canonical_name": t, "alt_tickers": []}
    if t.endswith("-USD") or t.endswith("-USDT"):
        return {"asset_class": "crypto", "is_24h": True, "canonical_name": t, "alt_tickers": []}
    if t.startswith("^") or t == "DX-Y.NYB":
        return {"asset_class": "index", "is_24h": t == "DX-Y.NYB", "canonical_name": t, "alt_tickers": []}
    return {"asset_class": "equity", "is_24h": False, "canonical_name": t, "alt_tickers": []}


def _infer_invert_yield(ticker: str, asset_name: str, default_invert: bool) -> bool:
    """精确区分收益率代码（^TNX）与债价表述，避免“看多债券=看空收益率”方向算反。"""
    low = (asset_name or "").strip().lower()
    # “利率债”指国债/政金债等债券价格品种，不应触发“利率”收益率关键词
    low_for_yield = low.replace("利率债", "")
    has_yield_kw = any(k in low_for_yield for k in _YIELD_KEYWORDS)
    has_bond_kw = any(k in low for k in _BOND_PRICE_KEYWORDS)
    if ticker in YIELD_TICKERS:
        if has_yield_kw:
            return False
        if has_bond_kw:
            return True
        return default_invert
    if ticker in BOND_PRICE_TICKERS:
        if has_yield_kw:
            return True
        return False
    return False


def _infer_invert_fx(ticker: str, asset_name: str, default_invert: bool) -> bool:
    """区分 USD/JPY (美元兑日元) 与单体货币 JPY (日元) 的方向语义。"""
    if ticker not in {"JPY=X", "CNY=X", "CAD=X"}:
        return False
    low = _norm(asset_name or "")
    if not low:
        return default_invert
    # 明确写“美元兑…”或 “usd…” 时与 USD/XXX 同向
    if "美元兑" in low or "美元/" in low or low.startswith("usd") or "美日" in low or ticker.lower().replace("=x", "=x") == low:
        return False
    if ticker == "CAD=X" and ("加元" in low or "加拿大元" in low or low == "cad"):
        return True
    if ticker == "JPY=X" and ("日元" in low or low == "jpy"):
        return True
    if ticker == "CNY=X" and ("人民币" in low or low in {"cny", "cnh", "rmb"}):
        return True
    return default_invert


def _clean_hint_ticker(hint_ticker: str) -> str:
    if not hint_ticker:
        return ""
    s = hint_ticker.strip().upper()
    # 去掉常见前缀如 "NASDAQ:NVDA" / "NYSE:ORCL"
    if ":" in s and not s.startswith("^"):
        s = s.split(":", 1)[1].strip()
    # 上交所代码常见写法 600519.SH -> Yahoo Finance 标准 600519.SS
    if re.match(r"^[0-9]{6}\.SH$", s):
        s = s[:-3] + ".SS"
    return s


def _lookup_name(text: str) -> Optional[Tuple[str, bool, bool, str]]:
    """按精确 → 标准化 → 括号拆解 → 长词子串的顺序匹配资产名。"""
    if not text or not text.strip():
        return None
    raw_low = text.strip().lower()
    if raw_low in _EXACT_MAP:
        t, iy, ifx = _EXACT_MAP[raw_low]
        return t, iy, ifx, "exact_alias"

    normed = _norm(text)
    if normed in _NORM_MAP:
        t, iy, ifx = _NORM_MAP[normed]
        return t, iy, ifx, "normalized_alias"

    # 拆解括号，例如 “英伟达 (NVDA)” 或 “美国国债(10Y)”
    m = re.match(r"^([^()（）]+)[(（]([^()（）]+)[)）]$", text.strip())
    if m:
        left, right = m.group(1).strip(), m.group(2).strip()
        for part in (left, right):
            p_norm = _norm(part)
            if p_norm in _NORM_MAP:
                t, iy, ifx = _NORM_MAP[p_norm]
                return t, iy, ifx, "paren_alias"

    # 长词子串匹配（CJK 用子串匹配；纯 ASCII 用词边界匹配防止 "arm" 误命中 "pharma"、"meta" 误命中 "metal"）
    for key_pat, is_cjk, t, iy, ifx in _SUBSTRING_CANDIDATES:
        if is_cjk:
            if key_pat in normed:
                return t, iy, ifx, "substring_alias"
        else:
            if re.search(rf"(?<![a-z0-9]){re.escape(key_pat)}(?![a-z0-9])", raw_low):
                return t, iy, ifx, "substring_alias"

    return None


def resolve_ticker(asset_name: str, hint_ticker: str = "") -> Dict[str, Any]:
    """将中文节点/资产名（可选搭配模型建议代码）解析为标准 Yahoo Finance Ticker 契约。

    返回字段：
        ticker: str               Yahoo Finance 代码（无法解析时为 ""）
        asset_class: str          "equity" | "futures" | "fx" | "crypto" | "yield" | "index" | "unknown"
        is_24h: bool              是否支持近 24h 连续追踪（期货/外汇/加密/DXY）
        invert_yield: bool        是否需对收益率反向折算（如看多“美国国债”对应 ^TNX 下行）
        invert_fx: bool           是否需对 FX 报价反向折算（如看多“日元”对应 JPY=X 下行）
        canonical_name: str       标准标的名称
        alt_tickers: list[str]    备选 Yahoo 代码（如 NQ=F 兼 ^NDX/QQQ）
        matched_by: str           命中路径（用于审计和调试）
    """
    name = (asset_name or "").strip()
    hint = _clean_hint_ticker(hint_ticker)

    # GB10YT=X 返回 404，不能按 =X 规则当成外汇。
    if hint == "GB10YT=X":
        hint = ""

    name_hit = _lookup_name(name)
    if re.fullmatch(r"(?:英国)?(?:富时|FTSE)\s*100(?:指数)?", name, re.I):
        name_hit = ("^FTSE", False, False, "exact_alias")
    hint_hit: Optional[Tuple[str, bool, bool, str]] = None
    if hint:
        if hint in TICKER_CATALOG:
            hint_hit = (hint, False, False, "hint_catalog")
        else:
            hh = _lookup_name(hint)
            if hh:
                hint_hit = (hh[0], hh[1], hh[2], "hint_alias")
            elif _VALID_YAHOO_RE.match(hint):
                name_low = name.lower()
                is_cffex_collision = (
                    hint in _CFFEX_BOND_FUTURES_CODES
                    and any(k in name_low for k in _BOND_PRICE_KEYWORDS)
                )
                if not is_cffex_collision:
                    hint_hit = (hint, False, False, "hint_raw_ticker")

    chosen_ticker = ""
    default_iy = False
    default_ifx = False
    matched_by = "unresolved"

    if re.search(r"(?<![A-Z])CL=F(?![A-Z])", name.upper()) or (hint == "CL=F" and "原油" in name):
        name_hit = ("CL=F", False, False, "exact_alias")
    if re.search(r"(?<![A-Z])XLE(?![A-Z])", name.upper()) or (
        hint == "XLE" and (not name_hit or name_hit[3] in {"substring_alias", "paren_alias"})
    ):
        name_hit = ("XLE", False, False, "exact_alias")
    if name_hit and hint_hit:
        n_ticker, n_iy, n_ifx, n_src = name_hit
        h_ticker, h_iy, h_ifx, h_src = hint_hit
        # 1) 连续期货优先：纳斯达克100/标普500 即使模型给了 ^NDX/^GSPC 也优先 NQ=F/ES=F
        if n_ticker in FUTURES_PREFERRED_OVERRIDES and h_ticker in FUTURES_PREFERRED_OVERRIDES[n_ticker]:
            chosen_ticker, default_iy, default_ifx, matched_by = n_ticker, n_iy, n_ifx, f"{n_src}+futures_preferred"
        # 2) 明确指定美债期货（如 hint=ZN=F / ZT=F）且名称命中美债，尊重期货代码以获 24h 追踪
        elif h_ticker in BOND_PRICE_TICKERS and n_ticker in YIELD_TICKERS:
            chosen_ticker, default_iy, default_ifx, matched_by = h_ticker, False, False, f"{h_src}+bond_futures"
        # 3) 名称精确/标准命中 catalog 时优先名称（防止模型幻觉写错代码），
        #    若名称仅是弱子串命中（如“长江电力”弱匹配“电力”->XLU），优先显式交易所后缀代码或 catalog hint
        elif n_src in {"exact_alias", "normalized_alias", "paren_alias"}:
            chosen_ticker, default_iy, default_ifx, matched_by = n_ticker, n_iy, n_ifx, n_src
        elif h_src == "hint_catalog" or (
            h_src == "hint_raw_ticker" and bool(_EXPLICIT_EXCHANGE_TICKER_RE.match(h_ticker))
        ):
            chosen_ticker, default_iy, default_ifx, matched_by = h_ticker, h_iy, h_ifx, h_src
        else:
            chosen_ticker, default_iy, default_ifx, matched_by = n_ticker, n_iy, n_ifx, n_src
    elif name_hit:
        chosen_ticker, default_iy, default_ifx, matched_by = name_hit
    elif hint_hit:
        chosen_ticker, default_iy, default_ifx, matched_by = hint_hit
    else:
        # 检查 asset_name 本身是不是一个合法的 Yahoo Ticker（如 "SMCI", "000300.SS", "^GSPC"）
        upper_name = _clean_hint_ticker(name)
        if upper_name and _VALID_YAHOO_RE.match(upper_name):
            chosen_ticker, default_iy, default_ifx, matched_by = upper_name, False, False, "raw_ticker"

    if not chosen_ticker:
        return {
            "ticker": "",
            "asset_class": "unknown",
            "is_24h": False,
            "invert_yield": False,
            "invert_fx": False,
            "canonical_name": name,
            "alt_tickers": [],
            "matched_by": "unresolved",
        }

    meta = _infer_ticker_meta(chosen_ticker)
    inv_y = _infer_invert_yield(chosen_ticker, name, default_iy)
    inv_fx = _infer_invert_fx(chosen_ticker, name, default_ifx)

    return {
        "ticker": chosen_ticker,
        "asset_class": meta["asset_class"],
        "is_24h": bool(meta["is_24h"]),
        "invert_yield": bool(inv_y),
        "invert_fx": bool(inv_fx),
        "canonical_name": meta["canonical_name"],
        "alt_tickers": list(meta.get("alt_tickers", [])),
        "matched_by": matched_by,
    }


def list_supported_tickers() -> List[Dict[str, Any]]:
    """返回内置支持的全部标的元数据列表。"""
    return [
        {"ticker": t, **meta}
        for t, meta in sorted(TICKER_CATALOG.items(), key=lambda kv: (kv[1]["asset_class"], kv[0]))
    ]
