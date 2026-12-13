"""华尔街见闻统一采集适配器（按 3 种信息形态解耦，跨板块可迁移）：
  1. 结构化日历（macrodatas）：全球宏观指标今值 / 预期 / 前值 / 精确北京时间
  2. 高频短快讯（lives）：合并 7 个实测有效频道并按 id 去重、踢除纯报价播报水文
  3. 深度长资讯（information-flow + articles）：拉取多频道免费全文（若本地存在 gitignored 的 .wscn_cookie 或环境变量 WSCN_COOKIE，则同步支持已购 VIP 全文；无会员态时仅记 VIP 标题作选题雷达）

用法（在 wt-recent 根目录）：
  python3 workspaces/recent_expectations_20261202/tools/fetch_wscn.py --start 2026-12-12 --end 2026-12-12 --with-lives --with-articles --out workspaces/recent_expectations_20261202/jobs/wscn/day_2026-12-12.json
"""
import argparse
import datetime
import json
import os
import pathlib
import re
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[3]
BJT = datetime.timezone(datetime.timedelta(hours=8))

LIVE_CHANNELS = [
    "global-channel",
    "us-stock-channel",
    "a-stock-channel",
    "forex-channel",
    "commodity-channel",
    "bond-channel",
    "tech-channel",
]
ARTICLE_CHANNELS = ["global", "bonds", "forex", "commodities", "shares", "enterprise", "tmt"]

# 纯盘中行情/点位播报与纯收盘点位播报正则（无预期偏离信息，快讯初筛直接滤除）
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
# 触发重要性的政策/财报/信用/监管关键词（即使 score==1 也保留）
TRIGGER_KWS = (
    "央行", "美联储", "FOMC", "欧央行", "日银", "日本央行", "英国央行", "加息", "降息", "点阵图",
    "CPI", "PPI", "PCE", "非农", "PMI", "GDP", "社融", "LPR", "通胀", "就业", "国债拍卖",
    "财报", "业绩", "指引", "营收", "资本开支", "CDS", "违约", "停摆", "拨款", "关税", "制裁",
    "出口管制", "芯片", "英伟达", "博通", "甲骨文", "美光", "台积电", "CoreWeave", "OPEC", "IEA", "EIA",
    "政治局", "经济工作会议", "财政部", "稳定币", "ETF", "回购", "收购", "重组",
)


def build_headers():
    """支持本地 VIP 凭证自动加载（优先级：环境变量 > wt-recent/.wscn_cookie > D:/Study/Tokens & API_Key/wallstreetcn.com_cookies.txt）。
    自动兼容 Netscape cookies.txt（浏览器插件导出）、单行 X-Ivanka-Token、Cookie 字符串及多行 Header 格式；
    自动对 api_key 进行 URL 解码并填入 X-Ivanka-Token。
    """
    import urllib.parse
    h = {
        "User-Agent": "Mozilla/5.0",
        "X-Ivanka-Platform": "wscn-platform",
        "X-Ivanka-App": "wscn-web",
        "Origin": "https://wallstreetcn.com",
        "Referer": "https://wallstreetcn.com/",
    }
    raw = os.environ.get("WSCN_COOKIE", "").strip()
    token = os.environ.get("WSCN_TOKEN", "").strip()
    if not raw and not token:
        cands = [
            ROOT / ".wscn_cookie",
            ROOT.parent / ".wscn_cookie",
            pathlib.Path("/mnt/d/Study/Tokens & API_Key/wallstreetcn.com_cookies.txt"),
        ]
        for cand in cands:
            if cand.exists():
                raw = cand.read_text(encoding="utf-8", errors="ignore").strip()
                break
    if raw:
        # 优先检测 Netscape cookies.txt（7列制表符分隔）
        netscape = {}
        for ln in raw.splitlines():
            s = ln.strip()
            if not s or (s.startswith("#") and not s.startswith("#HttpOnly_")):
                continue
            if s.startswith("#HttpOnly_"):
                s = s[len("#HttpOnly_"):]
            parts = s.split("\t")
            if len(parts) >= 7:
                netscape[parts[5]] = parts[6]
        if netscape:
            h["Cookie"] = "; ".join(f"{k}={v}" for k, v in netscape.items())
            for tk in ("api_key", "ivanka_token", "wscn_token", "X-Ivanka-Token", "token"):
                if tk in netscape and not token:
                    token = urllib.parse.unquote(netscape[tk])
                    break
        else:
            lines = [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]
            if len(lines) == 1 and ":" not in lines[0] and "=" not in lines[0]:
                token = urllib.parse.unquote(lines[0])
            else:
                for ln in lines:
                    low = ln.lower()
                    if low.startswith("x-ivanka-token:"):
                        token = urllib.parse.unquote(ln.split(":", 1)[1].strip())
                    elif low.startswith("cookie:"):
                        h["Cookie"] = ln.split(":", 1)[1].strip()
                    elif "=" in ln and ":" not in ln.split("=", 1)[0]:
                        h["Cookie"] = ln
                    elif not token:
                        token = urllib.parse.unquote(ln)
    if "Cookie" in h and not token:
        m = re.search(r"(?:^|;\s*)(?:api_key|ivanka_token|X-Ivanka-Token|wscn_token)=([^;\s]+)", h["Cookie"], re.I)
        if m:
            token = urllib.parse.unquote(m.group(1))
    if token:
        h["X-Ivanka-Token"] = token
    return h, bool(token or h.get("Cookie"))


def get_json(url, headers):
    req = urllib.request.Request(url, headers=headers)
    return json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))


def fetch_macro(start_date, end_date, headers):
    s = int(datetime.datetime.fromisoformat(start_date + "T00:00:00+08:00").timestamp())
    e = int(datetime.datetime.fromisoformat(end_date + "T23:59:59+08:00").timestamp())
    url = f"https://api-one-wscn.awtmt.com/apiv1/finance/macrodatas?start={s}&end={e}"
    items = get_json(url, headers).get("data", {}).get("items", [])
    out = []
    for x in items:
        ts = x.get("public_date")
        dt = datetime.datetime.fromtimestamp(ts, BJT) if ts else None
        out.append({
            "id": x.get("id"),
            "date": dt.strftime("%Y-%m-%d") if dt else "",
            "time_bjt": dt.strftime("%Y-%m-%d %H:%M BJT") if dt else "",
            "country": x.get("country") or "",
            "importance": x.get("importance") or 0,
            "title": x.get("title") or "",
            "actual": x.get("actual") or "",
            "forecast": x.get("forecast") or "",
            "previous": x.get("previous") or "",
            "revised": x.get("revised") or "",
            "unit": x.get("unit") or "",
        })
    out.sort(key=lambda r: (r["time_bjt"], r["country"], r["title"]))
    return out


def fetch_lives_multi(headers, max_pages_per_channel=3, min_score=2):
    """合并 7 频道快讯，按 id 去重；过滤纯盘中报价播报，保留高分或命中核心触发词条目。"""
    seen = {}
    for ch in LIVE_CHANNELS:
        cursor = ""
        for _ in range(max_pages_per_channel):
            url = f"https://api-one-wscn.awtmt.com/apiv1/content/lives?channel={ch}&client=pc&limit=50"
            if cursor:
                url += f"&cursor={cursor}"
            try:
                d = get_json(url, headers).get("data", {})
            except Exception:
                break
            items = d.get("items", [])
            if not items:
                break
            for it in items:
                lid = it.get("id")
                if not lid or lid in seen:
                    continue
                txt = re.sub(r"<[^>]+>", "", it.get("content_text") or it.get("content") or "").strip()
                txt = re.sub(r"\s+", " ", txt)
                sc = it.get("score") or 0
                if not txt:
                    continue
                # 踢除纯收盘点位汇总与盘中报价播报水文
                if CLOSING_WRAP_RE.search(txt):
                    continue
                if sc < min_score and PRICE_TICK_RE.search(txt):
                    continue
                hit_kw = any(k.lower() in txt.lower() for k in TRIGGER_KWS)
                if sc < min_score and not hit_kw:
                    continue
                ts = it.get("display_time")
                dt = datetime.datetime.fromtimestamp(ts, BJT) if ts else None
                seen[lid] = {
                    "id": lid,
                    "date": dt.strftime("%Y-%m-%d") if dt else "",
                    "time_bjt": dt.strftime("%Y-%m-%d %H:%M BJT") if dt else "",
                    "score": sc,
                    "channels": it.get("channels") or [ch],
                    "title": (it.get("title") or "").strip(),
                    "text": txt[:320],
                    "uri": it.get("uri") or "",
                }
            cursor = d.get("next_cursor") or ""
            if not cursor:
                break
    out = list(seen.values())
    out.sort(key=lambda r: (r["time_bjt"], r["score"]), reverse=True)
    return out


def fetch_articles_multi(headers, has_cookie=False, limit_per_channel=35):
    """拉取多频道深度资讯（免费全文 + 有本地 VIP cookie 时同步拉 VIP 全文；无 cookie 时 VIP 仅作标题雷达）。"""
    seen = {}
    for ch in ARTICLE_CHANNELS:
        url = f"https://api-one-wscn.awtmt.com/apiv1/content/information-flow?channel={ch}&accept=article&limit={limit_per_channel}"
        try:
            items = get_json(url, headers).get("data", {}).get("items", [])
        except Exception:
            continue
        for it in items:
            if it.get("resource_type") and it.get("resource_type") != "article":
                continue
            r = it.get("resource") or it
            aid = r.get("id")
            if not aid:
                continue
            if aid in seen:
                if ch not in seen[aid]["channels"]:
                    seen[aid]["channels"].append(ch)
                continue
            ts = r.get("display_time")
            dt = datetime.datetime.fromtimestamp(ts, BJT) if ts else None
            seen[aid] = {
                "id": aid,
                "date": dt.strftime("%Y-%m-%d") if dt else "",
                "time_bjt": dt.strftime("%Y-%m-%d %H:%M BJT") if dt else "",
                "title": (r.get("title") or "").strip(),
                "summary": (r.get("content_short") or "").strip(),
                "is_vip": bool(r.get("is_priced")),
                "channels": [ch],
                "uri": r.get("uri") or f"https://wallstreetcn.com/articles/{aid}",
                "author": ((r.get("author") or {}).get("display_name") or "").strip(),
                "body": "",
                "body_chars": 0,
                "full_readable": False,
            }

    # 拉取免费文章（或用户授权本地 VIP 态文章）的完整正文
    for art in seen.values():
        if art["is_vip"] and not has_cookie:
            continue
        try:
            ad = get_json(f"https://api-one-wscn.awtmt.com/apiv1/content/articles/{art['id']}?extract=0", headers).get("data", {})
            raw_html = ad.get("content") or ""
            body = re.sub(r"<[^>]+>", "\n", raw_html)
            body = re.sub(r"\n{3,}", "\n\n", body).strip()
            art["body"] = body
            art["body_chars"] = len(body)
            art["full_readable"] = not bool(ad.get("is_need_pay"))
        except Exception:
            continue

    out = list(seen.values())
    out.sort(key=lambda r: r["time_bjt"], reverse=True)
    return out


def fetch_vip_articles(headers, has_cookie=False, max_pages=5):
    """拉取华尔街见闻专属 VIP 付费深度文章流（apiv1/content/articles?is_priced=1）。"""
    import urllib.parse
    seen = {}
    cursor = ""
    for _ in range(max_pages):
        url = "https://api-one-wscn.awtmt.com/apiv1/content/articles?is_priced=1&limit=20"
        if cursor:
            url += "&cursor=" + urllib.parse.quote(cursor)
        try:
            d = get_json(url, headers).get("data")
        except Exception:
            break
        if not isinstance(d, dict):
            break
        items = d.get("items") or []
        if not items:
            break
        for r in items:
            aid = r.get("id")
            if not aid or aid in seen:
                continue
            ts = r.get("display_time")
            dt = datetime.datetime.fromtimestamp(ts, BJT) if ts else None
            seen[aid] = {
                "id": aid,
                "date": dt.strftime("%Y-%m-%d") if dt else "",
                "time_bjt": dt.strftime("%Y-%m-%d %H:%M BJT") if dt else "",
                "title": (r.get("title") or "").strip(),
                "summary": (r.get("content_short") or "").strip(),
                "is_vip": True,
                "vip_type": r.get("vip_type") or "",
                "is_in_vip_privilege": bool(r.get("is_in_vip_privilege")),
                "channels": ["vip"],
                "uri": r.get("uri") or f"https://wallstreetcn.com/articles/{aid}",
                "author": ((r.get("author") or {}).get("display_name") or "").strip(),
                "body": "",
                "body_chars": 0,
                "full_readable": False,
            }
        cursor = d.get("next_cursor") or ""
        if not cursor:
            break

    if has_cookie:
        for art in seen.values():
            try:
                ad = get_json(f"https://api-one-wscn.awtmt.com/apiv1/content/articles/{art['id']}?extract=0", headers).get("data", {})
                raw_html = ad.get("content") or ""
                body = re.sub(r"<[^>]+>", "\n", raw_html)
                body = re.sub(r"\n{3,}", "\n\n", body).strip()
                art["body"] = body
                art["body_chars"] = len(body)
                art["full_readable"] = bool(body) and not bool(ad.get("is_need_pay"))
            except Exception:
                continue

    out = list(seen.values())
    out.sort(key=lambda r: r["time_bjt"], reverse=True)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", default=datetime.date.today().isoformat())
    ap.add_argument("--end", default=datetime.date.today().isoformat())
    ap.add_argument("--out", required=True)
    ap.add_argument("--with-lives", action="store_true")
    ap.add_argument("--with-articles", action="store_true")
    ap.add_argument("--with-vip", action="store_true")
    ap.add_argument("--live-pages", type=int, default=3)
    ap.add_argument("--article-limit", type=int, default=35)
    ap.add_argument("--vip-pages", type=int, default=5)
    a = ap.parse_args()

    headers, has_cookie = build_headers()
    macro = fetch_macro(a.start, a.end, headers)
    payload = {
        "start": a.start,
        "end": a.end,
        "vip_cookie_loaded": has_cookie,
        "macro_count": len(macro),
        "macro": macro,
    }
    if a.with_lives:
        lives = fetch_lives_multi(headers, max_pages_per_channel=a.live_pages)
        payload["lives_count"] = len(lives)
        payload["lives"] = lives
    if a.with_articles:
        arts = fetch_articles_multi(headers, has_cookie=has_cookie, limit_per_channel=a.article_limit)
        payload["articles_count"] = len(arts)
        payload["articles"] = arts
    if a.with_vip:
        vips = fetch_vip_articles(headers, has_cookie=has_cookie, max_pages=a.vip_pages)
        payload["vip_count"] = len(vips)
        payload["vip_articles"] = vips

    p = pathlib.Path(a.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    hi = [m for m in macro if m["importance"] >= 2 and (m["actual"] or m["forecast"])]
    print(f"已拉取华尔街见闻日历 {a.start}→{a.end}：共 {len(macro)} 条（二星+带数值 {len(hi)} 条）-> {p}")
    if a.with_lives:
        print(f"已合并 7 频道去噪快讯：{len(payload['lives'])} 条（已剔除纯报价播报）")
    if a.with_articles:
        n_full = sum(1 for x in payload["articles"] if x["full_readable"])
        n_vip = sum(1 for x in payload["articles"] if x["is_vip"])
        print(f"已拉取 7 频道去重资讯：{len(payload['articles'])} 篇（可读全文 {n_full} 篇，VIP {n_vip} 篇，本地VIP凭证={'已加载' if has_cookie else '未配置'}）")
    if a.with_vip:
        n_vfull = sum(1 for x in payload["vip_articles"] if x["full_readable"])
        print(f"已拉取专属 VIP 专栏流：{len(payload['vip_articles'])} 篇（已解锁全文 {n_vfull} 篇，本地VIP凭证={'已加载' if has_cookie else '未配置'}）")


if __name__ == "__main__":
    main()
