"""三层高冲击事件触发闸门、纯点位/收盘水文过滤器与慢层/活跃预期节点匹配器。

设计目标：每天从 7 频道快讯 + 全球宏观日历中精选 4–10 条真正值得全矩阵并发赛跑的高冲击事件，
同时准确输出命中的慢层中文节点名（candidate_nodes）与机器可读的 trigger_reason。
"""
from __future__ import annotations

import json
import pathlib
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Pattern, Sequence, Set, Tuple

# ---- 路径注入（只读引用 schemas.py 与 fetch_wscn.py，不修改外部目录） ----
_WATCHER_DIR = pathlib.Path(__file__).resolve().parent
_LIVE_EVAL_ROOT = _WATCHER_DIR.parent
_WT_RECENT_ROOT = _LIVE_EVAL_ROOT.parents[1]
_FETCH_WSCN_DIR = _WT_RECENT_ROOT / "workspaces" / "recent_expectations_20261202" / "tools"

for _p in (str(_LIVE_EVAL_ROOT), str(_FETCH_WSCN_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import schemas  # type: ignore  # noqa: E402

try:
    import fetch_wscn  # type: ignore  # noqa: E402

    PRICE_TICK_RE = fetch_wscn.PRICE_TICK_RE
    CLOSING_WRAP_RE = fetch_wscn.CLOSING_WRAP_RE
except Exception:  # pragma: no cover - 极端隔离环境回退
    PRICE_TICK_RE = re.compile(
        r"^(?:现货|COMEX|WTI|布伦特|伦敦|纽约|美元指数|离岸人民币|在岸人民币|美债|比特币|以太坊|日经|恒生|标普|纳斯达克|道指|沪深|创业板|科创|上证|深证)"
        r".{0,25}(?:日内|短线|跌幅|涨幅|涨超|跌超|报|触及|失守|站上|走高|走低|转涨|转跌)"
    )
    CLOSING_WRAP_RE = re.compile(
        r"^(?:周[一二三四五六日]（\d+月\d+日）(?:纽约尾盘|，)?\s*)?"
        r"(?:美股行业ETF涨跌各异|标普500指数(?:的11个板块中|收[涨跌])|纳斯达克金龙中国指数(?:收[涨跌]|涨超|跌超)|"
        r"(?:ICE美元指数|美国10年期国债收益率|WTI\s*\d+月原油期货|布伦特\s*\d+月原油期货|COMEX\s*\d+月).{0,20}(?:收[涨跌报]|涨|跌)|"
        r".{2,14}收[涨跌]\d+(?:\.\d+)?%，(?:最近|报))"
    )


# ---- 1. 增强版纯盘口点位/收盘水文过滤器 ----

# 尾盘/收盘/开盘综述水文（属于事后行情汇总，严禁触发实时赛跑）
EXTRA_CLOSING_WRAP_RE = re.compile(
    r"^(?:【[^】]{1,24}】\s*)?"
    r"(?:"
    r"周[一二三四五六日]（\d+月\d+日[^）]{0,36}）(?:纽约尾盘|欧市尾盘|亚太尾盘|盘尾|尾盘|收盘)?[，,]?\s*"
    r"|(?:美股|欧股|亚太股市|A股|港股|三大指数|三大股指|美股三大指数|美股三大股指|欧洲主要股指)"
    r".{0,24}(?:收盘|收涨|收跌|高开|低开|开盘涨跌|涨跌不一|涨跌互现|涨跌各异|全线收[涨跌]|集体收[涨跌]|悉数收[涨跌])"
    r"|(?:国际金价|国际油价|美债收益率|美元指数|纳斯达克100指数|标普500指数|道琼斯工业平均指数|恒生指数|恒生科技指数|日经225指数|费城半导体指数)"
    r".{0,20}(?:本周累计|周[一二三四五六日]收[涨跌]|收[涨跌]\d+(?:\.\d+)?%|本周[涨跌])"
    r")"
)

# 市场开盘/盘初/早盘/午盘多标的涨跌行情播报（纯盘面速览，无一手突发基本面事件）
MARKET_SESSION_WRAP_RE = re.compile(
    r"^(?:【[^】]{1,24}】\s*)?"
    r"(?:美股|欧股|亚太股市|A股|港股|三大指数|三大股指|美股三大指数|美股三大股指)"
    r"(?:开盘|盘初|早盘|午盘|午后|尾盘|收盘|盘前|盘后)[：:，,]"
)
SESSION_HARD_EVENT_RE = re.compile(r"(?:熔断|临时停牌|全线停牌|暂停交易|系统故障|交易中断)")

# 每日早餐/要闻汇总/财经日程前瞻提醒/盘面收评/券商泛泛策略晨报（非一手突发硬事件，绝对不触发 G1–G4 赛跑）
DIGEST_OR_PREVIEW_RE = re.compile(
    r"^(?:【[^】]{1,24}】\s*)?"
    r"(?:"
    r"提醒[：:]\s*(?:日内|今日|今晚|本周|下周|明天)?请?重点关注"
    r"|(?:日内|今日|今晚|本周|下周)重点关注"
    r"|华尔街见闻早餐|见闻早餐"
    r"|(?:早间|午间|晚间|盘前|盘后|隔夜|周末|每日)要闻(?:汇总|速览|精选)?"
    r"|(?:全球市场|美股|A股|港股)(?:早报|晚报|盘前必读|一周前瞻|下周前瞻)"
    r"|(?:一周|下周|本周)(?:前瞻|重磅日程|财经大事|大事提醒)"
    r"|(?:\d{1,2}月\d{1,2}日)?(?:午间收评|午评|早评|收评|尾盘综述|整点回顾|盘面速览)[：:，,]"
    r"|(?:机构|券商|分析人士|理财机构)[：:]"
    r"|理财机构布局\d{4}"
    r")"
)

# 盘中纯点位/报价播报（包括期货、汇市、债市、加密、主流指数）
EXTRA_PRICE_TICK_RE = re.compile(
    r"^(?:【[^】]{1,20}】\s*)?"
    r"(?:现货|COMEX|NYMEX|ICE|LME|WTI|布伦特|伦敦|纽约|沪金|沪银|沪铜|沪铝|沪镍|焦煤|铁矿石?|集运欧线|"
    r"美元指数|美元兑|欧元兑|英镑兑|澳元兑|离岸人民币|在岸人民币|"
    r"美债|美国\d+年期国债|国债期货|10年期美债|2年期美债|30年期美债|"
    r"比特币|以太坊|SOL|狗狗币|加密货币|"
    r"日经|恒生|恒指|标普|纳斯达克|纳指|道指|罗素|富时|德国DAX|法国CAC|欧洲斯托克|费城半导体|沪深|创业板|科创|上证|深证|北证)"
    r".{0,28}(?:日内|短线|盘中|盘初|盘前|盘后|开盘|午后|尾盘)?"
    r"(?:跌幅扩大|涨幅扩大|跌幅|涨幅|涨超|跌超|现涨|现跌|现报|报|触及|失守|站上|突破|跌破|走高|走低|拉升|跳水|下挫|反弹|回落|转涨|转跌|暴涨|暴跌|飙升|大涨|大跌)"
)

# 个股/板块纯盘口涨跌报价播报（如“英伟达盘中跌超2%，现报182美元”）
EXTRA_EQUITY_TICK_RE = re.compile(
    r"^(?:【[^】]{1,20}】\s*)?"
    r"[^\n。；，,]{1,20}"
    r"(?:美股|港股|A股)?(?:盘前|盘后|盘中|早盘|午盘|夜盘|开盘|日内|短线)"
    r"(?:直线)?(?:跌幅扩大|涨幅扩大|涨超|跌超|现涨|现跌|大涨|大跌|暴涨|暴跌|拉升|跳水|走高|走低|转涨|转跌|高开|低开|收涨|收跌|[涨跌]\d)"
)

# 真正的非纯行情基本面事件词：若快讯以点位开头但同时携带实质基本面事件原因，则放行
FUNDAMENTAL_EVENT_RESCUE_RE = re.compile(
    r"(?:财报|业绩|营收|净利润|指引|资本开支|CapEx|订单|加息|降息|利率决议|点阵图|会议纪要|"
    r"违约|破产|重组|停摆|拨款|法案|预算案|不信任投票|关税|制裁|出口管制|实体清单|禁令|"
    r"审批|批准|通过|裁员|停工|停产|停货|复工|收购|并购|发行|增发|回购|供股|融资|贷款|发债|拍卖|"
    r"起诉|反垄断|调查|监管|声明|公告|公布|发布|签署|达成协议|谈判|罢工|袭击|停火|"
    r"评级下调|评级上调|降级|上修|下修|CDS|非农|CPI|PCE|PPI|GDP|PMI|EIA|OPEC|SPR|"
    r"美联储|欧央行|欧洲央行|日银|日本央行|央行宣布|财政部|白宫|参议院|众议院)"
)

# 纯价格报点尾缀判断（整条几乎只有行情数据、无因果动词）
PURE_QUOTE_ONLY_RE = re.compile(
    r"(?:报\s*[\d,\.]+|美元/盎司|美元/桶|美元/枚|美元/吨|基点|bp|点[，,。]|%[，,。])"
)


def is_noise_flash(title: str, text: str) -> bool:
    """判断快讯是否属于纯盘口点位播报或收盘行情汇总水文。

    返回 True 表示应拦截（既不触发赛跑，也不写入 corpus_stream.jsonl）。
    """
    t = (title or "").strip()
    b = (text or "").strip()
    if not t and not b:
        return True

    # 1) 尾盘/收盘综述类：一律视为事后行情复盘水文，无条件拦截
    for s in (b, t):
        if not s:
            continue
        if CLOSING_WRAP_RE.search(s) or EXTRA_CLOSING_WRAP_RE.search(s):
            return True

    # 1b) 市场开盘/盘初/早盘/午盘多标的涨跌行情速览（除非触发熔断/停牌等硬事故）
    combined = f"{t} {b}".strip()
    for s in (b, t):
        if not s:
            continue
        if MARKET_SESSION_WRAP_RE.search(s):
            if re.search(r"(?:%|涨|跌|点)", combined) and not SESSION_HARD_EVENT_RE.search(combined):
                return True

    # 2) 纯盘口点位/个股报价播报：若缺乏非纯行情基本面事件词，则拦截
    hit_tick = False
    for s in (b, t):
        if not s:
            continue
        if PRICE_TICK_RE.search(s) or EXTRA_PRICE_TICK_RE.search(s) or EXTRA_EQUITY_TICK_RE.search(s):
            hit_tick = True
            break

    if hit_tick:
        # 例外：若同时明确包含实质基本面事件词（财报、违约、CDS、加息、关税等），则放行
        if FUNDAMENTAL_EVENT_RESCUE_RE.search(combined):
            return False
        return True

    # 3) 极短的纯涨跌快报（例如无前缀的“黄金涨1.5%，报3780美元/盎司。”）
    if len(combined) <= 80 and PURE_QUOTE_ONLY_RE.search(combined):
        if re.search(r"(?:日内|短线|现报|盘中|盘前|盘后|收涨|收跌|涨超|跌超|触及|失守|站上)", combined):
            if not FUNDAMENTAL_EVENT_RESCUE_RE.search(combined):
                return True

    return False


def is_digest_or_preview_flash(title: str, text: str) -> bool:
    """判断快讯是否属于每日早餐/要闻汇总/日程提醒类非一手突发事件。

    返回 True 时绝不触发 G1–G4 赛跑（但不妨碍作为非水文摘要进入同源语料流）。
    """
    for s in ((title or "").strip(), (text or "").strip()):
        if re.search(r"^(?:【)?(?:周[一二三四五六日]|星期[一二三四五六日])?(?:美股)?(?:盘前|早盘)(?:你需要了解的)?(?:全球)?要闻", s):
            return True
        if s and DIGEST_OR_PREVIEW_RE.search(s):
            return True
    return False


# ---- 2. 宏观日历有效性工具 & Rule 1 常量 ----

INVALID_MACRO_VALUES = {"", "-", "--", "---", "n/a", "na", "null", "none", "待公布", "未公布"}
CORE_MACRO_COUNTRIES = {"美国", "中国", "欧元区", "德国", "法国", "欧洲", "日本"}


def is_valid_macro_value(val: Any) -> bool:
    """判断宏观日历数值字段（actual / forecast / previous）是否为有效非空值。"""
    if val is None:
        return False
    s = str(val).strip()
    return s.lower() not in INVALID_MACRO_VALUES


# ---- 3. Rule 2 核心白名单对象与实质事件动作词 ----

def _compile_token(token: str, ascii_case_sensitive: bool = False) -> Pattern[str]:
    """为中英文 token 构造精确匹配正则；纯 ASCII 词强制使用字母数字边界，防止子串误伤。"""
    esc = re.escape(token)
    if token.isascii():
        flags = 0 if ascii_case_sensitive else re.IGNORECASE
        return re.compile(rf"(?<![A-Za-z0-9]){esc}(?![A-Za-z0-9])", flags)
    return re.compile(esc)


# (标准标签, 匹配正则列表)
WHITELIST_ENTITY_SPECS: List[Tuple[str, List[Pattern[str]]]] = [
    ("美联储", [_compile_token("美联储"), _compile_token("FOMC", True), _compile_token("Fed", True)]),
    ("沃什", [_compile_token("沃什"), _compile_token("Warsh")]),
    ("Powell", [_compile_token("Powell"), _compile_token("鲍威尔")]),
    ("CPI", [_compile_token("CPI", True)]),
    ("PCE", [_compile_token("PCE", True)]),
    ("非农", [_compile_token("非农")]),
    ("甲骨文", [_compile_token("甲骨文"), _compile_token("Oracle"), _compile_token("ORCL", True)]),
    ("美光", [_compile_token("美光"), _compile_token("Micron")]),
    ("英伟达", [_compile_token("英伟达"), _compile_token("NVIDIA"), _compile_token("NVDA", True)]),
    ("博通", [_compile_token("博通"), _compile_token("Broadcom"), _compile_token("AVGO", True)]),
    ("OpenAI", [_compile_token("OpenAI")]),
    ("Anthropic", [_compile_token("Anthropic")]),
    ("CoreWeave", [_compile_token("CoreWeave"), _compile_token("CRWV", True)]),
    ("戴尔", [_compile_token("戴尔"), _compile_token("Dell")]),
    ("软银", [_compile_token("软银"), _compile_token("SoftBank")]),
    ("华为", [
        re.compile(r"华为.{0,14}(?:昇腾|芯片|算力|海思|麒麟|财报|营收|净利润|制裁|实体清单|出口管制|禁令|晶圆|光刻|代工|AI)"),
        re.compile(r"(?:昇腾|AI芯片|算力|实体清单|出口管制|制裁|芯片禁令).{0,20}华为"),
    ]),
    ("昇腾", [_compile_token("昇腾"), _compile_token("Ascend")]),
    ("中芯", [_compile_token("中芯"), _compile_token("SMIC", True)]),
    ("ASML", [_compile_token("ASML", True), _compile_token("阿斯麦")]),
    ("法国预算", [
        re.compile(r"法国.{0,12}(?:预算|不信任投票|赤字|主权评级|主权债|财政法案|财案|49\.3)"),
        _compile_token("法国预算"),
    ]),
    ("欧央行", [_compile_token("欧央行"), _compile_token("欧洲央行"), _compile_token("ECB", True)]),
    ("日银", [_compile_token("日银"), _compile_token("日本央行"), _compile_token("BOJ", True)]),
    ("OPEC", [_compile_token("OPEC", True), _compile_token("欧佩克")]),
    ("SPR", [_compile_token("SPR", True), _compile_token("战略石油储备")]),
    ("特朗普关税", [re.compile(r"特朗普.{0,20}关税"), _compile_token("特朗普关税"), _compile_token("对等关税")]),
    ("出口管制", [_compile_token("出口管制"), _compile_token("出口限制"), _compile_token("芯片禁令")]),
    ("BIS", [_compile_token("BIS", True), _compile_token("美商务部工业与安全局")]),
    ("霍尔木兹海峡", [_compile_token("霍尔木兹海峡"), _compile_token("霍尔木兹")]),
    ("红海航运", [_compile_token("红海"), _compile_token("曼德海峡"), _compile_token("苏伊士运河")]),
    ("油轮航运", [_compile_token("油轮"), _compile_token("原油运输")]),
    ("伊朗地缘", [_compile_token("伊朗")]),
    ("铜冶炼", [_compile_token("铜冶炼"), _compile_token("精炼铜")]),
]

# 实质事件动作词（保持与需求清单严格对齐，并补充极少量高频同义词）
SUBSTANTIVE_ACTION_SPECS: List[Tuple[str, Pattern[str]]] = [
    ("财报", _compile_token("财报")),
    ("营收", _compile_token("营收")),
    ("指引", _compile_token("指引")),
    ("资本开支", re.compile(r"(?:资本开支|(?<![A-Za-z0-9])CapEx(?![A-Za-z0-9]))", re.IGNORECASE)),
    ("业绩", _compile_token("业绩")),
    ("加息", _compile_token("加息")),
    ("降息", _compile_token("降息")),
    ("暂停", _compile_token("暂停")),
    ("停工", re.compile(r"(?:停工|停产|停货)")),
    ("停摆", _compile_token("停摆")),
    ("违约", _compile_token("违约")),
    ("CDS", _compile_token("CDS", True)),
    ("关税", _compile_token("关税")),
    ("制裁", _compile_token("制裁")),
    ("禁令", _compile_token("禁令")),
    ("批准", _compile_token("批准")),
    ("通过", _compile_token("通过")),
    ("裁员", _compile_token("裁员")),
    ("发行", _compile_token("发行")),
    ("回购", _compile_token("回购")),
    ("供股", _compile_token("供股")),
    ("暴跌", _compile_token("暴跌")),
    ("暴涨", _compile_token("暴涨")),
    ("飙升", _compile_token("飙升")),
    ("重挫", _compile_token("重挫")),
    ("发布", _compile_token("发布")),
    ("上修", _compile_token("上修")),
    ("下修", _compile_token("下修")),
    ("遭袭", re.compile(r"(?:遭袭|袭击|遇袭|袭船|封锁|扣押)")),
    ("减产", re.compile(r"(?:减产|限产|联合减产)")),
    ("停火", re.compile(r"(?:停火|开火|空袭|导弹)")),
]

# 特朗普关税专用动作动词（避免“某分析师点评特朗普关税”纯观点水文误触发）
TARIFF_CONCRETE_VERB_RE = re.compile(
    r"(?:加征|征收|实施|上调|提高|宣布|签署|推迟|暂停|豁免|取消|升级|生效|落地|威胁|征收|下调|降至)"
)


# ---- 4. 动态慢层/活跃预期节点目录与别名映射 ----

# 极易在普通财经文本中产生误报的过短/过泛裸节点名，强制仅走精确别名匹配
UNSAFE_BARE_NODE_NAMES: Set[str] = {
    "美元",
    "Meta",
    "基差",
    "铜",
    "铀",
    "柴油",
    "农产品",
    "数据中心",  # 仍走 curated alias（含“数据中心”但规范化统一管理）
}

# 慢层标准节点名 -> 高精度中英文别名列表（覆盖全部 53 个活跃预期节点及核心慢层对象）
CURATED_NODE_ALIASES: Dict[str, List[str]] = {
    # --- 活跃预期节点（graph/50_recent/expectations/）---
    "AI相关企业CDS": ["AI相关企业CDS", "甲骨文CDS", "CoreWeave CDS", "甲骨文5年期CDS", "CoreWeave 5年期CDS"],
    "ASML": ["ASML", "阿斯麦", "EUV光刻机", "DUV光刻机"],
    "Alphabet": ["Alphabet", "谷歌", "Google", "GOOGL", "GOOG"],
    "A股市场": ["A股", "沪深300", "上证指数", "深证成指", "创业板指", "科创50"],
    "CoreWeave": ["CoreWeave", "CRWV"],
    "GPU与AI加速器": ["GPU", "AI芯片", "AI加速器", "Blackwell", "Rubin", "昇腾", "H200", "B200", "GB200", "GB300", "MI300", "MI350"],
    "HBM与存储芯片": ["HBM", "HBM3E", "HBM4", "存储芯片", "DRAM", "NAND", "美光", "Micron", "SK海力士", "海力士", "长鑫存储"],
    "Meta": ["Meta", "扎克伯格"],
    "NVIDIA": ["NVIDIA", "NVDA", "英伟达", "黄仁勋"],
    "主动权益公募基金": ["公募基金", "主动权益"],
    "主权信用风险与CDS": ["主权信用", "主权评级", "主权CDS", "主权违约", "法国主权债", "法国预算", "法债", "欧债"],
    "云服务与超大规模云厂商": ["云厂商", "云计算", "超大规模云", "Hyperscaler", "AWS", "Azure", "Google Cloud", "OCI", "云资本开支"],
    "人工智能算力": ["AI算力", "人工智能算力", "算力需求", "算力租赁", "算力集群", "算力资本开支", "算力过剩", "算力短缺", "新云"],
    "供应商融资的信用风险传递": ["供应商融资", "循环融资", "卖方信贷"],
    "保险资金与长期资金": ["险资", "保险资金", "长期资金入市"],
    "债务上限与政府停摆": ["债务上限", "政府停摆", "政府关门", "拨款法案", "临时拨款", "预算拨款"],
    "出口管制与技术限制": ["出口管制", "出口限制", "实体清单", "技术封锁", "芯片禁令", "半导体禁令", "BIS"],
    "半导体设备与材料": ["半导体设备", "光刻机", "刻蚀机", "晶圆设备", "应用材料", "泛林", "科磊", "东京电子"],
    "原油与Brent/WTI": ["原油", "油价", "布伦特", "Brent", "WTI", "OPEC", "欧佩克", "页岩油", "霍尔木兹海峡", "油轮", "红海"],
    "商业银行业": ["商业银行", "地区银行", "银行业", "硅谷银行", "净息差", "存款外流"],
    "央行可信度": ["央行可信度", "央行独立性", "美联储独立性", "沃什", "Warsh", "鲍威尔", "Powell"],
    "央行购金与黄金需求结构": ["央行购金", "黄金储备", "增持黄金"],
    "央行资产负债表": ["央行资产负债表", "美联储资产负债表", "缩表", "扩表", "准备金管理购债", "RMP"],
    "战略储备与能源安全": ["战略石油储备", "战略储备", "SPR", "能源安全", "霍尔木兹"],
    "房地产开发与物业": ["房地产开发", "房企", "商品房销售", "楼市", "保交楼"],
    "房地产开发的现金流循环": ["房企现金流", "房企债务", "房企违约", "土地出让"],
    "收益率曲线": ["收益率曲线", "美债收益率", "10年期美债", "2年期美债", "30年期美债", "美债拍卖", "熊陡", "牛陡"],
    "政策利率与目标区间": ["政策利率", "联邦基金利率", "利率决议", "加息", "降息", "点阵图", "FOMC", "美联储", "欧央行", "欧洲央行", "日银", "日本央行", "英国央行", "LPR"],
    "数据中心": ["数据中心", "智算中心", "AIDC", "液冷", "算力园区"],
    "数据中心项目融资的租户信用传递": ["数据中心融资", "数据中心租约", "租约履约", "项目融资"],
    "标普500与等权指数": ["标普500", "S&P 500", "SPX", "等权指数"],
    "模型效率、推理成本与总算力需求": ["推理成本", "模型效率", "Token消耗", "DeepSeek", "OpenAI", "Anthropic", "Claude", "Gemini", "大模型"],
    "比特币": ["比特币", "BTC", "Bitcoin"],
    "比特币密码安全与升级重定价": ["量子计算", "后量子", "比特币升级"],
    "甲骨文": ["甲骨文", "Oracle", "ORCL"],
    "电力、电网与发电容量": ["电网", "发电容量", "电力缺口", "核电", "燃气轮机", "变压器", "配网", "电力需求"],
    "白银与贵金属": ["白银", "贵金属", "银价", "现货白银", "COMEX白银"],
    "红利资产与高股息指数": ["红利资产", "高股息", "红利ETF", "红利指数"],
    "纳斯达克100指数": ["纳斯达克100", "纳指100", "NDX", "QQQ"],
    "美元": ["美元指数", "DXY", "美元汇率", "美元走强", "美元走弱", "强势美元", "弱势美元", "美元流动性"],
    "美元主导地位的形成与维持": ["美元霸权", "去美元化", "美元主导地位", "储备货币"],
    "美国劳动力市场与非农就业": ["非农", "非农就业", "初请失业金", "续请失业金", "失业率", "JOLTS", "ADP", "美国劳动力市场", "薪资增速"],
    "美国国会与行政部门": ["美国国会", "参议院", "众议院", "白宫", "特朗普政府", "贝森特", "Bessent"],
    "联邦基金期货": ["联邦基金期货", "FedWatch", "美联储观察", "降息概率", "加息概率"],
    "融资流动性": ["融资流动性", "SOFR", "SRF", "回购利率", "资金面紧张", "美元荒"],
    "融资融券与借券成本": ["融资融券", "两融余额", "融券", "借券成本"],
    "财政赤字与初级赤字": ["财政赤字", "赤字率", "财政扩张", "财政政策", "预算赤字", "特别国债"],
    "财政部一般账户TGA": ["财政部一般账户", "美国财政部一般账户", "TGA账户", "TGA余额"],
    "费城半导体指数SOX": ["费城半导体", "SOX", "半导体指数"],
    "通货膨胀": ["通胀", "通货膨胀", "CPI", "PCE", "PPI", "核心通胀", "再通胀", "通胀预期"],
    "量化紧缩QT": ["量化紧缩", "QT", "缩表"],
    "铜与工业金属": ["铜价", "伦铜", "沪铜", "LME铜", "COMEX铜", "铜期货", "期铜", "铜矿", "精炼铜", "工业金属", "铜冶炼"],
    "黄金": ["黄金", "金价", "COMEX金", "现货金", "GLD"],
    # --- 高频非预期慢层核心节点（丰富 candidate_nodes 召回）---
    "博通": ["博通", "Broadcom", "AVGO"],
    "Micron": ["美光", "Micron"],
    "戴尔": ["戴尔", "Dell"],
    "软银": ["软银", "SoftBank"],
    "OpenAI": ["OpenAI", "ChatGPT"],
    "Anthropic": ["Anthropic", "Claude"],
    "国产算力": ["国产算力", "华为昇腾", "昇腾", "寒武纪", "海光信息"],
    "中芯国际": ["中芯国际", "中芯", "SMIC"],
    "TSMC": ["台积电", "TSMC", "TSM"],
    "AMD": ["AMD", "超威半导体"],
    "Microsoft": ["微软", "Microsoft", "MSFT"],
    "Amazon": ["亚马逊", "Amazon", "AMZN"],
    "Apple": ["苹果", "Apple", "AAPL"],
    "Tesla": ["特斯拉", "Tesla", "TSLA"],
    "SK hynix": ["SK海力士", "海力士", "SK hynix"],
    "Samsung Electronics": ["三星电子", "Samsung"],
    "美联储与FOMC": ["美联储", "FOMC", "鲍威尔", "Powell", "沃什", "Warsh"],
    "欧洲央行与欧元区成员国": ["欧央行", "欧洲央行", "ECB", "拉加德"],
    "日本银行与YCC": ["日银", "日本央行", "BOJ", "植田和男", "YCC"],
    "中国人民银行": ["中国央行", "中国人民银行", "人民银行", "潘功胜"],
    "法国主权债": ["法国国债", "法债", "法国预算", "法国主权债", "OAT"],
    "OPEC与闲置产能": ["OPEC", "OPEC+", "欧佩克"],
    "人民币与离岸人民币": ["人民币", "离岸人民币", "在岸人民币", "CNH", "CNY"],
    "日元": ["日元", "美元兑日元", "USDJPY"],
    "欧元与欧元体系": ["欧元", "欧元区"],
    "美国国债": ["美国国债", "美债", "UST"],
    "信用违约互换CDS": ["CDS", "信用违约互换"],
    "高收益债": ["高收益债", "垃圾债", "无担保债"],
    "中国物价与外贸基本面": ["中国CPI", "中国PPI", "社融", "社会融资规模", "M2", "新增人民币贷款", "中国出口", "中国进口", "中国PMI"],
    "欧元区通胀与工业景气": ["欧元区CPI", "欧元区通胀", "欧元区PMI", "德国PMI", "德国CPI", "法国CPI"],
    "定制AI芯片与ASIC": ["ASIC", "定制AI芯片", "TPU", "Trainium"],
    "IMF、世界银行与BIS": ["IMF", "国际货币基金组织", "世界银行", "BIS"],
    "铀": ["铀矿", "铀价", "氧化铀", "浓缩铀", "核燃料"],
    "柴油": ["柴油裂解价差", "柴油库存", "馏分油", "柴油价格"],
    "农产品": ["大豆期货", "玉米期货", "小麦期货", "农产品价格", "粮食出口"],
}

# 短大写英文缩写（需要区分大小写 + 边界匹配，防止误伤普通英文单词）
CASE_SENSITIVE_ASCII_TOKENS: Set[str] = {
    "ASML", "GOOG", "GOOGL", "CRWV", "GPU", "HBM", "DRAM", "NAND", "NVDA",
    "AWS", "OCI", "BIS", "WTI", "OPEC", "RMP", "SPR", "FOMC", "LPR", "AIDC",
    "SPX", "BTC", "ORCL", "NDX", "QQQ", "DXY", "JOLTS", "ADP", "SOFR", "SRF",
    "TGA", "SOX", "CPI", "PCE", "PPI", "QT", "QE", "GLD", "AVGO", "SMIC",
    "TSMC", "TSM", "AMD", "MSFT", "AMZN", "AAPL", "TSLA", "ECB", "BOJ",
    "YCC", "OAT", "CNH", "CNY", "USDJPY", "UST", "CDS", "ASIC", "TPU", "IMF",
    "AI", "Meta", "Muse",
}

INACTIVE_EXPECTATION_STATUSES = {"已上修", "已下修", "已失效", "已过期", "已兑现", "已证伪", "历史"}


@dataclass
class TriggerDecision:
    """单条快讯或宏观日历条目的闸门评估结果。"""
    triggered: bool
    rule: str  # "rule1_macro" | "rule2_whitelist" | "rule3_node_hit" | "noise_filtered" | "digest_or_preview" | "below_threshold"
    trigger_reason: str = ""
    candidate_nodes: List[str] = field(default_factory=list)
    active_expectation_hits: List[str] = field(default_factory=list)
    is_noise: bool = False


class NodeCatalog:
    """动态加载 catalog_index.json 与 graph/50_recent/expectations/ 的慢层节点匹配器。"""

    def __init__(
        self,
        catalog_path: Optional[pathlib.Path] = None,
        expectations_dir: Optional[pathlib.Path] = None,
    ) -> None:
        self.catalog_path = catalog_path or (schemas.GRAPH_ROOT / "00_start" / "catalog_index.json")
        self.expectations_dir = expectations_dir or (schemas.RECENT_GRAPH_ROOT / "expectations")
        self.all_nodes: Set[str] = set()
        self.active_expectation_nodes: Set[str] = set()
        self._node_patterns: Dict[str, List[Pattern[str]]] = {}
        self._last_mtime_sig: Tuple[float, float, int] = (0.0, 0.0, 0)
        self.reload()

    def _compute_mtime_sig(self) -> Tuple[float, float, int]:
        cat_mt = self.catalog_path.stat().st_mtime if self.catalog_path.exists() else 0.0
        exp_mt = 0.0
        exp_cnt = 0
        if self.expectations_dir.exists():
            exp_mt = self.expectations_dir.stat().st_mtime
            for p in self.expectations_dir.glob("*.jsonl"):
                exp_cnt += 1
                try:
                    mt = p.stat().st_mtime
                    if mt > exp_mt:
                        exp_mt = mt
                except OSError:
                    pass
        return (cat_mt, exp_mt, exp_cnt)

    def reload_if_changed(self) -> bool:
        """若 catalog_index.json 或 expectations/ 目录发生变更（例如管线B更新后），热重载节点目录。"""
        sig = self._compute_mtime_sig()
        if sig != self._last_mtime_sig:
            self.reload()
            return True
        return False

    def reload(self) -> None:
        self.all_nodes.clear()
        self.active_expectation_nodes.clear()
        self._node_patterns.clear()

        # 1) 从 catalog_index.json 动态加载全部慢层概念与机制节点名
        if self.catalog_path.exists():
            try:
                data = json.loads(self.catalog_path.read_text(encoding="utf-8"))
                for section in ("concepts", "mechanisms"):
                    for grp in data.get(section, []) or []:
                        for item in grp.get("items", []) or []:
                            name = (item.get("name") or "").strip()
                            if name:
                                self.all_nodes.add(name)
            except Exception:
                pass

        # 2) 从 graph/50_recent/expectations/*.jsonl 动态加载活跃预期节点
        if self.expectations_dir.exists():
            for p in sorted(self.expectations_dir.glob("*.jsonl")):
                found_active = False
                try:
                    for raw_line in p.read_text(encoding="utf-8").splitlines():
                        line = raw_line.strip()
                        if not line:
                            continue
                        obj = json.loads(line)
                        status = str(obj.get("status") or "活跃").strip()
                        if status not in INACTIVE_EXPECTATION_STATUSES:
                            node_name = str(obj.get("node") or p.stem).replace("／", "/").strip()
                            if node_name:
                                self.active_expectation_nodes.add(node_name)
                                self.all_nodes.add(node_name)
                                found_active = True
                except Exception:
                    pass
                if not found_active:
                    # 若文件解析异常但非空，兜底保留文件名映射
                    fallback = p.stem.replace("／", "/").strip()
                    if fallback and p.stat().st_size > 0:
                        self.active_expectation_nodes.add(fallback)
                        self.all_nodes.add(fallback)

        # 3) 为所有节点编译高精度匹配正则
        for node in sorted(self.all_nodes):
            tokens: List[str] = []
            if node in CURATED_NODE_ALIASES:
                tokens.extend(CURATED_NODE_ALIASES[node])
            if node not in UNSAFE_BARE_NODE_NAMES:
                tokens.append(node)
                # 对未在手工别名表中的新节点，提取长度 >= 3 的中文子词提升动态召回
                if node not in CURATED_NODE_ALIASES:
                    for part in re.split(r"[与、/／]", node):
                        part = part.strip()
                        if part and part != node and part not in UNSAFE_BARE_NODE_NAMES:
                            if (not part.isascii() and len(part) >= 3) or (part.isascii() and len(part) >= 4):
                                tokens.append(part)

            patterns: List[Pattern[str]] = []
            seen_tok: Set[str] = set()
            for tok in tokens:
                if not tok or tok in seen_tok:
                    continue
                seen_tok.add(tok)
                cs = tok in CASE_SENSITIVE_ASCII_TOKENS
                patterns.append(_compile_token(tok, ascii_case_sensitive=cs))
            # 补充跨词组合正则（例如 AI/算力/甲骨文 + CDS；财政部 TGA 避开 TGA 游戏颁奖典礼）
            if node == "AI相关企业CDS":
                patterns.append(re.compile(r"(?:AI|算力|云|甲骨文|Oracle|CoreWeave|数据中心).{0,24}(?<![A-Za-z0-9])CDS(?![A-Za-z0-9])", re.IGNORECASE))
                patterns.append(re.compile(r"(?<![A-Za-z0-9])CDS(?![A-Za-z0-9]).{0,20}(?:AI|算力|甲骨文|Oracle|CoreWeave|数据中心)", re.IGNORECASE))
            elif node == "财政部一般账户TGA":
                patterns.append(
                    re.compile(r"(?<!年度)(?<!游戏)(?<![A-Za-z0-9])TGA(?![A-Za-z0-9])(?!\s*(?:颁奖|游戏|年度|提名|典礼))")
                )
            if patterns:
                self._node_patterns[node] = patterns
        self._last_mtime_sig = self._compute_mtime_sig()

    def match(self, text: str, country: str = "") -> Tuple[List[str], List[str]]:
        """返回 (candidate_nodes, active_expectation_hits)，活跃预期节点排在前面。"""
        if not text:
            return [], []

        active_hits: List[str] = []
        other_hits: List[str] = []

        for node, patterns in self._node_patterns.items():
            if any(pat.search(text) for pat in patterns):
                if node in self.active_expectation_nodes:
                    active_hits.append(node)
                else:
                    other_hits.append(node)

        # 宏观国别 + 指标联合增强（确保美/中/欧/日宏观数据精准映射到对应慢层节点）
        if country:
            extra_nodes: List[str] = []
            if country == "美国":
                if re.search(r"(?:非农|失业|就业|薪资|JOLTS|ADP)", text, re.I):
                    extra_nodes.append("美国劳动力市场与非农就业")
                if re.search(r"(?:CPI|PCE|PPI|通胀|物价)", text, re.I):
                    extra_nodes.extend(["通货膨胀", "政策利率与目标区间"])
                if re.search(r"(?:利率决议|联邦基金|美联储|FOMC)", text, re.I):
                    extra_nodes.extend(["政策利率与目标区间", "美联储与FOMC"])
                if re.search(r"(?:国债|拍卖|收益率)", text, re.I):
                    extra_nodes.append("收益率曲线")
                if re.search(r"(?:EIA|原油库存|战略石油储备)", text, re.I):
                    extra_nodes.append("原油与Brent/WTI")
            elif country == "中国":
                if re.search(r"(?:CPI|PPI|社融|社会融资|M2|贷款|出口|进口|贸易|PMI|GDP|外储)", text, re.I):
                    extra_nodes.append("中国物价与外贸基本面")
                if re.search(r"(?:LPR|MLF|降准|降息|央行)", text, re.I):
                    extra_nodes.extend(["政策利率与目标区间", "中国人民银行"])
            elif country in {"欧元区", "德国", "法国", "欧洲"}:
                if re.search(r"(?:CPI|HICP|通胀|PMI|工业|GDP|ZEW)", text, re.I):
                    extra_nodes.append("欧元区通胀与工业景气")
                if country == "法国" and re.search(r"(?:预算|赤字|国债|财政)", text, re.I):
                    extra_nodes.extend(["主权信用风险与CDS", "法国主权债"])
                if re.search(r"(?:利率|央行|ECB)", text, re.I):
                    extra_nodes.extend(["政策利率与目标区间", "欧洲央行与欧元区成员国"])
            elif country == "日本":
                if re.search(r"(?:利率|央行|BOJ|CPI|通胀)", text, re.I):
                    extra_nodes.extend(["政策利率与目标区间", "日本银行与YCC", "日元"])

            for en in extra_nodes:
                if en in self.all_nodes or not self.all_nodes:
                    if en in self.active_expectation_nodes:
                        if en not in active_hits:
                            active_hits.append(en)
                    elif en not in other_hits and en not in active_hits:
                        other_hits.append(en)

        candidate_nodes = active_hits + other_hits
        return candidate_nodes, active_hits


# ---- 5. 三层高冲击触发评估函数 ----

def _match_whitelist_rule2(text: str) -> Optional[Tuple[str, str]]:
    """检查是否命中 Rule 2（核心白名单对象 + 实质事件动作词），返回 (entity, action) 或 None。"""
    matched_entities: List[str] = []
    for label, pats in WHITELIST_ENTITY_SPECS:
        if any(p.search(text) for p in pats):
            matched_entities.append(label)
    if not matched_entities:
        return None

    matched_actions: List[str] = []
    for alabel, apat in SUBSTANTIVE_ACTION_SPECS:
        if apat.search(text):
            matched_actions.append(alabel)
    if not matched_actions:
        return None

    # 防自触发校验：例如仅“特朗普关税”+“关税”且缺乏明确政策动作动词时，不误把观点文章当硬触发
    for ent in matched_entities:
        for act in matched_actions:
            if ent == "特朗普关税" and act == "关税":
                if TARIFF_CONCRETE_VERB_RE.search(text):
                    return ent, act
                continue
            if ent == "出口管制" and act == "禁令":
                # 若是具体禁令动作，仍属实质事件
                return ent, act
            return ent, act

    return None


def evaluate_macro_trigger(item: Dict[str, Any], catalog: NodeCatalog) -> TriggerDecision:
    """Rule 1（宏观日历硬触发）：star >= 3 且 actual 刚落地非空，且有 forecast 或属美/中/欧/日核心宏观指标。"""
    star = int(item.get("star") or item.get("importance") or 0)
    country = str(item.get("country") or "").strip()
    title = str(item.get("title") or "").strip()
    actual = item.get("actual")
    forecast = item.get("forecast")

    actual_ok = is_valid_macro_value(actual)
    forecast_ok = is_valid_macro_value(forecast)
    is_core_country = country in CORE_MACRO_COUNTRIES

    cand_nodes, active_hits = catalog.match(f"{country} {title}", country=country)

    if star >= 3 and actual_ok and (forecast_ok or is_core_country):
        reason = f"calendar_star>={star}:{country}" if country else f"calendar_star>={star}"
        return TriggerDecision(
            triggered=True,
            rule="rule1_macro",
            trigger_reason=reason,
            candidate_nodes=cand_nodes,
            active_expectation_hits=active_hits,
            is_noise=False,
        )

    return TriggerDecision(
        triggered=False,
        rule="below_threshold",
        trigger_reason="",
        candidate_nodes=cand_nodes,
        active_expectation_hits=active_hits,
        is_noise=False,
    )


def evaluate_flash_trigger(
    title: str,
    body: str,
    score: int,
    catalog: NodeCatalog,
) -> TriggerDecision:
    """对实时快讯依次执行水文过滤 -> Rule 2（核心白名单）-> Rule 3（高分 + 活跃预期节点共现）。"""
    if is_noise_flash(title, body):
        return TriggerDecision(
            triggered=False,
            rule="noise_filtered",
            trigger_reason="",
            candidate_nodes=[],
            active_expectation_hits=[],
            is_noise=True,
        )

    full_text = f"{title or ''}\n{body or ''}".strip()
    cand_nodes, active_hits = catalog.match(full_text)

    # 每日早餐/要闻汇总/日程前瞻提醒：非一手突发事件，严禁触发 G1–G4 赛跑
    if is_digest_or_preview_flash(title, body):
        return TriggerDecision(
            triggered=False,
            rule="digest_or_preview",
            trigger_reason="",
            candidate_nodes=cand_nodes,
            active_expectation_hits=active_hits,
            is_noise=False,
        )

    # Rule 2：核心白名单对象 + 实质事件动作词
    r2 = _match_whitelist_rule2(full_text)
    if r2 is not None:
        ent, act = r2
        return TriggerDecision(
            triggered=True,
            rule="rule2_whitelist",
            trigger_reason=f"whitelist:{ent}+{act}",
            candidate_nodes=cand_nodes,
            active_expectation_hits=active_hits,
            is_noise=False,
        )

    # Rule 3：见闻标红重要快讯（score >= 2）且命中至少 1 个活跃预期节点
    if int(score or 0) >= 2 and active_hits:
        return TriggerDecision(
            triggered=True,
            rule="rule3_node_hit",
            trigger_reason=f"node_hit:{','.join(active_hits[:3])}",
            candidate_nodes=cand_nodes,
            active_expectation_hits=active_hits,
            is_noise=False,
        )

    return TriggerDecision(
        triggered=False,
        rule="below_threshold",
        trigger_reason="",
        candidate_nodes=cand_nodes,
        active_expectation_hits=active_hits,
        is_noise=False,
    )
