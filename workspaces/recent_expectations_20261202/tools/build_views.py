"""由价格序列和事件记录生成视图：每个节点的 SVG 曲线、md 视图，以及一个 HTML 总览页。

用法（在 wt-recent 根目录，Python 命令前加 PYTHONUTF8=1）：
  python workspaces/recent_expectations_20261202/tools/build_views.py
输入：graph/50_recent/series/*.csv、workspaces/recent_expectations_20261202/jobs/out/days/*.md（其中的 ```jsonl 块）、jobs/move_days.json
输出：graph/50_recent/events/market_days.jsonl（合并后的事件）、graph/50_recent/views/<节点>.svg|.md、graph/50_recent/views/index.html
事件记录是源，视图全部由脚本生成，不手改。
"""
import csv
import datetime
import html
import json
import pathlib
import re
import sys
from urllib.parse import urlparse

ROOT = pathlib.Path(__file__).resolve().parents[3]
SER = ROOT / "graph" / "50_recent" / "series"
EVD = ROOT / "graph" / "50_recent" / "events"
VIEW = ROOT / "graph" / "50_recent" / "views"
JOBS = ROOT / "workspaces" / "recent_expectations_20261202" / "jobs"
START, WSTART, END = "2026-10-01", "2026-11-03", "2026-12-03"

# 节点 -> (图的序列, 模式, 事件匹配用的锚定序列)
NODES = {
    "政策利率与目标区间": (["DFEDTARU", "SOFR"], "level", ["DFEDTARU", "SOFR"]),
    "美联储与FOMC": (["DFEDTARU"], "level", ["DFEDTARU"]),
    "通货膨胀": ([], "level", []),
    "美国国债": (["DGS2", "DGS10"], "level", ["DGS2", "DGS10"]),
    "货币政策冲击的期限结构传导": (["DGS2", "DGS10"], "level", ["DGS2", "DGS10"]),
    "美元": (["DXY"], "level", ["DXY"]),
    "美元指数DXY与广义美元指数": (["DXY"], "level", ["DXY"]),
    "日本银行与YCC": (["USDJPY", "NIKKEI"], "rebase", ["USDJPY", "NIKKEI"]),
    "日元": (["USDJPY"], "level", ["USDJPY"]),
    "欧洲央行与欧元区成员国": (["EURUSD"], "level", ["EURUSD"]),
    "欧元与欧元体系": (["EURUSD"], "level", ["EURUSD"]),
    "中国人民银行": (["USDCNY_YH"], "level", ["USDCNY_YH"]),
    "人民币与离岸人民币": (["USDCNY_YH"], "level", ["USDCNY_YH"]),
    "房地产融资与住房按揭": ([], "level", []),
    "A股市场": (["CSI300"], "level", ["CSI300"]),
    "港股市场": (["HSI"], "level", ["HSI"]),
    "黄金": (["GOLD_FUT"], "level", ["GOLD_FUT"]),
    "央行购金与黄金需求结构": (["GOLD_FUT"], "level", ["GOLD_FUT"]),
    "原油与Brent/WTI": (["BRENT_FUT"], "level", ["BRENT_FUT"]),
    "原油供给冲击的宏观传导": (["BRENT_FUT"], "level", ["BRENT_FUT", "BRENT_FRED"]),
    "铜与工业金属": (["COPPER"], "level", ["COPPER"]),
    "云服务与超大规模云厂商": (["ORCL", "MSFT"], "rebase", ["ORCL", "MSFT"]),
    "GPU与AI加速器": (["NVDA"], "level", ["NVDA"]),
    "HBM与存储芯片": (["MU", "SKH"], "rebase", ["MU", "SKH"]),
    "CoreWeave": (["CRWV"], "level", ["CRWV"]),
    "数据中心": (["CRWV", "ORCL"], "rebase", ["CRWV", "ORCL"]),
    "AI相关企业CDS": (["ORCL", "CRWV"], "rebase", ["ORCL", "CRWV"]),
    "数据中心项目融资的租户信用传递": (["CRWV", "ORCL"], "rebase", ["CRWV", "ORCL"]),
    "标普500与等权指数": (["SPX", "RSP"], "rebase", ["SPX", "RSP"]),
    "纳斯达克100指数": (["NDX"], "level", ["NDX"]),
    "费城半导体指数SOX": (["SOX"], "level", ["SOX"]),
    "比特币": (["BTC"], "level", ["BTC"]),
    "稳定币": ([], "level", []),
    # Batch 7-10 & 自演化新增节点走势绑定
    "SOFR与担保融资基准": (["SOFR", "IORB"], "level", ["SOFR", "IORB"]),
    "信用利差": (["IG_OAS", "HY_OAS"], "level", ["IG_OAS", "HY_OAS"]),
    "投资级公司债": (["IG_OAS"], "level", ["IG_OAS"]),
    "高收益债": (["HY_OAS"], "level", ["HY_OAS"]),
    "中国国债与政策性金融债": (["CBON"], "level", ["CBON"]),
    "主权信用风险与CDS": (["DGS10"], "level", ["DGS10"]),
    "财政赤字与初级赤字": (["DGS10"], "level", ["DGS10"]),
    "天然气与LNG": (["TTF", "NG_US"], "rebase", ["TTF", "NG_US"]),
    "白银与贵金属": (["SILVER"], "level", ["SILVER"]),
    "铀": (["URA"], "level", ["URA"]),
    "电力、电网与发电容量": (["XLU"], "level", ["XLU"]),
    "铝与电力成本": (["XME"], "level", ["XME"]),
    "煤炭与焦煤": (["XME"], "level", ["XME"]),
    "战略储备与能源安全": (["BRENT_FUT"], "level", ["BRENT_FUT"]),
    "博通": (["AVGO"], "level", ["AVGO"]),
    "定制AI芯片与ASIC": (["AVGO", "NVDA"], "rebase", ["AVGO", "NVDA"]),
    "NVIDIA": (["NVDA"], "level", ["NVDA"]),
    "AMD": (["AMD"], "level", ["AMD"]),
    "Amazon": (["AMZN"], "level", ["AMZN"]),
    "Micron": (["MU"], "level", ["MU"]),
    "甲骨文": (["ORCL"], "level", ["ORCL"]),
    "算力硬件交付与所有权约束": (["NVDA", "CRWV"], "rebase", ["NVDA", "CRWV"]),
    "隐含波动率与实现波动率": (["VIX"], "level", ["VIX"]),
    "趋势跟随与CTA": (["DBMF"], "level", ["DBMF"]),
    "韩国综合股价指数KOSPI": (["KOSPI"], "level", ["KOSPI"]),
    "日经225指数": (["NIKKEI"], "level", ["NIKKEI"]),
    "恒生指数与恒生科技指数": (["HSI"], "level", ["HSI"]),
    "印度Nifty 50指数": (["NIFTY"], "level", ["NIFTY"]),
    "以太坊与智能合约平台": (["ETH"], "level", ["ETH"]),
    "比特币密码安全与升级重定价": (["BTC"], "level", ["BTC"]),
}
# 每个节点的主预期变量：预期曲线只画指标名匹配这个正则的记录
KEY = {"黄金": r"金价.*(目标|预测|均价)", "货币政策冲击的期限结构传导": r"12月加息.*概率", "原油供给冲击的宏观传导": r"Brent.*(均价|价格|目标)",
       "CoreWeave": r"目标价", "HBM与存储芯片": r"目标价", "比特币": r"BTC.*(区间|目标价)", "日本银行与YCC": r"加息.*概率|政策利率",
       "人民币与离岸人民币": r"USD/?CNY|美元兑人民币|汇率", "云服务与超大规模云厂商": r"资本开支", "房地产融资与住房按揭": r"销售.*(增速|面积|额)"}
ALIAS = {"GOLD_FUT": ["黄金", "金价"], "DGS2": ["2年"], "DGS10": ["10年"], "BRENT_FUT": ["Brent", "布伦特", "原油", "油价"],
         "BRENT_FRED": ["Brent", "布伦特", "原油", "油价"], "CRWV": ["CoreWeave"], "MU": ["美光", "Micron"], "SKH": ["海力士"],
         "BTC": ["比特币", "BTC", "Bitcoin"], "USDJPY": ["日元"], "NIKKEI": ["日经"], "USDCNY_YH": ["人民币"],
         "ORCL": ["Oracle", "甲骨文"], "MSFT": ["微软", "Microsoft"]}
NAME = {"BRENT_FRED": "Brent现货", "GOLD_FUT": "COMEX黄金期货", "DGS2": "美国2年期收益率", "DGS10": "美国10年期收益率", "DFEDTARU": "联邦基金目标上限", "SOFR": "SOFR", "IORB": "准备金利率IORB", "BRENT_FUT": "Brent期货", "CRWV": "CoreWeave",
        "NVDA": "NVIDIA", "AVGO": "博通(AVGO)", "AMD": "AMD", "AMZN": "Amazon", "MU": "美光", "SKH": "SK海力士", "BTC": "比特币", "ETH": "以太坊", "USDJPY": "美元兑日元", "NIKKEI": "日经225", "USDCNY_YH": "美元兑人民币",
        "ORCL": "Oracle", "MSFT": "微软", "DXY": "美元指数DXY", "EURUSD": "欧元兑美元", "SPX": "标普500", "RSP": "标普500等权(RSP)",
        "NDX": "纳斯达克100", "SOX": "费城半导体SOX", "COPPER": "COMEX铜期货", "SILVER": "COMEX白银期货", "TTF": "欧洲TTF天然气", "NG_US": "美国天然气期货",
        "URA": "铀矿ETF(URA)", "XLU": "公用事业/电力ETF(XLU)", "XME": "金属矿业ETF(XME)", "VIX": "CBOE VIX", "DBMF": "CTA ETF(DBMF)",
        "KOSPI": "韩国KOSPI", "NIFTY": "印度Nifty 50", "HSI": "恒生指数", "CSI300": "上证综指", "CBON": "中国债券ETF(CBON)",
        "IG_OAS": "美国投资级利差(OAS)", "HY_OAS": "美国高收益利差(OAS)"}
UNIT = {"GOLD_FUT": "美元/盎司", "SILVER": "美元/盎司", "DGS2": "%", "DGS10": "%", "DFEDTARU": "%", "SOFR": "%", "IORB": "%", "IG_OAS": "%", "HY_OAS": "%",
        "BRENT_FUT": "美元/桶", "TTF": "欧元/MWh", "NG_US": "美元/MMBtu", "CRWV": "美元", "NVDA": "美元", "AVGO": "美元", "AMD": "美元", "AMZN": "美元", "MU": "美元", "SKH": "韩元",
        "BTC": "美元", "ETH": "美元", "USDJPY": "日元", "NIKKEI": "点", "USDCNY_YH": "元", "ORCL": "美元", "MSFT": "美元",
        "DXY": "点", "EURUSD": "美元", "SPX": "点", "RSP": "美元", "NDX": "点", "SOX": "点", "COPPER": "美元/磅",
        "URA": "美元", "XLU": "美元", "XME": "美元", "VIX": "点", "DBMF": "美元", "KOSPI": "点", "NIFTY": "点", "HSI": "点", "CSI300": "点", "CBON": "美元"}
BP = {"DGS2", "DGS10", "DFEDTARU", "SOFR", "IORB", "IG_OAS", "HY_OAS"}
OFFICIAL = ("federalreserve.gov", "bls.gov", "bea.gov", "pbc.gov.cn", "boj.or.jp", "sec.gov", "opec.org", "iea.org", "eia.gov", "stats.gov.cn",
            "treasury.gov", "gold.org", "ecb.europa.eu", "bankofengland.co.uk", "investor.", "investors.", "ir.")


def e(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def mdl(pub, url):
    return f"[{pub or '来源'}]({url})" if url else (pub or "")


def hl(pub, url):
    return f'<a href="{e(url)}" target="_blank" rel="noopener">{e(pub or "来源")}</a>' if url else e(pub or "")


def series(sid):
    with (SER / f"{sid}.csv").open(encoding="utf-8") as f:
        r = csv.reader(f); next(r)
        return [(d, float(v)) for d, v in r if START <= d <= END]


_ACTS = {}


def acts_text(kind, name):
    """该任务的搜索和打开动作的参数文本；级别以台账为准：网址没出现在动作里，不算读过。"""
    key = (kind, name)
    if key not in _ACTS:
        p = JOBS / "out" / kind / f"{name}.md.events.jsonl"
        a = []
        if p.exists():
            for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    ev = json.loads(line)
                except Exception:
                    continue
                it = ev.get("item") or {}
                if ev.get("type") != "item.completed":
                    continue
                if it.get("type") == "web_search":
                    act = it.get("action") or {}
                    if act.get("type") == "open_page" and act.get("url"):
                        a.append(act["url"])  # 明确的打开动作
                    for r in it.get("results") or []:  # 被浏览的页面：ref_id 含 view，带网址和行数
                        if "view" in str(r.get("ref_id", "")) and r.get("url"):
                            a.append(r["url"])
                elif it.get("type") == "mcp_tool_call":
                    a.append(json.dumps(it.get("arguments") or {}, ensure_ascii=False))  # 只取调用参数，不取结果
        _ACTS[key] = "\n".join(a)
    return _ACTS[key]


def load_events():
    evs, bad = [], 0
    for p in sorted((JOBS / "out" / "days").glob("*.md")):
        t = p.read_text(encoding="utf-8") if p.exists() else ""
        for blk in re.findall(r"```jsonl\s*\n(.*?)```", t, re.S):
            for line in blk.splitlines():
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    x = json.loads(line)
                except Exception:
                    bad += 1; continue
                x.setdefault("day", p.stem)
                x["affects"] = x.get("affects") or []
                if isinstance(x["affects"], str):
                    x["affects"] = [x["affects"]]
                x["expectation_changes"] = x.get("expectation_changes") or []
                backed = bool(x.get("opened")) and bool(x.get("url")) and x["url"] in acts_text("days", p.stem)
                x["backed"] = backed
                x["level"] = level_of(x.get("url"), backed)
                evs.append(x)
    evs.sort(key=lambda x: (x["day"], x.get("time") or ""))
    EVD.mkdir(parents=True, exist_ok=True)
    (EVD / "market_days.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in evs) + ("\n" if evs else ""), encoding="utf-8")
    return evs, bad


WEAK = ("tmgm.com", "admiralmarkets.com", "finwire.io", "fvbb.com", "rallies.ai", "exchangerates.org.uk", "marketbeat.com", "longbridge.com",
        "unhidea.com", "tikr.com", "techjacksolutions.com", "fourweekmba.com", "substack.com", "discoveryalert.com", "stocktwits.com",
        "webull.com", "benzinga.com/quote", "kucoin.com", "investinglive.com/commodities/icymi", "x.com", "twitter.com", "reddit.com",
        "ausecure.com", "goodman-macro.com", "wisevoter.com", "roic.ai", "coinotag.com", "cryptobriefing.com")


def level_of(url, opened):
    u = (url or "").lower()
    dom = urlparse(u).netloc
    if not opened or any(w in u for w in WEAK):
        return "聚合"  # 台账里没有打开记录，或属于聚合站、自媒体、行情工具站
    return "一手" if any(o in dom for o in OFFICIAL) else "转述"


def load_node_records(node):
    recs = []
    for sub in ("nodes", "nodes2"):  # 第一遍扫描 + 补漏
        p = JOBS / "out" / sub / f"{node}.md"
        if not p.exists():
            continue
        for blk in re.findall(r"```jsonl\s*\n(.*?)```", p.read_text(encoding="utf-8"), re.S):
            for line in blk.splitlines():
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    x = json.loads(line)
                except Exception:
                    continue
                n = x.get("news") or {}
                backed = bool(n.get("opened")) and bool(n.get("url")) and n["url"] in acts_text(sub, node)
                x["backed"] = backed
                x["pass"] = 2 if sub == "nodes2" else 1
                x["level"] = level_of(n.get("url"), backed)
                recs.append(x)
    recs.sort(key=lambda x: (x.get("date") or ""))
    EVD.mkdir(parents=True, exist_ok=True)
    (EVD / f"{node}.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in recs) + ("\n" if recs else ""), encoding="utf-8")
    return recs


def num(v):
    try:
        return float(str(v).replace(",", ""))
    except Exception:
        return None


def ledger(mine, recs):
    rows, seen = [], set()
    for r in recs:
        n = r.get("news") or {}
        rows.append({"date": r.get("date") or "", "holder": r.get("holder"), "metric": r.get("metric"), "prior": r.get("prior"), "now": r.get("now"),
                     "unit": r.get("unit"), "horizon": r.get("horizon"), "change": r.get("change"), "note": r.get("note"),
                     "url": n.get("url"), "publisher": n.get("publisher"), "level": r["level"]})
    for ev in mine:
        for c in ev["expectation_changes"]:
            rows.append({"date": ev["day"], "holder": c.get("holder"), "metric": c.get("metric"), "prior": c.get("prior"), "now": c.get("now"),
                         "unit": c.get("unit"), "horizon": c.get("horizon"), "change": "", "note": c.get("note"),
                         "url": ev.get("url"), "publisher": ev.get("publisher"), "level": ev["level"]})
    out = []
    for r in sorted(rows, key=lambda r: r["date"]):
        k = (r["date"], str(r["holder"]), str(r["metric"]), str(r["now"]))
        if k not in seen:
            seen.add(k); out.append(r)
    return out


def forecast_svg(node, rows):
    groups, priors = {}, {}
    for r in rows:
        v = num(r["now"])
        if v is not None and r["holder"] and r["metric"] and re.search(KEY.get(node, "."), str(r["metric"])) and re.match(r"\d{4}-\d{2}-\d{2}", r["date"] or ""):
            k = (str(r["holder"]), str(r["metric"]), str(r["unit"]), str(r["horizon"] or ""))  # 期限不同就是不同的线
            groups.setdefault(k, []).append((r["date"][:10], v))
            if num(r["prior"]) is not None and k not in priors:
                priors[k] = num(r["prior"])  # 第一次改判的前值，作为曲线起点
    # 至少有两个数值点，或者有一次带前值的改判
    groups = {k: sorted(set(v)) for k, v in groups.items() if len({d for d, _ in v}) >= 2 or k in priors}
    if not groups:
        return ""
    units = {}
    for k in groups:
        units.setdefault(k[2], []).append(k)
    unit = max(units, key=lambda u: sum(len(groups[k]) for k in units[u]))
    ks = sorted(units[unit], key=lambda k: -len(groups[k]))[:5]
    W, H, L, R, T, B = 960, 230, 58, 190, 20, 30
    d0 = datetime.date.fromisoformat("2026-10-28"); d1 = datetime.date.fromisoformat(END)
    X = lambda d: L + (datetime.date.fromisoformat(d) - d0).days / ((d1 - d0).days) * (W - L - R)
    for k in ks:
        if k in priors:
            groups[k] = [("2026-10-28", priors[k])] + groups[k]  # 前值从窗口起点开始，到公布日阶梯变为现值
    allv = [v for k in ks for _, v in groups[k]]
    lo, hi = min(allv), max(allv); pad = (hi - lo) * 0.15 or abs(hi) * 0.05 or 1; lo -= pad; hi += pad
    Y = lambda v: T + (1 - (v - lo) / (hi - lo)) * (H - T - B)
    o = [f'<svg class="rx" viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{e(node)}：预期曲线">',
         '<style>.rx{--bg:#fbfaf7;--fg:#222;--mut:#888;--grid:#e6e3dc;font:12px -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}'
         '@media (prefers-color-scheme:dark){.rx{--bg:#1e1f24;--fg:#e6e3dc;--mut:#9a9a9a;--grid:#33343a}}</style>',
         f'<rect width="{W}" height="{H}" fill="var(--bg)"/>',
         f'<text x="{L}" y="13" fill="var(--mut)">预期曲线（单位：{e(unit)}）：同一主体对同一指标的数值，按公布日连成阶梯线</text>']
    for k in range(4):
        v = lo + (hi - lo) * k / 3
        o.append(f'<line x1="{L}" x2="{W-R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="var(--grid)"/><text x="{L-6}" y="{Y(v)+4:.1f}" text-anchor="end" fill="var(--mut)">{v:g}</text>')
    cols = ["#2a6fdb", "#c4631a", "#2f9e6b", "#a24bc7", "#b8860b"]
    for i, k in enumerate(ks):
        pts = groups[k]; c = cols[i % 5]
        path = f"M{X(pts[0][0]):.1f},{Y(pts[0][1]):.1f} " + " ".join(f"H{X(d):.1f} V{Y(v):.1f}" for d, v in pts[1:]) + f" H{X(END):.1f}"
        o.append(f'<path d="{path}" fill="none" stroke="{c}" stroke-width="1.8"/>')
        for d, v in pts:
            if d != "2026-10-28":
                o.append(f'<circle cx="{X(d):.1f}" cy="{Y(v):.1f}" r="3.5" fill="{c}"/>')
        o.append(f'<text x="{W-R+8}" y="{Y(pts[-1][1])+4:.1f}" fill="{c}">{e(re.split("[：:（(，,、]", k[0])[0][:8])}·{e(k[1][:8])}·{e(k[3][:7])}</text>')
    o.append("</svg>")
    return "\n".join(o)


def day_table(mv):
    """逐日主线：每个共同大波动日，Codex 概括的主线加当天动得最大的几个指标。"""
    byday = {}
    for node, sids in mv.items():
        for sid, info in sids.items():
            for d in info["days"]:
                byday.setdefault(d["date"], {})[sid] = (d["change"], d["z"], info["unit"])
    rows = []
    done = {p.stem for p in (JOBS / "out" / "days").glob("2026-*.md") if p.stat().st_size > 200}
    for day in sorted(done):
        t = (JOBS / "out" / "days" / f"{day}.md").read_text(encoding="utf-8").split("```jsonl")[0].strip()
        main = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t.split("\n\n")[0]).replace("`", "")
        acc = ""
        for sent in main.split("。"):  # 只留前几句，避免带出 Codex 的内部说明
            if not sent.strip() or "affects" in sent:
                continue
            if len(acc) + len(sent) > 210 and acc:
                break
            acc += sent + "。"
        main = acc or main[:200]
        top = sorted(byday.get(day, {}).items(), key=lambda kv: -abs(kv[1][1]))[:5]
        moves = "；".join(f"{NAME.get(s, s)} {c:+.1f}{u}" for s, (c, z, u) in top) or "没有指标超过大波动阈值（这一天是为了覆盖到最新而补查）"
        rows.append(f'<tr><td class="nw">{e(day[5:])}</td><td>{e(main)}</td><td>{e(moves)}</td></tr>')
    if not rows:
        return ""
    return ('<section class="card"><h2>逐日主线：价格先行找到的共同大波动日</h2><p class="meta">先用价格序列找出多个指标同时大动的日子，再让 Codex 查当天发生了什么。'
            '主线是 Codex 的概括，已抽查，归因只到“最可能”。</p><table><tr><th>日期</th><th>当天主线</th><th>动得最大的指标</th></tr>' + "".join(rows) + '</table></section>')


def reactions(node, led, csids):
    """主预期变量里有前值和现值的改判，对照锚定价格当日和之后 3 个交易日的反应。只作观察，不是因果。"""
    if not csids:
        return []
    sid = csids[0]
    s = series(sid)
    dates = [d for d, _ in s]
    val = dict(s)
    out = []
    for r in led:
        if not re.search(KEY.get(node, "."), str(r["metric"])):
            continue
        a, b = num(r["prior"]), num(r["now"])
        if a is None or b is None or a == 0 or a == b:
            continue
        d = snap((r["date"] or "")[:10], dates)
        if not d or dates.index(d) == 0:
            continue
        i = dates.index(d)
        base = val[dates[i - 1]]

        def mv(j):
            v = val[dates[min(j, len(dates) - 1)]]
            return (v - base) * 100 if sid in BP else (v / base - 1) * 100

        pct = str(r["unit"]) in ("%", "bp", "pp")
        out.append({"date": r["date"][:10], "holder": r["holder"], "metric": r["metric"],
                    "chg": (b - a) if pct else (b / a - 1) * 100, "pct": pct, "unit": r["unit"], "d0": mv(i), "d3": mv(i + 3), "sid": sid})
    return out


def react_summary(rows):
    n = len(rows)
    same = sum(1 for x in rows if x["chg"] * x["d0"] > 0)
    return f"{n} 次改判中，预期变化方向与当日价格反应同向的有 {same} 次（只是观察，样本小，不是因果）" if n else "没有可比较的改判"


def fmt_react(x):
    u = "bp" if x["sid"] in BP else "%"
    chg = f"{x['chg']:+.1f}{'点' if x['pct'] else '%'}"
    return [x["date"][5:], str(x["holder"]), str(x["metric"]), chg, f"{x['d0']:+.1f}{u}", f"{x['d3']:+.1f}{u}"]


def matches(ev, sid):
    txt = " ".join(map(str, ev["affects"]))
    return any(k.lower() in txt.lower() for k in ALIAS.get(sid, [])) or NAME.get(sid, "\0") in txt


def day_change(sid, day):
    s = series(sid)
    for (d0, v0), (d1, v1) in zip(s, s[1:]):
        if d1 == day:
            return (v1 - v0) * 100 if sid in BP else (v1 / v0 - 1) * 100
    return None


def fmt_change(sid, c):
    return "" if c is None else f"{c:+.1f}{'bp' if sid in BP else '%'}"


def snap(day, dates):
    """把事件日对齐到该序列的下一个交易日。"""
    for d in dates:
        if d >= day:
            return d
    return None


def svg_chart(node, sids, mode, evs, unexplained, legend=None):
    W, H, L, R, T, B = 960, 340, 58, 18, 22, 34
    data = {s: series(s) for s in sids}
    d0 = datetime.date.fromisoformat(START); d1 = datetime.date.fromisoformat(END)
    span = (d1 - d0).days or 1
    X = lambda d: L + (datetime.date.fromisoformat(d) - d0).days / span * (W - L - R)
    vals = {}
    for s, rows in data.items():
        base = rows[0][1]
        vals[s] = [(d, v / base * 100 if mode == "rebase" else v) for d, v in rows]
    allv = [v for rows in vals.values() for _, v in rows]
    lo, hi = min(allv), max(allv); pad = (hi - lo) * 0.12 or 1; lo -= pad; hi += pad * 1.6
    Y = lambda v: T + (1 - (v - lo) / (hi - lo)) * (H - T - B)
    o = [f'<svg class="rx" viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{e(node)}：锚定指标与事件">',
         '<style>.rx{--bg:#fbfaf7;--fg:#222;--mut:#888;--grid:#e6e3dc;--l0:#2a6fdb;--l1:#c4631a;--win:#f3efe4;--hi:#c0392b;--mid:#d98a1c;--lo:#8a8f98;font:12px -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}'
         '@media (prefers-color-scheme:dark){.rx{--bg:#1e1f24;--fg:#e6e3dc;--mut:#9a9a9a;--grid:#33343a;--l0:#6ea8ff;--l1:#ffb066;--win:#202127;--hi:#ff8a80;--mid:#ffc766;--lo:#9aa0aa}}</style>',
         f'<rect width="{W}" height="{H}" fill="var(--bg)"/>',
         f'<rect x="{X(WSTART):.1f}" y="{T}" width="{X(END)-X(WSTART):.1f}" height="{H-T-B}" fill="var(--win)"/>']
    for k in range(5):
        v = lo + (hi - lo) * k / 4 * 0.9
        o.append(f'<line x1="{L}" x2="{W-R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="var(--grid)"/><text x="{L-6}" y="{Y(v)+4:.1f}" text-anchor="end" fill="var(--mut)">{v:.1f}</text>')
    day = d0
    while day <= d1:
        if day.day in (1, 8, 15, 22, 29) and not (day.month == 12 and day.day == 1):
            o.append(f'<text x="{X(day.isoformat()):.1f}" y="{H-12}" text-anchor="middle" fill="var(--mut)">{day.month}-{day.day:02d}</text>')
        day += datetime.timedelta(1)
    for i, (s, rows) in enumerate(vals.items()):
        pts = " ".join(f"{X(d):.1f},{Y(v):.1f}" for d, v in rows)
        o.append(f'<polyline fill="none" stroke="var(--l{min(i,1)})" stroke-width="1.8" points="{pts}"/>')
        d_last, v_last = rows[-1]
        o.append(f'<text x="{X(d_last)-4:.1f}" y="{Y(v_last)-8:.1f}" text-anchor="end" fill="var(--l{min(i,1)})" font-weight="600">{e(NAME.get(s,s))}{" (起点=100)" if mode=="rebase" else ""}</text>')
    main = vals[sids[0]]; dates = [d for d, _ in main]; ymap = dict(main)
    stack = {}
    for n, ev in enumerate(evs, 1):
        d = snap(ev["day"], dates)
        if not d or d < START:
            continue
        k = stack.get(d, 0); stack[d] = k + 1
        col_i, row_i = divmod(k, 4)  # 同一天每 4 个一列，避免叠成高塔
        xx = X(d) + 19 * col_i
        y = max(T + 10, Y(ymap[d]) - 16 - 18 * row_i)
        col = {"强": "var(--hi)", "中": "var(--mid)"}.get(ev.get("driver_strength"), "var(--lo)")
        o.append(f'<line x1="{X(d):.1f}" x2="{xx:.1f}" y1="{Y(ymap[d]):.1f}" y2="{y:.1f}" stroke="{col}" stroke-opacity=".45"/>'
                 f'<circle cx="{xx:.1f}" cy="{y:.1f}" r="8" fill="{col}"/><text x="{xx:.1f}" y="{y+4:.1f}" text-anchor="middle" fill="#fff" font-size="10" font-weight="700">{n}</text>')
    for d in unexplained:
        dd = snap(d, dates)
        if dd:
            o.append(f'<circle cx="{X(dd):.1f}" cy="{Y(ymap[dd]):.1f}" r="7" fill="none" stroke="var(--hi)" stroke-width="1.6" stroke-dasharray="3 2"/>')
    lg = legend if legend is not None else "浅色底：过去一个月；彩色圆点：已记录事件（红＝强驱动，橙＝中，灰＝弱或未能确定）；虚线圈：大波动日但没有记录到解释"
    o.append(f'<text x="{L}" y="12" fill="var(--mut)">{e(lg)}</text></svg>')
    return "\n".join(o)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    evs, bad = load_events()
    mv = json.loads((JOBS / "move_days.json").read_text(encoding="utf-8"))
    VIEW.mkdir(parents=True, exist_ok=True)
    cards, daybook = [], {}
    for ev in evs:
        daybook.setdefault(ev["day"], []).append(ev)
    for node, (csids, mode, msids) in NODES.items():
        mine = [ev for ev in evs if any(matches(ev, s) for s in msids)]
        bigdays = sorted({d["date"] for s in msids if s in mv.get(node, {}) for d in mv[node][s]["days"]})
        explained = {ev["day"] for ev in mine if ev.get("driver_strength") in ("强", "中", "弱")}  # “未能确定”不算解释
        unexplained = [d for d in bigdays if d not in explained]
        svg = svg_chart(node, csids, mode, mine, unexplained) if csids else ""
        if svg:
            (VIEW / f"{node}.svg").write_text(svg, encoding="utf-8")
        # md 视图
        s0 = series(csids[0])[-11:] if csids else []
        rows = ["| 日期 | 收盘 | 日变动 |", "|---|---|---|"]
        for (da, va), (db, vb) in zip(s0, s0[1:]):
            c = (vb - va) * 100 if csids[0] in BP else (vb / va - 1) * 100
            rows.append(f"| {db} | {vb:g} | {c:+.1f}{'bp' if csids[0] in BP else '%'} |")
        tl = ["| # | 日期 | 事实 | 影响 | 强度 | 级别 | 来源 |", "|---|---|---|---|---|---|---|"]
        for n, ev in enumerate(mine, 1):
            tl.append(f"| {n} | {ev['day'][5:]} | {ev.get('headline','')} | {'、'.join(map(str, ev['affects']))} | {ev.get('driver_strength','')} | {ev['level']} | {mdl(ev.get('publisher'), ev.get('url'))} |")
        recs = load_node_records(node)
        led_all = ledger([] if recs else mine, recs)  # 有节点扫描记录就只用它；当日事件里附带的预期变化留在逐日大事记
        led = [r for r in led_all if num(r["now"]) is not None]  # 有数字的预期变化
        led_q = [r for r in led_all if num(r["now"]) is None]  # 定性表态
        fsvg = forecast_svg(node, led)
        if fsvg:
            (VIEW / f"{node}.forecast.svg").write_text(fsvg, encoding="utf-8")
        rx = reactions(node, led, csids)
        rxm = ["| 日期 | 谁 | 指标 | 预期变化 | 当日价格 | 3个交易日累计 |", "|---|---|---|---|---|---|"] + ["| " + " | ".join(fmt_react(x)) + " |" for x in rx]
        rxh = "".join("<tr>" + "".join(f"<td>{e(c)}</td>" for c in fmt_react(x)) + "</tr>" for x in rx)
        ex = ["| 日期 | 谁 | 指标 | 前值→现值 | 期限 | 变化 | 级别 | 来源 |", "|---|---|---|---|---|---|---|---|"]
        for r in led:
            ex.append(f"| {(r['date'] or '')[5:10]} | {r['holder'] or ''} | {r['metric'] or ''} | {r['prior'] if r['prior'] is not None else '?'}→{r['now'] if r['now'] is not None else '?'} {r['unit'] or ''} | {r['horizon'] or ''} | {r['change'] or ''} | {r['level']} | {mdl(r['publisher'] or '来源', r['url'])} |")
        md = (f"---\nid: RXV-{node}\ntype: recent_expectations_view\ntitle: {node}：近期预期（生成视图）\nas_of: {END}\ngenerated: true\n---\n\n"
              f"# {node}：近期预期\n\n生成文件，不要手改。数据源：`../series/` 与 `../events/market_days.jsonl`。" + (f"曲线：[{node}.svg]({node}.svg)" if csids else "") + "\n\n" +
              (f"## 锚定指标：{'、'.join(NAME.get(s, s) for s in csids)}（最近 10 个交易日，{NAME.get(csids[0])}）\n\n" + "\n".join(rows) if csids else "## 锚定指标\n\n没有日频价格锚点（锚点是月度数据和政策利率），本节点只有预期变化台账。") +
              f"\n\n## 事件线（{len(mine)} 条）\n\n" + ("\n".join(tl) if mine else "暂无记录。") +
              f"\n\n## 预期变化台账（{len(ex)-2} 条）" + (f"\n\n预期曲线：[{node}.forecast.svg]({node}.forecast.svg)" if fsvg else "") + "\n\n" + ("\n".join(ex) if len(ex) > 2 else "暂无。") +
              (f"\n\n## 定性表态（{len(led_q)} 条）\n\n" + "\n".join(f"- {(r['date'] or '')[5:10]}｜{r['holder']}｜{r['metric']}：{r['note'] or ''}" for r in led_q) if led_q else "") +
              (f"\n\n## 预期变化与价格反应\n\n{react_summary(rx)}。价格反应取锚定指标 {NAME.get(csids[0])} 相对改判前一交易日收盘的变动。\n\n" + "\n".join(rxm) if rx else "") +
              f"\n\n## 大波动日但没有记录到解释\n\n" + ("、".join(unexplained) if unexplained else "无。") + "\n")
        (VIEW / f"{node}.full.md").write_text(md.replace(f"id: RXV-{node}", f"id: RXVF-{node}"), encoding="utf-8")
        # 紧凑的当前视图：给 agent 读，几 KB；完整台账在 .full.md
        latest = {}
        for r in led:  # led 已按日期升序，后面的覆盖前面的
            if re.search(KEY.get(node, "."), str(r["metric"])):
                latest[(str(r["holder"]), str(r["metric"]), str(r["horizon"] or ""))] = r
        cur = sorted(latest.values(), key=lambda r: r["date"] or "", reverse=True)[:15]
        cur_t = ["| 日期 | 谁 | 指标 | 前值→现值 | 期限 | 级别 |", "|---|---|---|---|---|---|"] + [
            f"| {(r['date'] or '')[5:10]} | {r['holder']} | {r['metric']} | {r['prior'] if r['prior'] is not None else '?'}→{r['now']} {r['unit'] or ''} | {r['horizon'] or ''} | {r['level']} |" for r in cur]
        rec_ev = [f"- {ev['day'][5:]}｜{ev.get('headline','')}（{ev.get('driver_strength','')}，{ev['level']}）" for ev in reversed(mine[-8:])]
        mc = (f"---\nid: RXV-{node}\ntype: recent_expectations_view\ntitle: {node}：近期预期（当前视图）\nas_of: {END}\ngenerated: true\n---\n\n"
              f"# {node}：近期预期\n\n生成文件，不要手改。只放当前有效的主预期、最近事件和最近价格；完整台账和事件线见 [{node}.full.md]({node}.full.md)" + (f"，曲线见 [{node}.svg]({node}.svg)" if csids else "") + "。\n\n"
              + (f"## 锚定指标：{'、'.join(NAME.get(s, s) for s in csids)}（最近 10 个交易日，{NAME.get(csids[0])}）\n\n" + "\n".join(rows) + "\n\n" if csids else "## 锚定指标\n\n没有日频价格锚点。\n\n")
              + f"## 当前有效的主预期（每个“谁×指标×期限”取最新一条，最多 15 条）\n\n" + ("\n".join(cur_t) if cur else "暂无。")
              + f"\n\n## 最近的事件（最近 8 条）\n\n" + ("\n".join(rec_ev) if rec_ev else "暂无。")
              + (f"\n\n## 预期变化与价格反应\n\n{react_summary(rx)}。详见完整台账。" if rx else "")
              + f"\n\n## 大波动日但没有记录到解释\n\n" + ("、".join(unexplained) if unexplained else "无。") + "\n")
        (VIEW / f"{node}.md").write_text(mc, encoding="utf-8")
        s_all = series(csids[0]) if csids else []; w = [v for d, v in s_all if d >= WSTART]
        chg = (w[-1] / w[0] - 1) * 100 if w else 0
        trs = "".join(
            f'<tr><td class="nw">{n}</td><td class="nw">{e(ev["day"][5:])}</td><td>{e(ev.get("headline"))}</td><td>{e("、".join(map(str, ev["affects"])))}</td>'
            f'<td class="nw s-{e(ev.get("driver_strength",""))}">{e(ev.get("driver_strength"))}</td><td class="nw">{e(ev["level"])}</td>'
            f'<td>{hl(ev.get("publisher"), ev.get("url"))}</td></tr>' for n, ev in enumerate(mine, 1))
        exs = "".join(f'<tr><td class="nw">{e((r["date"] or "")[5:10])}</td><td>{e(r["holder"])}</td><td>{e(r["metric"])}</td>'
                      f'<td>{e(r["prior"] if r["prior"] is not None else "?")}→{e(r["now"] if r["now"] is not None else "?")} {e(r["unit"])}</td><td>{e(r["horizon"])}</td>'
                      f'<td class="nw">{e(r["change"])}</td><td class="nw">{e(r["level"])}</td><td>{hl(r["publisher"] or "来源", r["url"])}</td></tr>' for r in led)
        cards.append(f'<section class="card"><h2>{e(node)}</h2><p class="meta">锚定指标：{e("、".join(NAME.get(s, s) for s in csids) or "无日频价格")}；窗口内变动 {chg:+.1f}%；'
                     f'事件 {len(mine)} 条；大波动日 {len(bigdays)} 个，其中 {len(unexplained)} 个没有记录到解释</p>{svg}'
                     f'<details><summary>事件线（{len(mine)} 条，点开）</summary><table><tr><th>#</th><th>日期</th><th>事实</th><th>影响</th><th>强度</th><th>级别</th><th>来源</th></tr>{trs}</table></details>'
                     f'{fsvg}<details open><summary>预期变化台账（{len(led)} 条）</summary><table><tr><th>日期</th><th>谁</th><th>指标</th><th>前值→现值</th><th>期限</th><th>变化</th><th>级别</th><th>来源</th></tr>{exs}</table></details>'
                     + (f'<details><summary>定性表态（{len(led_q)} 条，点开）</summary><ul>' + "".join(f'<li>{e((r["date"] or "")[5:10])}｜{e(r["holder"])}｜{e(r["metric"])}：{e(r["note"])}</li>' for r in led_q) + '</ul></details>' if led_q else "")
                     + (f'<details open><summary>预期变化与价格反应：{e(react_summary(rx))}</summary><table><tr><th>日期</th><th>谁</th><th>指标</th><th>预期变化</th><th>当日价格</th><th>3个交易日累计</th></tr>{rxh}</table></details>' if rx else "") +
                     f'<p class="meta">没有记录到解释的大波动日：{e("、".join(unexplained) or "无")}</p></section>')
    book = "".join(
        f'<h3>{e(d)}</h3><ul>' + "".join(f'<li>{e(ev.get("time") or "")} {e(ev.get("headline"))}（{e(ev.get("category"))}；{e(ev["level"])}；影响：{e("、".join(map(str, ev["affects"])))}）</li>' for ev in lst) + '</ul>'
        for d, lst in sorted(daybook.items()))
    page = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>近期预期 样板</title>
<style>:root{{--bg:#fbfaf7;--fg:#222;--mut:#777;--line:#ddd;--card:#fff}}@media (prefers-color-scheme:dark){{:root{{--bg:#17171a;--fg:#e6e3dc;--mut:#9a9a9a;--line:#33343a;--card:#1e1f24}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:15px/1.65 -apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}}main{{max-width:64rem;margin:0 auto;padding:1.5rem 16px 4rem}}
h1{{font-size:1.4rem}}h2{{font-size:1.15rem;margin:.2rem 0}}.card{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:.8rem 1rem;margin:1.2rem 0}}
.meta{{color:var(--mut);font-size:.88rem;margin:.2rem 0 .5rem}}table{{border-collapse:collapse;width:100%;font-size:.86rem}}th,td{{border-bottom:1px solid var(--line);padding:.3rem .4rem;text-align:left;vertical-align:top}}
svg{{width:100%;height:auto}}summary{{cursor:pointer;color:var(--mut);margin:.4rem 0}}.nw{{white-space:nowrap}}.s-强{{color:#c0392b;font-weight:600}}.s-中{{color:#d98a1c}}a{{color:inherit}}</style></head><body><main>
<h1>近期预期：价格先行的样板</h1><p class="meta">数据截至 {END}。曲线来自原始行情，事件由 Codex 联网逐日调研并经抽查；级别：一手＝官方原文，转述＝读到页面的媒体，聚合＝只见摘要。</p>
{day_table(mv)}{''.join(cards)}<h2>逐日大事记（共同大波动日）</h2>{book}</main></body></html>"""
    (VIEW / "index.html").write_text(page, encoding="utf-8")
    print(f"事件 {len(evs)} 条（无法解析的行 {bad}）；视图 {len(NODES)} 个 -> {VIEW}")


if __name__ == "__main__":
    main()
