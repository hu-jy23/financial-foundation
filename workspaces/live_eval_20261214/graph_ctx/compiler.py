"""G2 双层状态化金融图谱上下文编译器（Part 2C · Hydrogen-C）。

职责：
1. 高速内存慢层图索引：一次性加载 catalog_index.json + 全部 305 个慢层 Markdown（213 概念 + 92 机制）
   的 frontmatter 与正文相对链接，构建双层邻接拓扑（概念 ↔ 机制 ↔ 概念 / 子概念 ↔ 父概念）。
2. 中英文实体/别名精准锚定：支持中文节点名、英文公司名、股票/商品/外汇代码与常见别名映射，
   并自动按截点时间过滤未生效节点与事后修订段落。
3. 严格零未来泄漏的快层读取：
   - shocks.jsonl / nodes/*.jsonl：严格保留 occurred_at / time_bjt / date < cutoff_ts；
   - claims/*.jsonl：严格保留 as_of <= cutoff_date 且 latest_shock < cutoff_ts，同 claim_id 取截点内最新；
   - expectations/*.jsonl：严格保留 as_of <= cutoff_date 且 source_date <= cutoff_date，同 exp_id 取截点内最新，
     将 status=="活跃" 置顶高亮，并对历史失效/已替代旧值显式警示，杜绝旧预期回流。
4. 1–2 跳顺图传导展开与紧凑 Token/字符预算控制（<= max_chars），同时提供消融开关：
   - include_expectations=False：无非日历预期消融；
   - slow_only=True：仅慢层图谱消融。
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import pathlib
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import yaml

BJT = datetime.timezone(datetime.timedelta(hours=8))
UTC = datetime.timezone.utc

# 路径常量（与 workspaces/live_eval_20261214/schemas.py 保持 100% 一致）
LIVE_EVAL_ROOT = pathlib.Path(__file__).resolve().parents[1]
WT_RECENT_ROOT = pathlib.Path(__file__).resolve().parents[3]
DEFAULT_GRAPH_ROOT = WT_RECENT_ROOT / "graph"
DEFAULT_RECENT_ROOT = DEFAULT_GRAPH_ROOT / "50_recent"

_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

# ---- 节点状态排序与活跃性定义 ----
CLAIM_STATUS_RANK = {
    "主导": 0,
    "博弈中": 1,
    "边缘化": 2,
    "已证伪": 3,
}

EXP_TYPE_RANK = {
    "共识与目标": 0,
    "市场隐含": 1,
    "情景阈值": 2,
    "催化窗口": 3,
}

# 抽象元概念（二阶推荐时给予轻度降权，避免压过可交易的具体标的/核心宏观因子）
ABSTRACT_META_IDS: Set[str] = {
    "C-EXPECT-05",   # 主观概率与风险中性概率
    "C-EXPECT-15",   # 投资者注意力
    "C-CREDIT-16",   # 金融周期
    "C-LIQ-MARKET",  # 市场流动性
    "C-LIQ-FUND",    # 融资流动性
}

# 高优先级可交易/实体/核心宏观类别（二阶推荐小幅加权）
ACTIONABLE_CATEGORIES: Set[str] = {
    "TECH",
    "COMMOD",
    "FX",
    "BOND",
    "EQUITY",
    "CRYPTO",
    "DERIV",
    "RATE",
    "FISCAL",
    "ASIA",
}

# ---- 中英文节点名与常见财经别名词典 ----
# 格式：alias -> List[(canonical_node_name, weight)]
# 注意：对纯 ASCII 别名自动启用词边界匹配，避免子串误伤（如 MU 不匹配 much）。
# 注意：绝不为未提及的二阶标的建作弊别名（例如绝不将 Nscale 映射到 戴尔/CoreWeave/博通）。
ALIAS_RULES: List[Tuple[Sequence[str], Sequence[Tuple[str, float]], bool]] = [
    # (aliases, targets[(node_name, weight)], case_sensitive_for_short_ascii)
    # --- AI / 半导体 / 云与科技 ---
    (["Oracle", "ORCL", "甲骨文", "OCI"], [("甲骨文", 6.0)], False),
    (["Micron", "MU", "美光", "美光科技"], [("Micron", 6.0), ("HBM与存储芯片", 4.2)], True),
    (["Broadcom", "AVGO", "博通"], [("博通", 6.0), ("定制AI芯片与ASIC", 3.2)], False),
    (["CoreWeave", "CRWV"], [("CoreWeave", 6.5)], False),
    (["NVIDIA", "NVDA", "英伟达", "辉达", "黄仁勋", "Jensen Huang", "Blackwell", "Rubin", "B200", "B300", "GB200", "GB300", "H200", "CUDA"],
     [("NVIDIA", 6.0), ("GPU与AI加速器", 4.2)], False),
    (["AMD", "超威半导体", "苏姿丰", "MI300", "MI350", "MI400"], [("AMD", 6.0), ("GPU与AI加速器", 3.6)], True),
    (["Dell", "DELL", "戴尔", "戴尔科技"], [("戴尔", 6.0)], False),
    (["SoftBank", "软银", "孙正义", "9984.T"], [("软银", 6.0)], False),
    (["Microsoft", "MSFT", "微软", "Azure"], [("Microsoft", 6.0), ("云服务与超大规模云厂商", 3.2)], False),
    (["Amazon", "AMZN", "亚马逊", "AWS"], [("Amazon", 6.0), ("云服务与超大规模云厂商", 3.2)], False),
    (["Alphabet", "Google", "GOOG", "GOOGL", "谷歌"], [("Alphabet", 6.0), ("云服务与超大规模云厂商", 3.0)], False),
    (["Meta", "META", "脸书", "扎克伯格"], [("Meta", 6.0)], True),
    (["Apple", "AAPL", "苹果公司"], [("Apple", 6.0)], False),
    (["Tesla", "TSLA", "特斯拉", "马斯克"], [("Tesla", 6.0)], False),
    (["TSMC", "TSM", "台积电"], [("TSMC", 6.0), ("晶圆制造与先进制程", 3.8)], False),
    (["ASML", "阿斯麦", "光刻机", "EUV"], [("ASML", 6.0), ("半导体设备与材料", 3.8)], False),
    (["SK hynix", "SK海力士", "海力士"], [("SK hynix", 6.0), ("HBM与存储芯片", 4.0)], False),
    (["Samsung", "Samsung Electronics", "三星", "三星电子"], [("Samsung Electronics", 6.0), ("HBM与存储芯片", 3.6)], False),
    (["长鑫", "长鑫存储", "CXMT"], [("长鑫存储", 6.0), ("HBM与存储芯片", 3.8)], False),
    (["HBM", "HBM3E", "HBM4", "DRAM", "NAND", "存储芯片", "内存芯片", "存储涨价"], [("HBM与存储芯片", 5.5)], False),
    (["GPU", "AI加速器", "AI芯片", "算力芯片"], [("GPU与AI加速器", 5.0)], False),
    (["ASIC", "定制芯片", "定制AI芯片", "XPU", "TPU"], [("定制AI芯片与ASIC", 5.2)], True),
    (["CoWoS", "先进封装"], [("先进封装与CoWoS", 5.5)], False),
    (["数据中心", "智算中心", "算力中心", "数据中心施工", "机房建设", "data center", "datacenter", "IDC"],
     [("数据中心", 6.0)], False),
    (["超大规模云", "云厂商", "云巨头", "Hyperscaler", "hyperscalers", "云计算", "云服务"],
     [("云服务与超大规模云厂商", 5.2)], False),
    (["新云", "新兴云", "Neocloud", "neoclouds"], [("CoreWeave", 4.2), ("数据中心", 3.8)], False),
    (["AI算力", "人工智能算力", "算力需求", "算力价格", "算力租赁"], [("人工智能算力", 5.0)], False),
    (["光模块", "交换机", "CPO", "800G", "1.6T"], [("光模块、交换机与网络互联", 5.5)], False),
    (["液冷", "散热"], [("散热与液冷", 5.0)], False),
    (["OpenAI", "ChatGPT", "GPT-5", "GPT-6", "Sam Altman", "奥特曼"], [("OpenAI", 6.0), ("前沿大模型", 3.5)], False),
    (["Anthropic", "Claude"], [("Anthropic", 6.0), ("前沿大模型", 3.5)], False),
    (["大模型", "前沿模型", "基础模型", "LLM"], [("前沿大模型", 4.8)], False),
    (["智谱", "Zhipu", "GLM"], [("智谱", 5.5)], False),
    (["MiniMax"], [("MiniMax", 5.5)], False),
    (["腾讯", "Tencent", "0700.HK"], [("腾讯", 5.5)], False),
    (["阿里", "阿里巴巴", "Alibaba", "BABA", "9988.HK"], [("阿里巴巴", 5.5)], False),
    (["百度", "Baidu", "BIDU"], [("百度", 5.5)], False),
    (["中芯国际", "SMIC", "中芯"], [("中芯国际", 5.8), ("国产算力", 3.5)], False),
    (["寒武纪", "Cambricon"], [("寒武纪", 5.8), ("国产算力", 3.5)], False),
    (["昇腾", "华为昇腾", "Ascend", "国产算力", "国产GPU", "国产芯片"], [("国产算力", 6.0)], False),
    (["费城半导体", "SOX", "半导体指数"], [("费城半导体指数SOX", 5.8)], True),
    (["AI CDS", "AI相关企业CDS", "科技CDS"], [("AI相关企业CDS", 6.0)], False),
    (["后量子", "量子计算", "PQC"], [("后量子加密", 5.8)], False),
    (["网络安全", "Cybersecurity", "NSPM"], [("网络安全", 5.5)], False),
    (["芯片测试", "测试设备", "爱德万", "泰瑞达", "Advantest", "Teradyne"], [("芯片测试", 5.5)], False),
    (["电网", "配电网", "变压器", "燃气轮机", "发电容量", "电力短缺", "缺电"],
     [("电力、电网与发电容量", 5.2), ("智能配电网", 3.5)], False),

    # --- 央行 / 利率 / 宏观 / 财政 / 主权 ---
    (["Fed", "FOMC", "美联储", "联储", "沃什", "Warsh", "Powell", "鲍威尔", "沃勒", "Waller", "库克", "点阵图", "联邦基金利率"],
     [("美联储与FOMC", 6.0), ("政策利率与目标区间", 4.8)], False),
    (["加息", "降息", "利率决议", "政策利率", "联邦基金期货"], [("政策利率与目标区间", 5.2), ("美联储与FOMC", 3.6)], False),
    (["非农", "NFP", "失业率", "初请失业金", "初请", "JOLTS", "ADP", "美国就业", "劳动力市场"],
     [("美国劳动力市场与非农就业", 6.0)], False),
    (["CPI", "PCE", "PPI", "核心CPI", "核心PCE", "通胀", "通货膨胀", "再通胀"], [("通货膨胀", 5.2)], False),
    (["PMI", "ISM", "制造业PMI", "服务业PMI"], [("PMI与景气调查", 5.5)], False),
    (["美债", "10年期美债", "10Y美债", "2Y美债", "30Y美债", "UST", "Treasury", "Treasuries", "美债收益率", "国债收益率"],
     [("美国国债", 5.6), ("收益率曲线", 4.0)], False),
    (["实际利率", "TIPS", "10Y TIPS", "通胀保值国债"], [("实际利率", 5.8), ("美国通胀保值国债TIPS", 4.2)], False),
    (["SOFR", "担保隔夜融资利率"], [("SOFR与担保融资基准", 5.8)], True),
    (["ONRRP", "隔夜逆回购"], [("隔夜逆回购ONRRP", 5.8)], False),
    (["TGA", "财政部一般账户"], [("财政部一般账户TGA", 5.8)], True),
    (["QT", "缩表", "量化紧缩"], [("量化紧缩QT", 5.8), ("银行准备金", 3.5)], True),
    (["QE", "扩表", "量化宽松", "RMP", "准备金管理购债"], [("量化宽松QE", 5.6), ("央行资产负债表", 4.2)], True),
    (["准备金", "银行准备金"], [("银行准备金", 5.2)], False),
    (["债务上限", "政府停摆", "联邦停摆", "临时拨款", "stopgap", "shutdown"], [("债务上限与政府停摆", 6.0)], False),
    (["财政赤字", "预算赤字", "美债发行", "财政部发债"], [("财政赤字与初级赤字", 5.5), ("美国财政部", 3.6)], False),
    (["法国", "France", "OAT", "法债", "法德利差", "法国预算", "法国主权债"],
     [("法国主权债", 6.0), ("主权信用风险与CDS", 4.6)], False),
    (["主权CDS", "主权信用", "主权违约", "主权债危机"], [("主权信用风险与CDS", 5.8)], False),
    (["欧央行", "ECB", "拉加德", "Lagarde", "欧元区"],
     [("欧洲央行与欧元区成员国", 5.8), ("欧元区通胀与工业景气", 3.8)], False),
    (["欧元", "EUR", "EURUSD"], [("欧元与欧元体系", 5.4)], True),
    (["日央行", "日本央行", "BOJ", "植田和男", "Ueda", "YCC"], [("日本银行与YCC", 6.0), ("日元", 4.2)], False),
    (["日元", "JPY", "USDJPY", "日圆"], [("日元", 5.6)], True),
    (["套息交易", "日元套息", "carry trade"], [("套息交易", 5.8)], False),
    (["美元指数", "DXY"], [("美元指数DXY与广义美元指数", 6.0), ("美元", 4.2)], False),
    (["美元", "USD"], [("美元", 4.8), ("美元指数DXY与广义美元指数", 3.2)], True),
    (["人民币", "离岸人民币", "在岸人民币", "CNY", "CNH", "USDCNH", "USDCNY"], [("人民币与离岸人民币", 5.8)], True),
    (["中国央行", "人民银行", "人行", "PBOC", "降准", "LPR", "MLF"], [("中国人民银行", 5.8)], False),
    (["中国CPI", "中国PPI", "中国外贸", "中国出口", "中国通胀"], [("中国物价与外贸基本面", 5.8)], False),
    (["社融", "社会融资规模", "新增信贷"], [("社会融资规模", 5.8)], False),
    (["中国国债", "国开债", "10年国债"], [("中国国债与政策性金融债", 5.5)], False),
    (["CDS", "信用违约互换"], [("信用违约互换CDS", 5.0), ("信用利差", 4.0)], True),
    (["高收益债", "垃圾债", "HYG", "JNK", "高收益利差"], [("高收益债", 5.8), ("信用利差", 4.2)], False),
    (["投资级债", "投资级公司债", "LQD"], [("投资级公司债", 5.5), ("信用利差", 3.8)], False),
    (["信用利差"], [("信用利差", 5.5)], False),
    (["出口管制", "实体清单", "技术限制", "BIS", "制裁"], [("出口管制与技术限制", 5.8)], True),

    # --- 贵金属 / 能源 / 大宗商品 ---
    (["黄金", "金价", "现货黄金", "COMEX金", "COMEX黄金", "伦敦金", "沪金", "XAU", "XAUUSD", "GC=F", "Gold", "央行购金", "央妈购金"],
     [("黄金", 6.2)], False),
    (["GLD", "SPDR黄金"], [("SPDR黄金信托GLD", 5.8), ("黄金", 4.5)], True),
    (["白银", "银价", "COMEX银", "XAG", "SI=F", "贵金属"], [("白银与贵金属", 5.8)], False),
    (["原油", "油价", "布油", "布伦特", "美油", "Brent", "WTI", "CL=F", "BZ=F"], [("原油与Brent/WTI", 6.2)], False),
    (["OPEC", "OPEC+", "欧佩克"], [("OPEC与闲置产能", 5.8), ("原油与Brent/WTI", 4.5)], False),
    (["柴油", "成品油", "裂解价差"], [("柴油", 5.6), ("原油与Brent/WTI", 3.6)], False),
    (["天然气", "LNG", "TTF", "Henry Hub"], [("天然气与LNG", 5.8)], False),
    (["沪铜", "LME铜", "COMEX铜", "铜价", "HG=F", "Copper", "精炼铜", "铜矿", "铜库存"],
     [("铜与工业金属", 6.2)], False),
    (["铜冶炼", "TC/RC", "加工费"], [("铜冶炼加工费", 6.0), ("铜与工业金属", 4.2)], False),
    (["沪铝", "LME铝", "铝价", "氧化铝"], [("铝与电力成本", 5.8)], False),
    (["铁矿石", "钢铁", "螺纹钢"], [("铁矿石与钢铁", 5.5)], False),
    (["煤炭", "焦煤", "动力煤"], [("煤炭与焦煤", 5.5)], False),
    (["铀", "核燃料", "URA", "URNM"], [("铀", 5.5)], True),

    # --- 权益指数 / 资金流 / 加密 ---
    (["标普500", "标普", "S&P 500", "SP500", "SPX", "SPY"], [("标普500与等权指数", 5.8)], False),
    (["纳斯达克100", "纳指100", "纳指", "NDX", "QQQ", "Nasdaq"], [("纳斯达克100指数", 5.8)], False),
    (["A股", "沪深300", "上证指数", "深证成指"], [("A股市场", 5.6)], False),
    (["创业板", "创业板指"], [("创业板指", 5.6), ("A股市场", 3.0)], False),
    (["科创50", "科创板"], [("科创50指数", 5.6), ("A股市场", 3.0)], False),
    (["恒生科技", "恒生指数", "恒指", "HSI", "HSTECH"], [("恒生指数与恒生科技指数", 5.8), ("港股市场", 3.8)], False),
    (["港股", "南向资金", "北向资金", "沪深港通"], [("港股市场", 5.2), ("沪深港通与南北向资金", 4.0)], False),
    (["日经", "日经225", "Nikkei"], [("日经225指数", 5.8)], False),
    (["KOSPI", "韩国股市", "韩股"], [("韩国综合股价指数KOSPI", 5.8)], False),
    (["Nifty", "Nifty 50", "印度股市"], [("印度Nifty 50指数", 5.8)], False),
    (["比特币", "BTC", "Bitcoin", "BTC-USD", "IBIT"], [("比特币", 6.2)], False),
    (["以太坊", "ETH", "Ethereum"], [("以太坊与智能合约平台", 6.0)], True),
    (["稳定币", "USDT", "USDC", "Tether"], [("稳定币", 5.8)], False),
    (["微策略", "MSTR", "财库持币", "企业持币"], [("企业财库持币", 6.0), ("比特币", 4.2)], False),
    (["CTA", "趋势跟随"], [("趋势跟随与CTA", 5.5)], True),
    (["VIX", "隐含波动率", "波动率"], [("隐含波动率与实现波动率", 5.2)], True),
    (["杠杆ETF", "TQQQ", "SOXL"], [("杠杆ETF", 5.5)], False),
    (["房地产", "楼市", "房企", "商品房", "地产债"], [("房地产开发与物业", 5.0), ("房地产融资与住房按揭", 3.8)], False),
]


def _is_ascii_word(s: str) -> bool:
    return all(ord(ch) < 128 for ch in s)


def _compile_alias_pattern(alias: str, case_sensitive_short: bool) -> re.Pattern[str]:
    esc = re.escape(alias)
    if _is_ascii_word(alias):
        # 严格 ASCII 词边界，防止 MU 匹配 much、AI 匹配 said、QT 匹配其他词
        flags = 0 if (case_sensitive_short and len(alias) <= 4 and alias.isupper()) else re.IGNORECASE
        return re.compile(rf"(?<![A-Za-z0-9]){esc}(?![A-Za-z0-9])", flags)
    return re.compile(esc, re.IGNORECASE)


# ---- 时间解析与零泄漏工具 ----
def parse_cutoff_ts(cutoff_ts: str) -> Tuple[datetime.datetime, str]:
    """将截点时间戳解析为 BJT aware datetime 与 YYYY-MM-DD 日期字符串。"""
    s = (cutoff_ts or "").strip()
    if not s:
        dt = datetime.datetime.now(BJT)
        return dt, dt.strftime("%Y-%m-%d")

    # 纯日期 "YYYY-MM-DD" → 当日 23:59:59+08:00
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        dt = datetime.datetime.fromisoformat(f"{s}T23:59:59+08:00")
        return dt, s

    # "YYYY-MM-DD HH:MM BJT" 或 "YYYY-MM-DD HH:MM"
    m_bjt = re.fullmatch(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})(?::(\d{2}))?\s*(?:BJT)?", s)
    if m_bjt:
        sec = m_bjt.group(3) or "00"
        dt = datetime.datetime.fromisoformat(f"{m_bjt.group(1)}T{m_bjt.group(2)}:{sec}+08:00")
        return dt, dt.strftime("%Y-%m-%d")

    # 标准 ISO-8601（支持 Z）
    iso_s = s[:-1] + "+00:00" if s.endswith("Z") else s
    dt = datetime.datetime.fromisoformat(iso_s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=BJT)
    else:
        dt = dt.astimezone(BJT)
    return dt, dt.strftime("%Y-%m-%d")


def _parse_time_str(raw: str) -> Optional[datetime.datetime]:
    """解析记录中的精确时间戳（occurred_at / time_bjt）。"""
    s = (raw or "").strip()
    if not s:
        return None
    m_bjt = re.fullmatch(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})(?::(\d{2}))?\s*(?:BJT)?", s)
    if m_bjt:
        sec = m_bjt.group(3) or "00"
        return datetime.datetime.fromisoformat(f"{m_bjt.group(1)}T{m_bjt.group(2)}:{sec}+08:00")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        # 仅含日期时保守取当日 23:59:58+08:00：
        # 既保证严格早于同日 23:59:59 截点，又杜绝盘中截点（如 14:00）误泄漏同日未知时刻事件
        return datetime.datetime.fromisoformat(f"{s}T23:59:58+08:00")
    try:
        iso_s = s[:-1] + "+00:00" if s.endswith("Z") else s
        dt = datetime.datetime.fromisoformat(iso_s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=BJT)
        else:
            dt = dt.astimezone(BJT)
        return dt
    except ValueError:
        return None


def _parse_record_event_dt(
    record: Dict[str, Any],
    linked_shock: Optional[Dict[str, Any]] = None,
) -> Optional[datetime.datetime]:
    """为 shocks / nodes 条目解析严格事件时刻（用于 `< cutoff_ts` 判断）。"""
    for key in ("occurred_at", "time_bjt"):
        val = record.get(key)
        if isinstance(val, str) and val.strip():
            dt = _parse_time_str(val)
            if dt is not None:
                return dt
    if linked_shock:
        for key in ("occurred_at", "time_bjt"):
            val = linked_shock.get(key)
            if isinstance(val, str) and val.strip():
                dt = _parse_time_str(val)
                if dt is not None:
                    return dt
    for key in ("date", "as_of"):
        val = record.get(key)
        if isinstance(val, str) and val.strip():
            dt = _parse_time_str(val)
            if dt is not None:
                return dt
    if linked_shock:
        val = linked_shock.get("date")
        if isinstance(val, str) and val.strip():
            return _parse_time_str(val)
    return None


def _normalize_date_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, (datetime.date, datetime.datetime)):
        return val.strftime("%Y-%m-%d")
    s = str(val).strip().strip("'\"")
    m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
    return m.group(1) if m else ""


def _as_of_allowed(
    raw_as_of: Any,
    cutoff_dt: Optional[datetime.datetime],
    cutoff_date: str,
) -> bool:
    """严格判定记录的 as_of 是否早于截点（纯日期保守视作当日 23:59:58，杜绝盘中同日泄漏）。"""
    as_of_date = _normalize_date_str(raw_as_of)
    if not as_of_date:
        return False
    if cutoff_date and as_of_date > cutoff_date:
        return False
    if cutoff_dt is not None:
        raw_s = str(raw_as_of).strip().strip("'\"")
        as_of_dt = _parse_time_str(raw_s)
        if as_of_dt is not None and not (as_of_dt < cutoff_dt):
            return False
    return True


def _infer_heading_date(heading: str, node_evidence_as_of: str) -> str:
    """从慢层 Markdown 标题中推断其最早生效日期，避免事后修订段落回流泄漏。"""
    h = heading.strip()
    # 1. 显式 YYYY-MM-DD（如 近期现实检验与条件修订（2026-12-11））
    m_iso = re.search(r"(\d{4}-\d{2}-\d{2})", h)
    if m_iso:
        return m_iso.group(1)
    # 2. 显式 YYYY年M月D日
    m_ymd = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", h)
    if m_ymd:
        return f"{int(m_ymd.group(1)):04d}-{int(m_ymd.group(2)):02d}-{int(m_ymd.group(3)):02d}"
    # 3. 2026年12月范式修订 / 结构锚点 / 实证切片 / 近期现实演进
    m_ym = re.search(r"(\d{4})年(?:\d{1,2}[—\-–至])?(\d{1,2})月", h)
    if m_ym:
        y, mo = int(m_ym.group(1)), int(m_ym.group(2))
        if y == 2026 and mo == 12:
            if node_evidence_as_of.startswith("2026-12-"):
                return node_evidence_as_of
            return "2026-12-12"
        # 其他历史月份取当月末（或节点 evidence_as_of 较早者）
        last_day = 28 if mo == 2 else (30 if mo in (4, 6, 9, 11) else 31)
        d = f"{y:04d}-{mo:02d}-{last_day:02d}"
        if node_evidence_as_of and d > node_evidence_as_of and "修订" not in h:
            return node_evidence_as_of
        return d
    # 4. 无日期但明确标注修订/实证切片的标题
    if any(k in h for k in ("范式修订", "条件修订", "实证切片", "结构锚点")):
        return node_evidence_as_of or "2026-12-12"
    return ""


def _clean_md_text(text: str) -> str:
    """清理 Markdown 链接、引用锚点与多余空白，保留纯高密度文本。"""
    # 去掉内部文献/事件引用如 [S-C-TECH-04-01](#S-C-TECH-04-01) 或 [来源](../40_sources/...)
    t = re.sub(r"\[[^\]]+\]\(\.\./(?:30_events|40_sources)/[^)]+\)", "", text)
    t = re.sub(r"\[S-[A-Za-z0-9\-_]+\]\(#[^)]+\)", "", t)
    # 普通链接 [显示名](url) -> 显示名
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    # 去掉 HTML 锚点与引用前缀
    t = re.sub(r"<a\s+[^>]*>.*?</a>", "", t)
    t = re.sub(r"(?m)^>\s*.*$", "", t)
    # 列表项前缀 "- " / "* " / "1. " 规整为分号衔接
    t = re.sub(r"(?m)^\s*[-*]\s+", "；", t)
    t = re.sub(r"(?m)^\s*\d+\.\s+", "；", t)
    # 去掉粗体/行内代码星号
    t = t.replace("**", "").replace("`", "")
    # 合并空白
    t = re.sub(r"\s+", " ", t).strip()
    t = t.lstrip("；; ")
    # 清理残余空括号或连续标点
    t = re.sub(r"（\s*）|\(\s*\)", "", t)
    t = re.sub(r"[。；]\s*[。；]+", "。", t)
    return t.strip()


def _trim_sentence(text: str, max_len: int) -> str:
    """按句末边界优雅截断文本，尽量避免半截括号，保证 len <= max_len。"""
    t = text.strip()
    if len(t) <= max_len:
        return t
    if max_len <= 4:
        return t[:max_len]
    cut = t[: max_len - 1]
    res = ""
    for sep in ("。", "；", "！", "？", "\n", "，", " "):
        idx = cut.rfind(sep)
        if idx >= int(max_len * 0.55):
            cand = cut[: idx + (1 if sep in ("。", "；", "！", "？") else 0)].rstrip()
            # 避免在未闭合括号内部截断
            if cand.count("（") > cand.count("）"):
                lp = cand.rfind("（")
                if lp >= int(max_len * 0.45):
                    cand = cand[:lp].rstrip("，、 ")
            if cand.count("(") > cand.count(")"):
                lp = cand.rfind("(")
                if lp >= int(max_len * 0.45):
                    cand = cand[:lp].rstrip(", ")
            res = cand
            break
    if not res:
        res = cut.rstrip() + "…"
    return res[:max_len]


@dataclass
class MarkdownSection:
    heading: str
    level: int
    section_date: str  # "" 表示无日期结构段，否则 "YYYY-MM-DD"
    text: str


@dataclass
class SlowNode:
    id: str
    kind: str  # "concept" | "mechanism"
    name: str
    file_stem: str
    path: pathlib.Path
    rel_path: str
    category: str = ""
    priority: str = ""
    scope: str = ""
    evidence_as_of: str = ""
    updated: str = ""
    parent_ids: List[str] = field(default_factory=list)
    child_ids: List[str] = field(default_factory=list)
    explicit_node_ids: List[str] = field(default_factory=list)       # 机制 frontmatter node_ids
    related_mechanism_ids: List[str] = field(default_factory=list)   # 机制 frontmatter related_mechanism_ids
    body_links: List[Tuple[str, str]] = field(default_factory=list)  # [(target_id, section_date)]
    sections: List[MarkdownSection] = field(default_factory=list)
    raw_text: str = ""

    def is_available_at(self, cutoff_date: str) -> bool:
        if self.evidence_as_of and cutoff_date and self.evidence_as_of > cutoff_date:
            return False
        return True

    def get_summary(self, cutoff_date: str, max_len: int = 240) -> str:
        """提取截点前合法的结构化定义与核心传导逻辑摘要。"""
        def_chunks: List[str] = []
        logic_chunks: List[str] = []
        fallback_chunks: List[str] = []

        for sec in self.sections:
            if sec.section_date and cutoff_date and sec.section_date > cutoff_date:
                continue
            h = sec.heading
            if any(skip in h for skip in ("来源与覆盖", "来源与待补", "来源与具体缺口", "关联节点", "与其他关系")):
                continue
            cleaned = _clean_md_text(sec.text)
            if not cleaned:
                continue
            if any(k in h for k in ("概念定义", "机制定义", "对象定义")):
                def_chunks.append(cleaned)
            elif any(k in h for k in ("核心传导", "核心逻辑", "生效边界", "传导与观察")):
                # 跳过“关联节点／节点组”与“时间段”元数据行，直接提取实质传导逻辑
                filtered_lines = [
                    ln for ln in sec.text.splitlines()
                    if not re.match(r"^\s*\*\*(?:关联节点|时间段|覆盖范围)", ln)
                ]
                sec_body = _clean_md_text("\n".join(filtered_lines))
                sec_body = re.sub(r"详细逻辑[：:]\s*", "", sec_body)
                if not sec_body:
                    continue
                prefix = f"{h}：" if h.startswith("核心逻辑") else ""
                logic_chunks.append(prefix + sec_body)
            elif not sec.section_date:
                fallback_chunks.append(cleaned)

        parts: List[str] = []
        if def_chunks:
            parts.append(_trim_sentence(def_chunks[0], int(max_len * 0.52)))
        if logic_chunks:
            remain = max_len - sum(len(p) for p in parts) - (2 if parts else 0)
            if remain > 35:
                parts.append(_trim_sentence(" ".join(logic_chunks), remain))
        elif not parts and fallback_chunks:
            parts.append(_trim_sentence(fallback_chunks[0], max_len))
        elif len(parts) == 1 and fallback_chunks:
            remain = max_len - len(parts[0]) - 2
            if remain > 40:
                parts.append(_trim_sentence(fallback_chunks[0], remain))

        joined = " ".join(p for p in parts if p)
        if not joined and self.scope:
            joined = self.scope
        return _trim_sentence(joined, max_len)

    def render_sanitized_markdown(self, cutoff_date: str) -> Tuple[str, bool]:
        """返回严格截断至 cutoff_date 的慢层 Markdown 全文与是否发生脱敏删减。

        - 若文件不含任何晚于 cutoff_date 的修订段落且 frontmatter.updated <= cutoff_date，
          原样返回全文与 was_modified=False；
        - 否则剔除所有 section_date > cutoff_date 的事后修订节，并把 frontmatter 中晚于
          cutoff_date 的 updated 字段回拨/钳制至 cutoff_date，杜绝事后范式修订泄漏。
        """
        raw = self.raw_text
        if not raw:
            try:
                raw = self.path.read_text(encoding="utf-8")
            except OSError:
                return "", False

        if not cutoff_date:
            return raw, False

        has_future_sec = any(
            sec.section_date and sec.section_date > cutoff_date for sec in self.sections
        )
        has_future_updated = bool(self.updated and self.updated > cutoff_date)
        if not has_future_sec and not has_future_updated:
            return raw, False

        fm_re = re.compile(r"^---\s*\n(.*?)\n---\s*\n?", re.S)
        heading_re = re.compile(r"^(#{2,3})\s+(.+?)\s*$")
        m = fm_re.match(raw)
        fm_block = ""
        body = raw
        if m:
            fm_lines = []
            for ln in m.group(1).splitlines():
                if has_future_updated and re.match(r"^\s*updated\s*:", ln):
                    fm_lines.append(f"updated: '{cutoff_date}'")
                else:
                    fm_lines.append(ln)
            fm_block = "---\n" + "\n".join(fm_lines) + "\n---\n\n"
            body = raw[m.end() :]

        out_lines: List[str] = []
        skipping = False
        skip_level = 99
        for line in body.splitlines():
            hm = heading_re.match(line)
            if hm:
                lvl = len(hm.group(1))
                hd = hm.group(2).strip()
                sec_date = _infer_heading_date(hd, self.evidence_as_of)
                if sec_date and sec_date > cutoff_date:
                    skipping = True
                    skip_level = lvl
                    continue
                if skipping and lvl <= skip_level:
                    skipping = False
                    skip_level = 99
            if not skipping:
                out_lines.append(line)

        cleaned = fm_block + "\n".join(out_lines).strip() + "\n"
        return cleaned, True

    def get_markdown_body(self, cutoff_date: str = "", max_chars: int = 4000) -> str:
        """提取适合 Agent/工具阅读的慢层 Markdown 正文摘要（严格按 cutoff_date 过滤）。"""
        blocks: List[str] = [f"# {self.name}（{self.id}｜{'概念' if self.kind == 'concept' else '机制'}）"]
        if self.scope:
            blocks.append(f"> 范围：{self.scope}")

        skipped_tail: List[str] = []
        for sec in self.sections:
            if cutoff_date and sec.section_date and sec.section_date > cutoff_date:
                continue
            h = sec.heading.strip()
            # 跳过纯外部文献索引与缺口说明，将高价值字符留给定义、核心传导逻辑与生效边界
            if any(k in h for k in ("来源与覆盖", "来源与待补", "来源与具体缺口")) or h in ("来源",):
                continue
            # 清理 30_events / 40_sources 断链，保留 10_concepts / 20_mechanisms 结构语义
            text = re.sub(r"\[([^\]]+)\]\(\.\./(?:30_events|40_sources)/[^)]+\)", r"\1", sec.text)
            text = re.sub(r"\[S-[A-Za-z0-9\-_]+\]\(#[^)]+\)", "", text)
            text = re.sub(r"<a\s+[^>]*>.*?</a>", "", text)
            text = re.sub(r"\n{3,}", "\n\n", text).strip()
            if not text:
                continue
            prefix = "#" * min(3, max(2, sec.level))
            chunk = f"{prefix} {h}\n{text}" if h else text
            if any(k in h for k in ("后续研究", "对象连接", "关系入口")):
                skipped_tail.append(chunk)
            else:
                blocks.append(chunk)

        blocks.extend(skipped_tail)
        joined = "\n\n".join(blocks).strip()
        if len(joined) > max_chars:
            joined = _truncate_block(joined, max_chars)
        return joined


class FastLayerStore:
    """内存预加载 + 增量刷新 graph/50_recent JSONL，实现毫秒级零盘 IO 查询与 24/7 热更新。"""

    def __init__(self, recent_root: pathlib.Path, auto_reload_ttl_sec: float = 5.0) -> None:
        self.recent_root = recent_root
        self.auto_reload_ttl_sec = auto_reload_ttl_sec
        self._lock = threading.Lock()
        self._loaded = False
        self._last_check_ts = 0.0
        self._file_sigs: Dict[pathlib.Path, Tuple[int, int]] = {}
        self._shocks_map: Dict[str, Dict[str, Any]] = {}
        self._nodes_rows: Dict[str, List[Dict[str, Any]]] = {}
        self._claims_rows: Dict[str, List[Dict[str, Any]]] = {}
        self._exps_rows: Dict[str, List[Dict[str, Any]]] = {}
        self.reload(force=True)

    @staticmethod
    def _parse_jsonl_file(path: pathlib.Path) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            return rows
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return rows

    def _scan_dir_entries(self, subdir: str) -> List[Tuple[str, pathlib.Path, Tuple[int, int]]]:
        dpath = self.recent_root / subdir
        entries: List[Tuple[str, pathlib.Path, Tuple[int, int]]] = []
        try:
            with os.scandir(dpath) as it:
                for ent in it:
                    if not ent.name.endswith(".jsonl") or not ent.is_file():
                        continue
                    st = ent.stat()
                    entries.append((ent.name[:-6], pathlib.Path(ent.path), (st.st_mtime_ns, st.st_size)))
        except OSError:
            pass
        return entries

    def reload(self, force: bool = False) -> None:
        """并发扫描并仅重读新增/变更的 JSONL 文件。"""
        now = time.monotonic()
        if not force and self._loaded and (now - self._last_check_ts) < self.auto_reload_ttl_sec:
            return
        with self._lock:
            now = time.monotonic()
            if not force and self._loaded and (now - self._last_check_ts) < self.auto_reload_ttl_sec:
                return
            self._last_check_ts = now

            to_read: List[Tuple[str, str, pathlib.Path, Tuple[int, int]]] = []
            active_paths: Set[pathlib.Path] = set()

            # 1) shocks.jsonl
            shocks_path = self.recent_root / "shocks.jsonl"
            try:
                st = shocks_path.stat()
                sig = (st.st_mtime_ns, st.st_size)
                active_paths.add(shocks_path)
                if force or self._file_sigs.get(shocks_path) != sig:
                    to_read.append(("shocks", "", shocks_path, sig))
            except OSError:
                self._shocks_map = {}

            # 2) nodes / claims / expectations 目录
            present_stems: Dict[str, Set[str]] = {"nodes": set(), "claims": set(), "expectations": set()}
            for sub in ("nodes", "claims", "expectations"):
                for stem, fpath, sig in self._scan_dir_entries(sub):
                    present_stems[sub].add(stem)
                    active_paths.add(fpath)
                    if force or self._file_sigs.get(fpath) != sig:
                        to_read.append((sub, stem, fpath, sig))

            # 清理已删除文件
            for sub, store_dict in (
                ("nodes", self._nodes_rows),
                ("claims", self._claims_rows),
                ("expectations", self._exps_rows),
            ):
                for dead in set(store_dict.keys()) - present_stems[sub]:
                    store_dict.pop(dead, None)

            if to_read:
                if len(to_read) >= 4:
                    with ThreadPoolExecutor(max_workers=min(16, len(to_read))) as ex:
                        parsed_list = list(ex.map(lambda item: self._parse_jsonl_file(item[2]), to_read))
                else:
                    parsed_list = [self._parse_jsonl_file(item[2]) for item in to_read]

                for (sub, stem, fpath, sig), rows in zip(to_read, parsed_list):
                    self._file_sigs[fpath] = sig
                    if sub == "shocks":
                        self._shocks_map = {r["shock_id"]: r for r in rows if r.get("shock_id")}
                    elif sub == "nodes":
                        self._nodes_rows[stem] = rows
                    elif sub == "claims":
                        self._claims_rows[stem] = rows
                    elif sub == "expectations":
                        self._exps_rows[stem] = rows

            self._loaded = True

    def maybe_refresh(self) -> None:
        if (time.monotonic() - self._last_check_ts) >= self.auto_reload_ttl_sec:
            self.reload(force=False)

    def get_shocks_map(self) -> Dict[str, Dict[str, Any]]:
        return self._shocks_map

    def iter_stems_with_fast_data(self) -> Set[str]:
        """返回在 expectations / claims / nodes 任一目录有记录的全部节点 file_stem。"""
        return (
            set(self._exps_rows.keys())
            | set(self._claims_rows.keys())
            | set(self._nodes_rows.keys())
        )

    def get_shocks_before(self, cutoff_dt: datetime.datetime) -> List[Dict[str, Any]]:
        """返回所有严格 `< cutoff_dt` 的客观冲击记录（按时间升序）。"""
        items: List[Tuple[datetime.datetime, str, Dict[str, Any]]] = []
        for sid, rec in self._shocks_map.items():
            dt = _parse_record_event_dt(rec)
            if dt is not None and dt < cutoff_dt:
                items.append((dt, sid, rec))
        items.sort(key=lambda x: (x[0], x[1]))
        return [rec for _, _, rec in items]

    def get_filtered_raw_node_events(
        self,
        file_stem: str,
        cutoff_dt: datetime.datetime,
        cutoff_date: str,
    ) -> List[Dict[str, Any]]:
        """返回严格 `< cutoff_dt` 且已脱敏 post-cutoff `after` 字段的原始节点事件行。"""
        rows = self._nodes_rows.get(file_stem)
        if not rows:
            return []
        smap = self._shocks_map
        out: List[Dict[str, Any]] = []
        for rec in rows:
            shock = smap.get(rec.get("shock_id", "")) if rec.get("shock_id") else None
            ev_dt = _parse_record_event_dt(rec, shock)
            if ev_dt is None or not (ev_dt < cutoff_dt):
                continue
            item = dict(rec)
            after = item.get("after")
            if isinstance(after, dict):
                after_asof = _normalize_date_str(after.get("as_of"))
                if after_asof and cutoff_date and after_asof > cutoff_date:
                    item.pop("after", None)
                    item.pop("after_label", None)
            out.append(item)
        return out

    def get_filtered_raw_claims(
        self,
        file_stem: str,
        cutoff_dt: datetime.datetime,
        cutoff_date: str,
    ) -> List[Dict[str, Any]]:
        """返回严格满足截点条件的原始 claims 行（保留历史演进顺序，无未来泄漏）。"""
        rows = self._claims_rows.get(file_stem)
        if not rows:
            return []
        smap = self._shocks_map
        out: List[Dict[str, Any]] = []
        for rec in rows:
            if not _as_of_allowed(rec.get("as_of"), cutoff_dt, cutoff_date):
                continue
            opened = _normalize_date_str(rec.get("opened_date"))
            if opened and cutoff_date and opened > cutoff_date:
                continue
            lsid = rec.get("latest_shock_id") or ""
            if lsid and lsid in smap:
                sh_dt = _parse_record_event_dt(smap[lsid])
                if sh_dt is not None and not (sh_dt < cutoff_dt):
                    continue
            out.append(dict(rec))
        return out

    def get_filtered_raw_expectations(
        self,
        file_stem: str,
        cutoff_date: str,
        cutoff_dt: Optional[datetime.datetime] = None,
    ) -> List[Dict[str, Any]]:
        """返回严格满足截点条件的原始 expectations 行（含历史版本以便追溯，无未来泄漏）。"""
        rows = self._exps_rows.get(file_stem)
        if not rows:
            return []
        smap = self._shocks_map
        out: List[Dict[str, Any]] = []
        for rec in rows:
            if not _as_of_allowed(rec.get("as_of"), cutoff_dt, cutoff_date):
                continue
            src_date = _normalize_date_str(rec.get("source_date"))
            if src_date and cutoff_date and src_date > cutoff_date:
                continue
            art_id = ((rec.get("source") or {}).get("article_id") or "").strip()
            if cutoff_dt is not None and art_id and art_id in smap:
                sh_dt = _parse_record_event_dt(smap[art_id])
                if sh_dt is not None and not (sh_dt < cutoff_dt):
                    continue
            out.append(dict(rec))
        return out

    def get_node_events(
        self,
        file_stem: str,
        cutoff_dt: datetime.datetime,
        cutoff_date: str,
    ) -> List[Tuple[datetime.datetime, Dict[str, Any], Optional[Dict[str, Any]]]]:
        """严格返回 `< cutoff_ts` 的节点预期变化记录，按时间倒序排列。"""
        rows = self._nodes_rows.get(file_stem)
        if not rows:
            return []
        smap = self._shocks_map
        valid: List[Tuple[datetime.datetime, int, Dict[str, Any], Optional[Dict[str, Any]]]] = []
        for idx, rec in enumerate(rows):
            shock = smap.get(rec.get("shock_id", "")) if rec.get("shock_id") else None
            ev_dt = _parse_record_event_dt(rec, shock)
            if ev_dt is None:
                continue
            if ev_dt < cutoff_dt:
                # 若 linked shock 自身晚于截点，不挂载该 shock
                if shock is not None:
                    sh_dt = _parse_record_event_dt(shock)
                    if sh_dt is not None and not (sh_dt < cutoff_dt):
                        shock = None
                valid.append((ev_dt, idx, rec, shock))
        valid.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [(ev_dt, rec, shock) for ev_dt, _, rec, shock in valid]

    def get_claims(
        self,
        file_stem: str,
        cutoff_dt: datetime.datetime,
        cutoff_date: str,
    ) -> List[Dict[str, Any]]:
        """严格返回 `as_of < cutoff_ts` 且关联 shock `< cutoff_ts` 的最新主线。"""
        rows = self._claims_rows.get(file_stem)
        if not rows:
            return []
        smap = self._shocks_map
        latest_by_id: Dict[str, Tuple[str, int, Dict[str, Any]]] = {}
        for idx, rec in enumerate(rows):
            if not _as_of_allowed(rec.get("as_of"), cutoff_dt, cutoff_date):
                continue
            as_of = _normalize_date_str(rec.get("as_of"))
            opened = _normalize_date_str(rec.get("opened_date"))
            if opened and opened > cutoff_date:
                continue
            lsid = rec.get("latest_shock_id") or ""
            if lsid and lsid in smap:
                sh_dt = _parse_record_event_dt(smap[lsid])
                if sh_dt is not None and not (sh_dt < cutoff_dt):
                    continue
            cid = rec.get("claim_id") or f"claim-{idx}"
            prev = latest_by_id.get(cid)
            if prev is None or (as_of, idx) >= (prev[0], prev[1]):
                latest_by_id[cid] = (as_of, idx, rec)

        claims = [item[2] for item in latest_by_id.values()]
        claims.sort(
            key=lambda c: (
                CLAIM_STATUS_RANK.get(c.get("status", ""), 9),
                -_date_sort_int(_normalize_date_str(c.get("as_of"))),
            )
        )
        return claims

    def get_expectations(
        self,
        file_stem: str,
        cutoff_date: str,
        cutoff_dt: Optional[datetime.datetime] = None,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """严格按 `as_of < cutoff_ts` 与 `source_date <= cutoff_date` 读取非日历预期。

        对同一 exp_id 只取截点内最新版本，并返回：
        - active_exps：status == "活跃" 的最新预期（并挂接 `_superseded_prior` 旧值警示信息）
        - expired_exps：最新版本 status != "活跃"（如 "历史失效"/"已上修"/"已失效"）的旧预期警示
        """
        rows = self._exps_rows.get(file_stem)
        if not rows:
            return [], []

        smap = self._shocks_map
        grouped: Dict[str, List[Tuple[str, str, int, Dict[str, Any]]]] = {}
        for idx, rec in enumerate(rows):
            if not _as_of_allowed(rec.get("as_of"), cutoff_dt, cutoff_date):
                continue
            as_of = _normalize_date_str(rec.get("as_of"))
            src_date = _normalize_date_str(rec.get("source_date"))
            if src_date and src_date > cutoff_date:
                continue
            art_id = ((rec.get("source") or {}).get("article_id") or "").strip()
            if cutoff_dt is not None and art_id and art_id in smap:
                sh_dt = _parse_record_event_dt(smap[art_id])
                if sh_dt is not None and not (sh_dt < cutoff_dt):
                    continue
            eid = rec.get("exp_id") or f"exp-{idx}"
            grouped.setdefault(eid, []).append((as_of, src_date, idx, rec))

        active_exps: List[Dict[str, Any]] = []
        expired_exps: List[Dict[str, Any]] = []

        for eid, versions in grouped.items():
            versions.sort(key=lambda x: (x[0], x[1], x[2]))
            latest = dict(versions[-1][3])
            priors = [v[3] for v in versions[:-1]]
            if priors:
                latest["_superseded_prior"] = priors[-1]
            if latest.get("status") == "活跃":
                active_exps.append(latest)
            else:
                expired_exps.append(latest)

        active_exps.sort(
            key=lambda e: (
                EXP_TYPE_RANK.get(e.get("type", ""), 9),
                -_date_sort_int(_normalize_date_str(e.get("source_date") or e.get("as_of"))),
            )
        )
        expired_exps.sort(
            key=lambda e: -_date_sort_int(_normalize_date_str(e.get("as_of") or e.get("source_date")))
        )
        return active_exps, expired_exps

    def has_fast_signal(self, file_stem: str, cutoff_dt: datetime.datetime, cutoff_date: str) -> Tuple[bool, bool, bool]:
        """纯内存判断某节点在截点前是否拥有 (expectations, claims, node_events)。"""
        act_e, _ = self.get_expectations(file_stem, cutoff_date, cutoff_dt=cutoff_dt)
        claims = self.get_claims(file_stem, cutoff_dt, cutoff_date)
        events = self.get_node_events(file_stem, cutoff_dt, cutoff_date)
        return (bool(act_e), bool(claims), bool(events))


def _date_sort_int(date_str: str) -> int:
    if not date_str:
        return 0
    try:
        return int(date_str.replace("-", ""))
    except ValueError:
        return 0


class GraphContextCompiler:
    """双层金融知识图谱上下文编译器（内存慢层索引 + 按需 mtime 缓存快层）。"""

    def __init__(
        self,
        graph_root: pathlib.Path = DEFAULT_GRAPH_ROOT,
        recent_root: Optional[pathlib.Path] = None,
    ) -> None:
        self.graph_root = pathlib.Path(graph_root).resolve()
        self.recent_root = (
            pathlib.Path(recent_root).resolve()
            if recent_root is not None
            else (self.graph_root / "50_recent")
        )
        self.nodes: Dict[str, SlowNode] = {}
        self.name_to_id: Dict[str, str] = {}
        self.stem_to_id: Dict[str, str] = {}
        self.concept_ids: Set[str] = set()
        self.mechanism_ids: Set[str] = set()

        # 结构化邻接索引（全部附带边权重类型与最早生效日期）
        # concept_id -> list[(mech_id, edge_kind, section_date)]
        self.concept_to_mechs: Dict[str, List[Tuple[str, str, str]]] = {}
        # mech_id -> list[(concept_id, edge_kind, section_date)]
        self.mech_to_concepts: Dict[str, List[Tuple[str, str, str]]] = {}
        # mech_id -> list[(mech_id, edge_kind, section_date)]
        self.mech_to_mechs: Dict[str, List[Tuple[str, str, str]]] = {}
        # concept_id -> list[(concept_id, edge_kind, section_date)]
        self.concept_to_concepts: Dict[str, List[Tuple[str, str, str]]] = {}

        # 编译好的别名与标准名匹配规则
        self._compiled_aliases: List[Tuple[re.Pattern[str], List[Tuple[str, float]]]] = []
        self._compiled_canonical: List[Tuple[re.Pattern[str], str, float]] = []

        self._default_fast_store = FastLayerStore(self.recent_root)
        self._extra_fast_stores: Dict[pathlib.Path, FastLayerStore] = {}
        self._store_lock = threading.Lock()

        self._load_slow_graph()
        self._build_matchers()

    # ---- 慢层加载 ----
    def _load_slow_graph(self) -> None:
        catalog_path = self.graph_root / "00_start" / "catalog_index.json"
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))

        # Step 1: 从 catalog_index.json 注册全部 213 概念 + 92 机制（避免 305 次 .resolve() 系统调用）
        for grp_key, kind in (("concepts", "concept"), ("mechanisms", "mechanism")):
            for grp in catalog.get(grp_key, []):
                cat_code = grp.get("code", "")
                for item in grp.get("items", []):
                    nid = item["id"]
                    rel_clean = item["path"].lstrip("./")
                    if item["path"].startswith("../"):
                        rel_clean = item["path"][3:]
                    md_path = self.graph_root / rel_clean
                    rel_path = f"graph/{rel_clean}"
                    node = SlowNode(
                        id=nid,
                        kind=kind,
                        name=item["name"],
                        file_stem=md_path.stem,
                        path=md_path,
                        rel_path=rel_path,
                        category=cat_code,
                        priority=item.get("priority", ""),
                        scope=item.get("scope", ""),
                        parent_ids=list(item.get("parent_ids", []) or []),
                        explicit_node_ids=list(item.get("node_ids", []) or []),
                        related_mechanism_ids=list(item.get("related_mechanism_ids", []) or []),
                    )
                    self.nodes[nid] = node
                    self.name_to_id[node.name] = nid
                    self.stem_to_id[node.file_stem] = nid
                    if kind == "concept":
                        self.concept_ids.add(nid)
                    else:
                        self.mechanism_ids.add(nid)

        # Step 2: 并发读取全部 305 个 Markdown 并解析 frontmatter、分节与内部相对链接
        fm_re = re.compile(r"^---\s*\n(.*?)\n---\s*\n?", re.S)
        link_re = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
        heading_re = re.compile(r"^(#{2,3})\s+(.+?)\s*$")

        node_list = list(self.nodes.values())

        def _read_md(n: SlowNode) -> Optional[str]:
            try:
                return n.path.read_text(encoding="utf-8")
            except OSError:
                return None

        with ThreadPoolExecutor(max_workers=16) as ex:
            raw_texts = list(ex.map(_read_md, node_list))

        for node, raw in zip(node_list, raw_texts):
            if raw is None:
                continue
            node.raw_text = raw
            nid = node.id
            m = fm_re.match(raw)
            body = raw
            if m:
                body = raw[m.end() :]
                fm = yaml.load(m.group(1), Loader=_YAML_LOADER) or {}
                if isinstance(fm, dict):
                    node.evidence_as_of = _normalize_date_str(fm.get("evidence_as_of"))
                    node.updated = _normalize_date_str(fm.get("updated"))
                    # 合并 parent_ids / parent_mechanism_ids / parent
                    for k in ("parent_ids", "parent_mechanism_ids"):
                        vals = fm.get(k) or []
                        if isinstance(vals, str):
                            vals = [vals]
                        for pid in vals:
                            if pid in self.nodes and pid not in node.parent_ids:
                                node.parent_ids.append(pid)
                    parent_name = fm.get("parent")
                    if isinstance(parent_name, str) and parent_name.strip():
                        pid = self.name_to_id.get(parent_name.strip()) or self.stem_to_id.get(parent_name.strip())
                        if pid and pid not in node.parent_ids:
                            node.parent_ids.append(pid)
                    # 合并 node_ids（含 logic_groups）
                    for cid in (fm.get("node_ids") or []):
                        if cid in self.nodes and cid not in node.explicit_node_ids:
                            node.explicit_node_ids.append(cid)
                    for rmid in (fm.get("related_mechanism_ids") or []):
                        if rmid in self.nodes and rmid not in node.related_mechanism_ids:
                            node.related_mechanism_ids.append(rmid)
                    for lg in (fm.get("logic_groups") or []):
                        if not isinstance(lg, dict):
                            continue
                        for cid in (lg.get("node_ids") or []):
                            if cid in self.nodes and cid not in node.explicit_node_ids:
                                node.explicit_node_ids.append(cid)
                        for rmid in (lg.get("related_mechanism_ids") or []):
                            if rmid in self.nodes and rmid not in node.related_mechanism_ids:
                                node.related_mechanism_ids.append(rmid)

            # 解析正文分节（同时记录每条正文相对链接所在节的日期，杜绝事后修订链接回流）
            cur_heading = ""
            cur_level = 2
            cur_date = ""
            cur_lines: List[str] = []

            def _flush_section() -> None:
                nonlocal cur_lines
                if cur_heading or cur_lines:
                    sec_text = "\n".join(cur_lines).strip()
                    if sec_text:
                        node.sections.append(
                            MarkdownSection(
                                heading=cur_heading,
                                level=cur_level,
                                section_date=cur_date,
                                text=sec_text,
                            )
                        )
                        for _, target in link_re.findall(sec_text):
                            tid = self._resolve_md_link(target)
                            if tid and tid != nid:
                                node.body_links.append((tid, cur_date))
                cur_lines = []

            for line in body.splitlines():
                hm = heading_re.match(line)
                if hm:
                    _flush_section()
                    cur_level = len(hm.group(1))
                    cur_heading = hm.group(2).strip()
                    cur_date = _infer_heading_date(cur_heading, node.evidence_as_of)
                elif line.startswith("# "):
                    continue
                else:
                    cur_lines.append(line)
            _flush_section()

        # Step 3: 构建双向结构邻接图
        for nid in self.nodes:
            self.concept_to_mechs[nid] = []
            self.mech_to_concepts[nid] = []
            self.mech_to_mechs[nid] = []
            self.concept_to_concepts[nid] = []

        # 记录无重复的高优先级边
        def _add_edge(
            adj: Dict[str, List[Tuple[str, str, str]]],
            src: str,
            dst: str,
            edge_kind: str,
            sec_date: str = "",
        ) -> None:
            if src == dst or src not in self.nodes or dst not in self.nodes:
                return
            adj[src].append((dst, edge_kind, sec_date))

        for nid, node in self.nodes.items():
            # 1) 父子边
            for pid in node.parent_ids:
                if pid not in self.nodes:
                    continue
                parent = self.nodes[pid]
                if nid not in parent.child_ids:
                    parent.child_ids.append(nid)
                if node.kind == "concept" and parent.kind == "concept":
                    _add_edge(self.concept_to_concepts, nid, pid, "parent")
                    _add_edge(self.concept_to_concepts, pid, nid, "child")
                elif node.kind == "mechanism" and parent.kind == "mechanism":
                    _add_edge(self.mech_to_mechs, nid, pid, "parent_mech")
                    _add_edge(self.mech_to_mechs, pid, nid, "child_mech")

            # 2) 机制显式 node_ids 与 related_mechanism_ids
            if node.kind == "mechanism":
                for cid in node.explicit_node_ids:
                    if cid in self.concept_ids:
                        _add_edge(self.mech_to_concepts, nid, cid, "explicit_node")
                        _add_edge(self.concept_to_mechs, cid, nid, "explicit_node")
                for rmid in node.related_mechanism_ids:
                    if rmid in self.mechanism_ids:
                        _add_edge(self.mech_to_mechs, nid, rmid, "related_mech")
                        _add_edge(self.mech_to_mechs, rmid, nid, "related_mech")

            # 3) 正文相对链接（携带 section_date 防泄漏）
            seen_links: Dict[str, str] = {}
            for tid, sec_date in node.body_links:
                # 若同一目标在无日期结构段与有日期修订段都出现，取最早的（"" 优先）
                prev_d = seen_links.get(tid)
                if prev_d is None or (prev_d != "" and (sec_date == "" or sec_date < prev_d)):
                    seen_links[tid] = sec_date

            for tid, sec_date in seen_links.items():
                target = self.nodes[tid]
                if node.kind == "concept" and target.kind == "mechanism":
                    _add_edge(self.concept_to_mechs, nid, tid, "body_link", sec_date)
                    _add_edge(self.mech_to_concepts, tid, nid, "body_link", sec_date)
                elif node.kind == "mechanism" and target.kind == "concept":
                    _add_edge(self.mech_to_concepts, nid, tid, "body_link", sec_date)
                    _add_edge(self.concept_to_mechs, tid, nid, "body_link", sec_date)
                elif node.kind == "mechanism" and target.kind == "mechanism":
                    _add_edge(self.mech_to_mechs, nid, tid, "body_link", sec_date)
                    _add_edge(self.mech_to_mechs, tid, nid, "body_link", sec_date)
                elif node.kind == "concept" and target.kind == "concept":
                    _add_edge(self.concept_to_concepts, nid, tid, "body_link", sec_date)
                    _add_edge(self.concept_to_concepts, tid, nid, "body_link", sec_date)

    def _resolve_md_link(self, target: str) -> Optional[str]:
        t = target.strip()
        if t.startswith("<") and t.endswith(">"):
            t = t[1:-1].strip()
        if t.startswith(("http://", "https://", "mailto:", "#")):
            return None
        t = t.split("#", 1)[0].strip()
        if not t.endswith(".md"):
            return None
        if "30_events" in t or "40_sources" in t:
            return None
        t = urllib.parse.unquote(t)
        stem = pathlib.Path(t).stem
        return self.stem_to_id.get(stem) or self.name_to_id.get(stem)

    # ---- 中英文实体锚定器 ----
    def _build_matchers(self) -> None:
        # 1) 别名词典
        for aliases, targets, cs_short in ALIAS_RULES:
            resolved_targets: List[Tuple[str, float]] = []
            for tname, weight in targets:
                tid = self.name_to_id.get(tname) or self.stem_to_id.get(tname.replace("/", "／"))
                if tid:
                    resolved_targets.append((tid, weight))
            if not resolved_targets:
                continue
            for alias in aliases:
                pat = _compile_alias_pattern(alias, cs_short)
                self._compiled_aliases.append((pat, resolved_targets))

        # 2) 全量 305 个慢层规范名自动匹配（含拆分双语子串）
        for nid, node in self.nodes.items():
            base_w = 5.2 if node.kind == "concept" else 4.0
            pat = _compile_alias_pattern(node.name, case_sensitive_short=True)
            self._compiled_canonical.append((pat, nid, base_w))

            # 若名称含 "与" 或 "、" 或 "/"，提取足够具体的子串（避免太泛的 2 字词误报）
            if node.kind == "concept" and any(sep in node.name for sep in ("与", "、", "/")):
                for part in re.split(r"[与、/／]", node.name):
                    part = part.strip()
                    if not part or part == node.name:
                        continue
                    if _is_ascii_word(part):
                        if len(part) >= 3:
                            self._compiled_canonical.append(
                                (_compile_alias_pattern(part, case_sensitive_short=True), nid, 3.6)
                            )
                    elif len(part) >= 3:
                        self._compiled_canonical.append(
                            (_compile_alias_pattern(part, case_sensitive_short=False), nid, 3.6)
                        )

    def _get_fast_store(self, snapshot_dir: str = "") -> FastLayerStore:
        """若 snapshot_dir 包含结构化 jsonl 目录则优先读取之，否则读取默认 graph/50_recent。"""
        if snapshot_dir:
            cand = pathlib.Path(snapshot_dir).resolve()
            if cand.exists() and (
                (cand / "nodes").is_dir()
                or (cand / "claims").is_dir()
                or (cand / "expectations").is_dir()
                or (cand / "shocks.jsonl").is_file()
            ):
                with self._store_lock:
                    store = self._extra_fast_stores.get(cand)
                    if store is None:
                        store = FastLayerStore(cand)
                        self._extra_fast_stores[cand] = store
                    return store
        return self._default_fast_store

    # ---- 一阶锚点识别 ----
    def match_primary_nodes(
        self,
        event: Dict[str, Any],
        cutoff_date: str,
        max_primary_nodes: int = 4,
    ) -> Tuple[List[str], Dict[str, float], List[str]]:
        """返回 (primary_concept_ids, primary_scores, directly_matched_mech_ids)。"""
        title = str(event.get("title") or "")
        body = str(event.get("body") or "")
        cal = event.get("calendar_meta") or {}
        if isinstance(cal, dict) and cal:
            cal_str = " ".join(str(cal.get(k) or "") for k in ("country", "title", "name"))
            if cal_str.strip():
                body = f"{body} {cal_str}".strip()

        scores: Dict[str, float] = {}
        matched_hits: Dict[str, int] = {}

        def _add_score(nid: str, pts: float) -> None:
            node = self.nodes.get(nid)
            if node is None or not node.is_available_at(cutoff_date):
                return
            # 同一节点多次命中做边际递减，避免单一词高频出现挤掉并列主体
            cnt = matched_hits.get(nid, 0)
            factor = 1.0 if cnt == 0 else (0.35 if cnt == 1 else 0.15)
            scores[nid] = scores.get(nid, 0.0) + pts * factor
            matched_hits[nid] = cnt + 1

        # 1) 显式 candidate_nodes（来自 watcher 初筛）
        for cand in (event.get("candidate_nodes") or []):
            if not isinstance(cand, str):
                continue
            c = cand.strip()
            nid = self.nodes.get(c).id if c in self.nodes else (
                self.name_to_id.get(c) or self.stem_to_id.get(c.replace("/", "／"))
            )
            if nid:
                _add_score(nid, 7.0)

        # 2) 别名词典匹配（标题权重 1.6x，正文 1.0x）
        for pat, targets in self._compiled_aliases:
            in_title = bool(title and pat.search(title))
            in_body = bool(body and pat.search(body))
            if not in_title and not in_body:
                continue
            mult = 1.6 if in_title else 1.0
            if in_title and in_body:
                mult = 1.85
            for tid, base_w in targets:
                _add_score(tid, base_w * mult)

        # 3) 全量规范名匹配
        for pat, nid, base_w in self._compiled_canonical:
            in_title = bool(title and pat.search(title))
            in_body = bool(body and pat.search(body))
            if not in_title and not in_body:
                continue
            mult = 1.5 if in_title else 0.95
            _add_score(nid, base_w * mult)

        # 分离概念与直接命中的机制
        concept_scores = {nid: sc for nid, sc in scores.items() if nid in self.concept_ids}
        mech_scores = {nid: sc for nid, sc in scores.items() if nid in self.mechanism_ids}

        # 如果只命中了机制而未命中任何概念，将机制的显式核心概念提升为一阶锚点
        if not concept_scores and mech_scores:
            top_mechs = sorted(mech_scores.items(), key=lambda x: x[1], reverse=True)[:2]
            for mid, msc in top_mechs:
                for cid in self.nodes[mid].explicit_node_ids:
                    if cid in self.concept_ids and self.nodes[cid].is_available_at(cutoff_date):
                        concept_scores[cid] = max(concept_scores.get(cid, 0.0), msc * 0.7)

        ranked_concepts = sorted(
            concept_scores.items(),
            key=lambda x: (-x[1], self.nodes[x[0]].name),
        )
        primary_ids = [cid for cid, _ in ranked_concepts[:max_primary_nodes]]
        ranked_mechs = [mid for mid, _ in sorted(mech_scores.items(), key=lambda x: -x[1])[:3]]
        return primary_ids, concept_scores, ranked_mechs

    # ---- 1–2 跳顺图传导展开 ----
    def expand_graph(
        self,
        primary_ids: List[str],
        primary_scores: Dict[str, float],
        direct_mech_ids: List[str],
        event_text: str,
        cutoff_dt: datetime.datetime,
        cutoff_date: str,
        fast_store: FastLayerStore,
        slow_only: bool = False,
        max_mechanisms: int = 5,
        max_second_order_nodes: int = 6,
    ) -> Tuple[List[str], List[str], Dict[str, str]]:
        """从一阶锚点顺慢层图谱 1–2 跳展开，返回：
        - linked_mech_ids: 排序后的联动机制 ID 列表
        - second_order_ids: 排序后的二阶关联概念 ID 列表
        - second_order_reasons: {concept_id: 简洁传导路径说明}
        """
        if not primary_ids and not direct_mech_ids:
            return [], [], {}

        primary_set = set(primary_ids)
        max_p_sc = max((primary_scores.get(pid, 1.0) for pid in primary_ids), default=1.0) or 1.0

        def _norm_p(pid: str) -> float:
            return 0.55 + 0.45 * (primary_scores.get(pid, 1.0) / max_p_sc)

        def _edge_allowed(target_id: str, sec_date: str) -> bool:
            tnode = self.nodes.get(target_id)
            if tnode is None or not tnode.is_available_at(cutoff_date):
                return False
            if sec_date and cutoff_date and sec_date > cutoff_date:
                return False
            return True

        # ---- Step 1: 计算 1 跳 & 2 跳联动机制得分 ----
        mech_scores: Dict[str, float] = {}
        mech_from_primary: Dict[str, Set[str]] = {}

        for mid in direct_mech_ids:
            if self.nodes[mid].is_available_at(cutoff_date):
                mech_scores[mid] = mech_scores.get(mid, 0.0) + 5.5

        edge_w_c2m = {"explicit_node": 4.6, "body_link": 2.6}
        for pid in primary_ids:
            wp = _norm_p(pid)
            # 1-hop: primary concept -> mechanism
            for mid, ekind, sdate in self.concept_to_mechs.get(pid, []):
                if not _edge_allowed(mid, sdate):
                    continue
                deg = max(1, len(self.nodes[mid].explicit_node_ids))
                hub_pen = 1.0 / (1.0 + 0.06 * deg)
                pts = edge_w_c2m.get(ekind, 2.0) * wp * hub_pen
                mech_scores[mid] = mech_scores.get(mid, 0.0) + pts
                mech_from_primary.setdefault(mid, set()).add(self.nodes[pid].name)

            # Parent-bridged 1-hop: concrete subject -> parent concept -> mechanism（弱于直连机制）
            for parent_id in self.nodes[pid].parent_ids:
                if parent_id not in self.concept_ids or not self.nodes[parent_id].is_available_at(cutoff_date):
                    continue
                for mid, ekind, sdate in self.concept_to_mechs.get(parent_id, []):
                    if not _edge_allowed(mid, sdate):
                        continue
                    deg = max(1, len(self.nodes[mid].explicit_node_ids))
                    hub_pen = 1.0 / (1.0 + 0.08 * deg)
                    pts = (1.65 if ekind == "explicit_node" else 0.9) * wp * hub_pen
                    mech_scores[mid] = mech_scores.get(mid, 0.0) + pts
                    mech_from_primary.setdefault(mid, set()).add(self.nodes[parent_id].name)

        # 2-hop: top 1-hop mechanisms -> related / parent / linked mechanisms
        seed_mechs = sorted(mech_scores.items(), key=lambda x: -x[1])[:6]
        edge_w_m2m = {"parent_mech": 0.72, "related_mech": 0.68, "child_mech": 0.55, "body_link": 0.42}
        m2m_add: Dict[str, float] = {}
        for m1, sc1 in seed_mechs:
            seen_m2: Dict[str, float] = {}
            for m2, ekind, sdate in self.mech_to_mechs.get(m1, []):
                if m2 == m1 or not _edge_allowed(m2, sdate):
                    continue
                w = edge_w_m2m.get(ekind, 0.4)
                if w > seen_m2.get(m2, 0.0):
                    seen_m2[m2] = w
            for m2, w in seen_m2.items():
                m2m_add[m2] = m2m_add.get(m2, 0.0) + sc1 * w
        for m2, add_pts in m2m_add.items():
            mech_scores[m2] = mech_scores.get(m2, 0.0) + add_pts

        # 机制加分：若在快层有活跃状态（预期/主线/冲击），或标题词与事件重合
        for mid in list(mech_scores.keys()):
            mnode = self.nodes[mid]
            if not slow_only:
                has_e, has_c, has_n = fast_store.has_fast_signal(mnode.file_stem, cutoff_dt, cutoff_date)
                if has_e:
                    mech_scores[mid] += 1.35
                if has_c:
                    mech_scores[mid] += 0.75
                if has_n:
                    mech_scores[mid] += 0.45
            # 轻度语义重合加权（例如机制标题含"数据中心"/"融资"/"黄金"等）
            if event_text:
                m_terms = [t for t in re.split(r"[的与、及和—\-（）()]", mnode.name) if len(t) >= 2]
                hits = sum(1 for t in m_terms if t in event_text)
                if hits:
                    mech_scores[mid] += min(1.5, 0.6 * hits)

        ranked_mechs = sorted(mech_scores.items(), key=lambda x: (-x[1], self.nodes[x[0]].name))
        linked_mech_ids = [mid for mid, _ in ranked_mechs[:max_mechanisms]]

        # ---- Step 2: 经由联动机制 + 直接慢层边展开二阶关联概念 ----
        second_scores: Dict[str, float] = {}
        second_paths: Dict[str, List[Tuple[float, str]]] = {}

        def _add_second(cid: str, pts: float, reason: str) -> None:
            if cid in primary_set or cid not in self.concept_ids:
                return
            if not self.nodes[cid].is_available_at(cutoff_date):
                return
            second_scores[cid] = second_scores.get(cid, 0.0) + pts
            second_paths.setdefault(cid, []).append((pts, reason))

        # 路径 A：通过 Top 联动机制传导至关联概念（primary -> mech -> second_order）
        top_m_max = ranked_mechs[0][1] if ranked_mechs else 1.0
        for mid, msc in ranked_mechs[: max(max_mechanisms, 6)]:
            mnorm = 0.5 + 0.5 * (msc / max(top_m_max, 1e-6))
            mname = self.nodes[mid].name
            best_edge_per_c: Dict[str, float] = {}
            for cid, ekind, sdate in self.mech_to_concepts.get(mid, []):
                if cid in primary_set or not _edge_allowed(cid, sdate):
                    continue
                w = 3.2 if ekind == "explicit_node" else 1.9
                if w > best_edge_per_c.get(cid, 0.0):
                    best_edge_per_c[cid] = w
            for cid, w in best_edge_per_c.items():
                _add_second(cid, w * mnorm, f"经「{mname}」")
                # 若该节点有具体下位公司节点（如 GPU与AI加速器 -> 戴尔、云厂商 -> CoreWeave/甲骨文），轻度穿透
                for child_id in self.nodes[cid].child_ids:
                    if child_id in primary_set or child_id in best_edge_per_c:
                        continue
                    if child_id in self.concept_ids and self.nodes[child_id].is_available_at(cutoff_date):
                        _add_second(
                            child_id,
                            1.15 * mnorm,
                            f"经「{mname}→{self.nodes[cid].name}」",
                        )

        # 路径 B：一阶概念直接父子 / 同父兄弟 / 双向正文链接
        for pid in primary_ids:
            wp = _norm_p(pid)
            pname = self.nodes[pid].name
            seen_c2c: Dict[str, Tuple[float, str]] = {}
            for cid, ekind, sdate in self.concept_to_concepts.get(pid, []):
                if cid in primary_set or not _edge_allowed(cid, sdate):
                    continue
                if ekind == "parent":
                    w, r = 3.2 * wp, f"「{pname}」上位板块"
                elif ekind == "child":
                    w, r = 2.9 * wp, f"「{pname}」下位核心标的"
                else:
                    w, r = 2.4 * wp, f"慢层直连「{pname}」"
                prev = seen_c2c.get(cid)
                if prev is None or w > prev[0]:
                    seen_c2c[cid] = (w, r)
            for cid, (w, r) in seen_c2c.items():
                _add_second(cid, w, r)

            # 同父兄弟节点（例如 Micron 与 SK hynix / 长鑫存储；甲骨文 与 CoreWeave）
            for parent_id in self.nodes[pid].parent_ids:
                if parent_id not in self.concept_ids or not self.nodes[parent_id].is_available_at(cutoff_date):
                    continue
                parent_name = self.nodes[parent_id].name
                for sib_id in self.nodes[parent_id].child_ids:
                    if sib_id == pid or sib_id in primary_set:
                        continue
                    if sib_id in self.concept_ids and self.nodes[sib_id].is_available_at(cutoff_date):
                        _add_second(sib_id, 1.9 * wp, f"同属「{parent_name}」链条")

        # 二阶节点最终重排：结合具体可交易性、快层活跃信号与度中心性惩罚
        final_second: List[Tuple[float, str]] = []
        for cid, base_sc in second_scores.items():
            cnode = self.nodes[cid]
            sc = base_sc
            # 具体实体（带 parent_ids）或核心交易资产小幅加分
            if cnode.parent_ids:
                sc += 0.55
            if cnode.category in ACTIONABLE_CATEGORIES:
                sc += 0.55
            if cid in ABSTRACT_META_IDS:
                sc *= 0.55
            if not slow_only:
                has_e, has_c, has_n = fast_store.has_fast_signal(cnode.file_stem, cutoff_dt, cutoff_date)
                if has_e:
                    sc += 1.0
                if has_c:
                    sc += 0.65
                if has_n:
                    sc += 0.35
            # 轻度 Hub 抑制，防止超级公共节点（如 美元/通货膨胀）在非相关链条挤占垂直标的
            deg = len(set(m for m, _, _ in self.concept_to_mechs.get(cid, [])))
            sc /= 1.0 + 0.04 * max(0, deg - 3)
            final_second.append((sc, cid))

        final_second.sort(key=lambda x: (-x[0], self.nodes[x[1]].name))
        second_order_ids = [cid for _, cid in final_second[:max_second_order_nodes]]

        second_order_reasons: Dict[str, str] = {}
        for cid in second_order_ids:
            paths = sorted(second_paths.get(cid, []), key=lambda x: -x[0])
            uniq_reasons: List[str] = []
            for _, r in paths:
                if r not in uniq_reasons:
                    uniq_reasons.append(r)
                if len(uniq_reasons) >= 2:
                    break
            second_order_reasons[cid] = "；".join(uniq_reasons)

        return linked_mech_ids, second_order_ids, second_order_reasons

    # ---- 单条结构化渲染辅助 ----
    @staticmethod
    def _format_expectation_line(exp: Dict[str, Any], compact: bool = False) -> str:
        etype = exp.get("type") or "预期"
        status = exp.get("status") or "活跃"
        sdate = _normalize_date_str(exp.get("source_date") or exp.get("as_of"))
        metric = (exp.get("metric") or "").strip()
        holder = (exp.get("holder") or "").strip()
        horizon = (exp.get("horizon") or "").strip()
        art_id = ((exp.get("source") or {}).get("article_id") or "").strip()
        src_tag = f"#{art_id}" if art_id and not compact else ""

        if etype == "共识与目标":
            body = (exp.get("expected") or "").strip()
            hz = f"({horizon})" if horizon else ""
            line = f"- [{etype}·{status}|{sdate}] {metric}{hz}: {body}"
        elif etype == "市场隐含":
            body = (exp.get("priced_in") or exp.get("expected") or "").strip()
            venue = (exp.get("market_venue") or "").strip()
            vn = f"({venue})" if venue else ""
            line = f"- [{etype}·{status}|{sdate}] {metric}{vn}: {body}"
        elif etype == "情景阈值":
            cond = (exp.get("condition") or "").strip()
            imp = (exp.get("expected_impact") or "").strip()
            hz = f"({horizon})" if horizon else ""
            line = f"- [{etype}·{status}|{sdate}] {metric}{hz}: 若{cond} → {imp}"
        elif etype == "催化窗口":
            wdate = (exp.get("window_date") or "").strip()
            desc = (exp.get("event_desc") or metric).strip()
            focus = (exp.get("key_focus") or "").strip()
            wd = f"[{wdate}] " if wdate else ""
            line = f"- [{etype}·{status}|{sdate}] {wd}{desc}" + (f"｜焦点:{focus}" if focus else "")
        else:
            body = (exp.get("expected") or exp.get("priced_in") or exp.get("event_desc") or "").strip()
            line = f"- [{etype}·{status}|{sdate}] {metric}: {body}"

        if holder and not compact:
            line += f"（{holder}）"
        div = (exp.get("divergence") or "").strip()
        if div and not compact:
            line += f"｜分歧:{div}"

        # 显式标注重写/上修警示，杜绝旧预期回流
        rev = (exp.get("revision_note") or "").strip()
        prior = exp.get("_superseded_prior")
        if rev:
            line += f"｜⚠️已替代旧值:{rev}"
        elif isinstance(prior, dict):
            p_status = prior.get("status") or "历史失效"
            p_date = _normalize_date_str(prior.get("source_date") or prior.get("as_of"))
            p_val = _trim_sentence(
                str(prior.get("expected") or prior.get("priced_in") or prior.get("metric") or ""), 55
            )
            line += f"｜⚠️已替代旧值[{p_status}/{p_date}]: {p_val}（请勿引用旧值）"

        if src_tag:
            line += f" [{src_tag}]"
        return _trim_sentence(line, 190 if compact else 360)

    @staticmethod
    def _format_expired_expectation_line(exp: Dict[str, Any]) -> str:
        status = exp.get("status") or "历史失效"
        sdate = _normalize_date_str(exp.get("source_date") or exp.get("as_of"))
        metric = (exp.get("metric") or exp.get("event_desc") or exp.get("exp_id") or "").strip()
        sup = (exp.get("superseded_by") or exp.get("revision_note") or "").strip()
        tail = f"已由新值替代({sup})" if sup else "已失效/已由新值替代，严禁作为当前预期引用"
        return _trim_sentence(f"- [⚠️{status}|{sdate}] {metric}：{tail}", 180)

    @staticmethod
    def _format_node_event_line(
        ev_dt: datetime.datetime,
        rec: Dict[str, Any],
        shock: Optional[Dict[str, Any]],
        cutoff_date: str,
    ) -> str:
        # 展示日期或 BJT 时间
        raw_t = (rec.get("time_bjt") or (shock.get("time_bjt") if shock else "") or "").strip()
        if raw_t:
            ts_disp = raw_t.replace(" BJT", "")[5:]  # "MM-DD HH:MM"
        else:
            d_str = _normalize_date_str(rec.get("date")) or ev_dt.strftime("%Y-%m-%d")
            ts_disp = d_str[5:]  # "MM-DD"

        status = rec.get("status") or "偏离"
        dev_dir = ((shock or {}).get("deviation") or {}).get("direction") or ""
        tag = f"{status}/{dev_dir}" if dev_dir else status
        title = ((shock or {}).get("title") or rec.get("after_label") or rec.get("shock_id") or "").strip()
        # 优先使用 gist / node_note，不直接吐出可能含事后确认日期的长 shock.event
        note = (rec.get("node_note") or rec.get("gist") or (shock or {}).get("gist") or "").strip()
        gist = (rec.get("gist") or "").strip()
        detail = note
        if gist and gist not in note and len(note) < 50:
            detail = f"{gist}；{note}" if note else gist

        after = rec.get("after") or {}
        after_str = ""
        if isinstance(after, dict):
            after_asof = _normalize_date_str(after.get("as_of"))
            # 严控：若 after.as_of 晚于 cutoff_date，绝不暴露事后确认值
            if not after_asof or after_asof <= cutoff_date:
                alabel = (rec.get("after_label") or "").strip()
                aval = after.get("value")
                aunit = (after.get("unit") or "").strip()
                if alabel and aval is not None:
                    after_str = f"｜之后:{alabel}={aval}{aunit}"
                elif alabel and not title:
                    after_str = f"｜之后:{alabel}"

        return _trim_sentence(f"- {ts_disp}｜{tag}｜{title}: {detail}{after_str}", 210)

    def reload_fast_layer(self) -> None:
        """强制刷新内存快层缓存（供赛后演化完立即同步）。"""
        self._default_fast_store.reload(force=True)

    # ---- 核心编译入口 ----
    def compile_context(
        self,
        event: Any,
        cutoff_ts: str,
        max_chars: int = 10000,
        max_primary_nodes: int = 4,
        max_second_order_nodes: int = 6,
        include_expectations: bool = True,
        slow_only: bool = False,
    ) -> Dict[str, Any]:
        """将实时/模拟事件编译为严格防泄漏、高密度的双层图谱上下文包。"""
        t0 = time.perf_counter()
        if hasattr(event, "to_dict"):
            event_dict = event.to_dict()
        elif isinstance(event, dict):
            event_dict = event
        else:
            raise TypeError(f"event 必须为 dict 或 LiveEvent，收到: {type(event).__name__}")

        cutoff_dt, cutoff_date = parse_cutoff_ts(cutoff_ts)
        fast_store = self._get_fast_store(str(event_dict.get("snapshot_dir") or ""))
        if not slow_only:
            fast_store.maybe_refresh()

        primary_ids, primary_scores, direct_mech_ids = self.match_primary_nodes(
            event_dict,
            cutoff_date=cutoff_date,
            max_primary_nodes=max_primary_nodes,
        )

        event_text = f"{event_dict.get('title') or ''} {event_dict.get('body') or ''}"
        linked_mech_ids, second_order_ids, second_reasons = self.expand_graph(
            primary_ids=primary_ids,
            primary_scores=primary_scores,
            direct_mech_ids=direct_mech_ids,
            event_text=event_text,
            cutoff_dt=cutoff_dt,
            cutoff_date=cutoff_date,
            fast_store=fast_store,
            slow_only=slow_only,
            max_mechanisms=5,
            max_second_order_nodes=max_second_order_nodes,
        )

        primary_names = [self.nodes[cid].name for cid in primary_ids]
        mech_names = [self.nodes[mid].name for mid in linked_mech_ids]
        second_names = [self.nodes[cid].name for cid in second_order_ids]

        refs: List[str] = []
        refs_seen: Set[str] = set()

        def _add_ref(r: str) -> None:
            if r and r not in refs_seen:
                refs_seen.add(r)
                refs.append(r)

        for nid in primary_ids + linked_mech_ids + second_order_ids:
            _add_ref(self.nodes[nid].rel_path)

        stats = {"exp_count": 0, "claim_count": 0, "node_events": 0}

        # 头部元信息
        mode_tag = "仅慢层消融" if slow_only else ("无非日历预期消融" if not include_expectations else "双层全量")
        header = (
            f"[图谱截点: {cutoff_ts} | 模式: {mode_tag}]\n"
            f"- 一阶锚点: {'、'.join(primary_names) or '（未命中）'}\n"
            f"- 联动机制: {'、'.join(mech_names) or '（无）'}\n"
            f"- 二阶关联: {'、'.join(second_names) or '（无）'}"
        )

        if slow_only:
            context_text = self._render_slow_only(
                header=header,
                primary_ids=primary_ids,
                linked_mech_ids=linked_mech_ids,
                second_order_ids=second_order_ids,
                second_reasons=second_reasons,
                cutoff_date=cutoff_date,
                max_chars=max_chars,
            )
        else:
            context_text = self._render_dual_layer(
                header=header,
                primary_ids=primary_ids,
                linked_mech_ids=linked_mech_ids,
                second_order_ids=second_order_ids,
                second_reasons=second_reasons,
                cutoff_dt=cutoff_dt,
                cutoff_date=cutoff_date,
                fast_store=fast_store,
                include_expectations=include_expectations,
                max_chars=max_chars,
                refs_add=_add_ref,
                stats=stats,
            )

        # 最终硬性长度兜底保障 <= max_chars
        if len(context_text) > max_chars:
            context_text = _truncate_block(context_text, max_chars)

        latency_sec = round(time.perf_counter() - t0, 6)
        return {
            "cutoff_ts": cutoff_ts,
            "latency_sec": latency_sec,
            "primary_nodes": primary_names,
            "linked_mechanisms": mech_names,
            "second_order_nodes": second_names,
            "context_text": context_text,
            "refs": refs,
            "stats": stats,
        }

    # ---- 仅慢层消融渲染 ----
    def _render_slow_only(
        self,
        header: str,
        primary_ids: List[str],
        linked_mech_ids: List[str],
        second_order_ids: List[str],
        second_reasons: Dict[str, str],
        cutoff_date: str,
        max_chars: int,
    ) -> str:
        sec_p: List[str] = ["## 1. 一阶命中节点 · 慢层结构定位"]
        for cid in primary_ids:
            node = self.nodes[cid]
            summ = node.get_summary(cutoff_date, max_len=360)
            sec_p.append(f"### {node.name}（{node.id}）\n{summ}")

        sec_m: List[str] = ["## 2. 顺慢层图谱 1–2 跳传导机制"]
        for mid in linked_mech_ids:
            mnode = self.nodes[mid]
            linked_c = [
                self.nodes[x].name
                for x in mnode.explicit_node_ids
                if x in self.nodes and self.nodes[x].is_available_at(cutoff_date)
            ][:8]
            summ = mnode.get_summary(cutoff_date, max_len=360)
            rel_txt = f"（关联节点：{'、'.join(linked_c)}）" if linked_c else ""
            sec_m.append(f"### {mnode.name}{rel_txt}\n{summ}")

        sec_s: List[str] = ["## 3. 二阶关联节点 · 慢层传导逻辑"]
        for cid in second_order_ids:
            node = self.nodes[cid]
            reason = second_reasons.get(cid, "")
            summ = node.get_summary(cutoff_date, max_len=240)
            sec_s.append(f"- **{node.name}**（{reason}）：{summ}")

        return _assemble_with_budget(
            header=header,
            blocks=[
                ("\n".join(sec_p), 0.30),
                ("\n".join(sec_m), 0.40),
                ("\n".join(sec_s), 0.30),
            ],
            max_chars=max_chars,
        )

    # ---- 双层完整渲染（4 大结构化分区 + 动态预算控制） ----
    def _render_dual_layer(
        self,
        header: str,
        primary_ids: List[str],
        linked_mech_ids: List[str],
        second_order_ids: List[str],
        second_reasons: Dict[str, str],
        cutoff_dt: datetime.datetime,
        cutoff_date: str,
        fast_store: FastLayerStore,
        include_expectations: bool,
        max_chars: int,
        refs_add: Any,
        stats: Dict[str, int],
    ) -> str:
        # ---- 分区 1：一阶命中节点 · 活跃非日历预期 ----
        sec1_lines: List[str] = []
        if include_expectations:
            sec1_lines.append("## 1. 一阶命中节点 · 活跃非日历预期（共识/隐含/阈值/催化）")
            any_exp = False
            for cid in primary_ids:
                node = self.nodes[cid]
                active_exps, expired_exps = fast_store.get_expectations(
                    node.file_stem, cutoff_date, cutoff_dt=cutoff_dt
                )
                if not active_exps and not expired_exps:
                    continue
                any_exp = True
                sec1_lines.append(f"### {node.name}（活跃 {len(active_exps)} 条）")
                for exp in active_exps:
                    sec1_lines.append(self._format_expectation_line(exp, compact=False))
                    stats["exp_count"] += 1
                    if exp.get("exp_id"):
                        refs_add(f"exp:{exp['exp_id']}")
                    art = (exp.get("source") or {}).get("article_id")
                    if art:
                        refs_add(f"article:{art}")
                if expired_exps:
                    sec1_lines.append("【历史失效/已替代旧预期警示（勿引用）】")
                    for exp in expired_exps[:3]:
                        sec1_lines.append(self._format_expired_expectation_line(exp))
            if not any_exp:
                sec1_lines.append("（截至截点暂无登记的非日历预期条目）")

        # ---- 分区 2：一阶命中节点 · 当前活跃叙事主线 ----
        sec2_lines: List[str] = ["## 2. 一阶命中节点 · 当前活跃叙事主线（主导/博弈中 + 反证与观测哨兵）"]
        any_claim = False
        for cid in primary_ids:
            node = self.nodes[cid]
            claims = fast_store.get_claims(node.file_stem, cutoff_dt, cutoff_date)
            if not claims:
                # 若无快层主线，补充 1 行慢层定义锚（避免主节点信息空白）
                summ = node.get_summary(cutoff_date, max_len=180)
                if summ:
                    sec2_lines.append(f"### {node.name}（暂无快层主线，慢层锚）\n- {summ}")
                    any_claim = True
                continue
            any_claim = True
            sec2_lines.append(f"### {node.name}")
            for cl in claims[:4]:
                st = cl.get("status") or ""
                as_of = _normalize_date_str(cl.get("as_of"))
                cid_str = cl.get("claim_id") or ""
                thesis = (cl.get("thesis") or "").strip()
                anchor = (cl.get("key_anchor") or "").strip()
                falsifier = (cl.get("falsifier") or "").strip()
                ws = cl.get("watch_signals")
                sec2_lines.append(f"- [{st}|截至{as_of}] {cid_str}: {thesis}")
                sub_parts: List[str] = []
                if anchor:
                    sub_parts.append(f"锚点:{anchor}")
                if falsifier:
                    sub_parts.append(f"反证:{falsifier}")
                if sub_parts:
                    sec2_lines.append("  " + _trim_sentence("｜".join(sub_parts), 240))
                if ws:
                    ws_str = "；".join(ws) if isinstance(ws, list) else str(ws)
                    sec2_lines.append("  " + _trim_sentence(f"观测哨兵:{ws_str}", 200))
                stats["claim_count"] += 1
                if cid_str:
                    refs_add(f"claim:{cid_str}")
        if not any_claim:
            sec2_lines.append("（截至截点暂无活跃叙事主线）")

        # ---- 分区 3：一阶命中节点 · 近期预期变化时间线（最新 5 条） ----
        sec3_lines: List[str] = ["## 3. 一阶命中节点 · 近期预期变化时间线（最新 5 条）"]
        any_ev = False
        for cid in primary_ids:
            node = self.nodes[cid]
            ev_list = fast_store.get_node_events(node.file_stem, cutoff_dt, cutoff_date)
            if not ev_list:
                continue
            any_ev = True
            sec3_lines.append(f"### {node.name}（展示最新 {min(5, len(ev_list))}/{len(ev_list)} 条）")
            for ev_dt, rec, shock in ev_list[:5]:
                sec3_lines.append(self._format_node_event_line(ev_dt, rec, shock, cutoff_date))
                stats["node_events"] += 1
                if rec.get("shock_id"):
                    refs_add(f"shock:{rec['shock_id']}")
        if not any_ev:
            sec3_lines.append("（截至截点暂无近期冲击记录）")

        # ---- 分区 4：顺慢层图谱 1–2 跳传导机制与二阶关联节点 ----
        sec4_lines: List[str] = ["## 4. 顺慢层图谱 1–2 跳传导机制与二阶关联节点"]

        if linked_mech_ids:
            sec4_lines.append("### 4.1 核心联动慢层机制")
            for mid in linked_mech_ids:
                mnode = self.nodes[mid]
                linked_c = [
                    self.nodes[x].name
                    for x in mnode.explicit_node_ids
                    if x in self.nodes and self.nodes[x].is_available_at(cutoff_date)
                ][:8]
                conn_tag = f"（挂接：{'、'.join(linked_c)}）" if linked_c else ""
                summ = mnode.get_summary(cutoff_date, max_len=210)
                sec4_lines.append(f"- **{mnode.name}**{conn_tag}：{summ}")
                # 机制自身若在快层有活跃主线/预期，附 1 行高密度实证锚
                m_claims = fast_store.get_claims(mnode.file_stem, cutoff_dt, cutoff_date)
                if m_claims:
                    mc0 = m_claims[0]
                    sec4_lines.append(
                        "  " + _trim_sentence(
                            f"↳ 机制主线[{mc0.get('status')}|{_normalize_date_str(mc0.get('as_of'))}]: "
                            f"{mc0.get('thesis','')}｜锚:{mc0.get('key_anchor','')}",
                            200,
                        )
                    )
                    stats["claim_count"] += 1
                    if mc0.get("claim_id"):
                        refs_add(f"claim:{mc0['claim_id']}")
                if include_expectations:
                    m_exps, _ = fast_store.get_expectations(
                        mnode.file_stem, cutoff_date, cutoff_dt=cutoff_dt
                    )
                    if m_exps:
                        sec4_lines.append("  ↳ " + self._format_expectation_line(m_exps[0], compact=True)[2:])
                        stats["exp_count"] += 1
                        if m_exps[0].get("exp_id"):
                            refs_add(f"exp:{m_exps[0]['exp_id']}")

        if second_order_ids:
            sec4_lines.append("### 4.2 二阶关联节点与最新活跃锚")
            for cid in second_order_ids:
                cnode = self.nodes[cid]
                reason = second_reasons.get(cid, "")
                sec4_lines.append(f"- **{cnode.name}**（{reason}）")
                c_claims = fast_store.get_claims(cnode.file_stem, cutoff_dt, cutoff_date)
                c_exps_act: List[Dict[str, Any]] = []
                c_exps_exp: List[Dict[str, Any]] = []
                if include_expectations:
                    c_exps_act, c_exps_exp = fast_store.get_expectations(
                        cnode.file_stem, cutoff_date, cutoff_dt=cutoff_dt
                    )

                added_detail = False
                if c_claims:
                    cl0 = c_claims[0]
                    sec4_lines.append(
                        "  " + _trim_sentence(
                            f"主线[{cl0.get('status')}|{_normalize_date_str(cl0.get('as_of'))}]: "
                            f"{cl0.get('thesis','')}｜锚:{cl0.get('key_anchor','')}",
                            200,
                        )
                    )
                    stats["claim_count"] += 1
                    if cl0.get("claim_id"):
                        refs_add(f"claim:{cl0['claim_id']}")
                    added_detail = True

                for exp in c_exps_act[:2]:
                    sec4_lines.append("  " + self._format_expectation_line(exp, compact=True))
                    stats["exp_count"] += 1
                    if exp.get("exp_id"):
                        refs_add(f"exp:{exp['exp_id']}")
                    added_detail = True

                if c_exps_exp:
                    sec4_lines.append("  " + self._format_expired_expectation_line(c_exps_exp[0]))

                if not added_detail:
                    # 无快层记录的实体节点（如 戴尔/法国主权债）展示其截点前慢层核心传导定位
                    summ = cnode.get_summary(cutoff_date, max_len=175)
                    if summ:
                        sec4_lines.append(f"  慢层定位：{summ}")

        # 动态配额组装：确保分区 1（活跃预期）与分区 4（二阶传导）均获得充足空间，且总长严格 <= max_chars
        blocks: List[Tuple[str, float]] = []
        if include_expectations and sec1_lines:
            blocks.append(("\n".join(sec1_lines), 0.34))
            blocks.append(("\n".join(sec2_lines), 0.19))
            blocks.append(("\n".join(sec3_lines), 0.14))
            blocks.append(("\n".join(sec4_lines), 0.33))
        else:
            blocks.append(("\n".join(sec2_lines), 0.30))
            blocks.append(("\n".join(sec3_lines), 0.22))
            blocks.append(("\n".join(sec4_lines), 0.48))

        return _assemble_with_budget(header=header, blocks=blocks, max_chars=max_chars)


def _truncate_block(text: str, budget: int) -> str:
    """按行边界尽量优雅截断，严格满足 len <= budget。"""
    if len(text) <= budget:
        return text
    if budget <= 12:
        return text[:budget]
    suffix = "\n…[按预算截断]"
    target = budget - len(suffix)
    lines = text.splitlines()
    out: List[str] = []
    cur = 0
    for line in lines:
        add = len(line) + (1 if out else 0)
        if cur + add <= target:
            out.append(line)
            cur += add
        else:
            if not out:
                out.append(line[:target])
            break
    res = "\n".join(out) + suffix
    return res[:budget]


def _assemble_with_budget(
    header: str,
    blocks: List[Tuple[str, float]],
    max_chars: int,
) -> str:
    """弹性预算分配：未用完配额的分区自动将剩余字符让渡给超配额分区，严格 <= max_chars。"""
    sep = "\n\n"
    overhead = len(header) + len(sep) * len(blocks)
    avail = max(0, max_chars - overhead)
    if avail <= 0:
        return header[:max_chars]

    # 若总量直接小于可用预算，完整输出零截断
    total_raw = sum(len(b) for b, _ in blocks)
    if total_raw <= avail:
        return sep.join([header] + [b for b, _ in blocks])

    # 水位分配（water-filling）：短块拿满自身需求，长块按权重瓜分剩余空间
    n = len(blocks)
    alloc = [0] * n
    remaining = avail
    unresolved = list(range(n))

    while unresolved and remaining > 0:
        w_sum = sum(blocks[i][1] for i in unresolved) or 1.0
        progressed = False
        next_unresolved: List[int] = []
        for i in unresolved:
            share = int(remaining * (blocks[i][1] / w_sum))
            need = len(blocks[i][0]) - alloc[i]
            if need <= share:
                alloc[i] += need
                remaining -= need
                progressed = True
            else:
                next_unresolved.append(i)
        if not progressed:
            # 所有剩余块都超出配额，按比例切分剩余空间
            w_sum2 = sum(blocks[i][1] for i in next_unresolved) or 1.0
            for idx_pos, i in enumerate(next_unresolved):
                if idx_pos == len(next_unresolved) - 1:
                    share = remaining
                else:
                    share = int(remaining * (blocks[i][1] / w_sum2))
                alloc[i] += share
                remaining -= share
            break
        unresolved = next_unresolved

    fitted = [_truncate_block(blocks[i][0], max(0, alloc[i])) for i in range(n)]
    res = sep.join([header] + fitted)
    if len(res) > max_chars:
        res = _truncate_block(res, max_chars)
    return res


# ---- 模块级单例缓存与标准函数 API ----
_DEFAULT_LOCK = threading.Lock()
_DEFAULT_COMPILERS: Dict[Tuple[pathlib.Path, pathlib.Path], GraphContextCompiler] = {}


def get_default_compiler(
    graph_root: pathlib.Path = DEFAULT_GRAPH_ROOT,
    recent_root: Optional[pathlib.Path] = None,
) -> GraphContextCompiler:
    gr = pathlib.Path(graph_root).resolve()
    rr = pathlib.Path(recent_root).resolve() if recent_root is not None else (gr / "50_recent")
    key = (gr, rr)
    with _DEFAULT_LOCK:
        comp = _DEFAULT_COMPILERS.get(key)
        if comp is None:
            comp = GraphContextCompiler(graph_root=gr, recent_root=rr)
            _DEFAULT_COMPILERS[key] = comp
        return comp


def compile_context(
    event: dict,
    cutoff_ts: str,
    max_chars: int = 10000,
    max_primary_nodes: int = 4,
    max_second_order_nodes: int = 6,
    include_expectations: bool = True,
    slow_only: bool = False,
) -> dict:
    """对外标准 API：将事件编译为严格防泄漏、高密度的双层图谱上下文包。

    返回：
    {
      "cutoff_ts": str,
      "latency_sec": float,
      "primary_nodes": [str],
      "linked_mechanisms": [str],
      "second_order_nodes": [str],
      "context_text": str,               # <= max_chars，结构清晰、可直接注入 G2 Prompt
      "refs": [str],
      "stats": {"exp_count": int, "claim_count": int, "node_events": int}
    }
    """
    compiler = get_default_compiler()
    return compiler.compile_context(
        event=event,
        cutoff_ts=cutoff_ts,
        max_chars=max_chars,
        max_primary_nodes=max_primary_nodes,
        max_second_order_nodes=max_second_order_nodes,
        include_expectations=include_expectations,
        slow_only=slow_only,
    )


def _build_cli_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="G2 双层状态化金融图谱上下文编译器 CLI",
    )
    p.add_argument("--title", default="", help="突发事件标题")
    p.add_argument("--body", default="", help="突发事件正文")
    p.add_argument(
        "--cutoff",
        default="",
        help="零泄漏截点时间（ISO-8601 BJT，如 2026-12-12T23:59:59+08:00）",
    )
    p.add_argument("--max-chars", type=int, default=10000, help="上下文字符上限（默认 10000）")
    p.add_argument("--max-primary", type=int, default=4, help="最多一阶锚点节点数")
    p.add_argument("--max-second-order", type=int, default=6, help="最多二阶关联节点数")
    p.add_argument("--no-expectations", action="store_true", help="关闭非日历预期（消融模式）")
    p.add_argument("--slow-only", action="store_true", help="仅使用慢层图谱（消融模式）")
    p.add_argument("--candidate-nodes", default="", help="可选逗号分隔候选节点名")
    p.add_argument("--snapshot-dir", default="", help="可选冻结快照目录")
    p.add_argument("--json", action="store_true", help="以完整 JSON 格式输出结果")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _build_cli_parser().parse_args(argv)
    cutoff = args.cutoff or datetime.datetime.now(BJT).isoformat(timespec="seconds")
    cands = [x.strip() for x in args.candidate_nodes.split(",") if x.strip()] if args.candidate_nodes else []
    event = {
        "title": args.title,
        "body": args.body,
        "candidate_nodes": cands,
        "snapshot_dir": args.snapshot_dir,
    }
    t_cold0 = time.perf_counter()
    res = compile_context(
        event=event,
        cutoff_ts=cutoff,
        max_chars=args.max_chars,
        max_primary_nodes=args.max_primary,
        max_second_order_nodes=args.max_second_order,
        include_expectations=not args.no_expectations,
        slow_only=args.slow_only,
    )
    total_sec = round(time.perf_counter() - t_cold0, 4)

    if args.json:
        out = dict(res)
        out["total_with_load_sec"] = total_sec
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(
            f"=== G2 Graph Context Compiler | cutoff={res['cutoff_ts']} | "
            f"compile={res['latency_sec']*1000:.2f}ms (incl. load={total_sec*1000:.1f}ms) | "
            f"chars={len(res['context_text'])}/{args.max_chars} | stats={res['stats']} ==="
        )
        print(res["context_text"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
