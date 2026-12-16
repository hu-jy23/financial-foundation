"""轻量 Agent 触发把关器（deepseek-flash，~0.9s）：
结合项目共识标准对通过代码初筛的候选快讯做一手突发事件二分类把关，
根治“午间收评 / 券商策略晨报误触”与“突发地缘能源漏网”两类规则盲区。
"""
from __future__ import annotations

import json
import pathlib
import re
import sys
import time
from typing import Any, Dict, Optional

import requests

_WATCHER_DIR = pathlib.Path(__file__).resolve().parent
_LIVE_EVAL_ROOT = _WATCHER_DIR.parent
if str(_LIVE_EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(_LIVE_EVAL_ROOT))

import schemas  # type: ignore  # noqa: E402

DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
GATE_MODEL = "deepseek-v4-pro"

GATE_SYSTEM_PROMPT = """你是量化宏观与跨资产事件驱动交易系统的“实时突发事件把关员”。
你的唯一职责：判断一条刚到达的财经快讯，是否值得立即拉起 12 路 AI 研究员并发做真金白银的交易研判评测。

【必须放行（trigger: true）的一手突发硬事件】
1. 宏观与央行：美联储/欧央行/日银/中国央行/财政部的一手政策决议、官员关键表态、流动性操作（RMP/QT/回购）、重要经济数据或预算/拨款/停摆进展；
2. 核心公司与 AI 产业：美股/全球核心科技与信用主体（英伟达、甲骨文、美光、博通、CoreWeave、戴尔、软银、OpenAI、Anthropic、华为昇腾、ASML、台积电、超大规模云厂商等）的一手财报、指引修订、融资/发债/CDS/违约、算力交付、重大产品发布或监管裁决；
3. 地缘能源与航运供给：霍尔木兹海峡/红海油轮遭袭、中东/俄乌局势突变、OPEC/SPR 变动、关税/出口管制/BIS 制裁升级；
4. 行业级供给与价格冲击：主流大宗/工业品联合减产或停产（如中国主流铜冶炼厂联合减产 10%）、重大行业监管新规（如地产/红利/电力政策突变）。

【必须坚决拦截（trigger: false）的噪音与非一手内容】
1. 盘面综述与行情播报：午间收评、尾盘综述、早评、午评、整点回顾、指数/板块涨跌汇总、单纯点位播报；
2. 卖方策略与泛泛观点：券商/机构晨报观点、年度/跨年配置建议（如“机构：A股跨年行情有望平稳展开”“理财机构布局2027”）、无新事实支撑的宏观评论；
3. 日常社会与非交易事件：气象预警、自然灾害/地震（除非直接摧毁核心能源/半导体产能）、普通娱乐/体育/司法个案、常规外交礼节性会晤、小市值非核心公司琐事；
4. 事后汇总与提醒：每日早报/早餐汇总、日程前瞻提醒。

只输出一个严格合法的 JSON 对象（不要任何多余文字）：
{"trigger": true或false, "category": "macro|company_ai|geopolitics|supply|noise", "reason": "不超过25字的一句话判断理由"}"""


def _parse_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        return value.strip().lower() == "true"
    raise ValueError("invalid trigger boolean")


def judge_flash_with_agent(
    title: str,
    body: str,
    *,
    score: int = 0,
    rule_hint: str = "",
    candidate_nodes: Optional[list] = None,
    timeout_sec: float = 12.0,
) -> Dict[str, Any]:
    """调用 deepseek-flash（关闭思考模式，~0.9s）对单条候选快讯做二分类把关。

    若 API 不可用或解析失败，返回 {"ok": False, "trigger": None, ...} 供调用方记录 gate_error 并拒绝触发。
    """
    t0 = time.monotonic()
    try:
        api_key = schemas.load_secret("Deepseek.txt", "DEEPSEEK_API_KEY")
    except Exception as exc:
        return {"ok": False, "trigger": None, "reason": f"no_key:{exc}", "latency_sec": round(time.monotonic() - t0, 3)}

    nodes_str = "、".join(candidate_nodes or []) or "无"
    user_msg = (
        f"标题：{title.strip()}\n"
        f"正文：{body.strip()[:600]}\n"
        f"参考信号：见闻星级/标红score={score}；代码初筛={rule_hint or '候选'}；关联图谱节点={nodes_str}"
    )
    payload = {
        "model": GATE_MODEL,
        "messages": [
            {"role": "system", "content": GATE_SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
        "thinking": {"type": "disabled"},
        "temperature": 0.0,
        "max_tokens": 120,
        "stream": False,
    }
    try:
        resp = requests.post(
            DEEPSEEK_URL,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=timeout_sec,
        )
        if resp.status_code != 200:
            return {
                "ok": False,
                "trigger": None,
                "reason": f"http_{resp.status_code}",
                "latency_sec": round(time.monotonic() - t0, 3),
            }
        data = resp.json()
        raw = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
        m = re.search(r"\{.*\}", raw, re.S)
        obj = json.loads(m.group(0) if m else raw)
        trig = _parse_bool(obj.get("trigger"))
        return {
            "ok": True,
            "trigger": trig,
            "category": str(obj.get("category") or ""),
            "reason": str(obj.get("reason") or "")[:80],
            "latency_sec": round(time.monotonic() - t0, 3),
        }
    except Exception as exc:
        return {
            "ok": False,
            "trigger": None,
            "reason": f"err:{type(exc).__name__}",
            "latency_sec": round(time.monotonic() - t0, 3),
        }
