"""从华尔街见闻公开接口拉取宏观经济日历（含今值/预期/前值/精确北京时间）与 7x24 重要快讯。

用法（在 wt-recent 根目录）：
  python3 workspaces/recent_expectations_20261202/tools/fetch_wscn.py --start 2026-12-03 --end 2026-12-12 --out workspaces/recent_expectations_20261202/jobs/wscn/dec03_11.json
"""
import argparse
import datetime
import json
import pathlib
import re
import urllib.request

BJT = datetime.timezone(datetime.timedelta(hours=8))
HEADERS = {"User-Agent": "Mozilla/5.0"}


def get_json(url):
    req = urllib.request.Request(url, headers=HEADERS)
    return json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))


def fetch_macro(start_date, end_date):
    s = int(datetime.datetime.fromisoformat(start_date + "T00:00:00+08:00").timestamp())
    e = int(datetime.datetime.fromisoformat(end_date + "T23:59:59+08:00").timestamp())
    url = f"https://api-one-wscn.awtmt.com/apiv1/finance/macrodatas?start={s}&end={e}"
    items = get_json(url).get("data", {}).get("items", [])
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


def fetch_lives(channel="global-channel", max_pages=6, min_score=2):
    cursor = ""
    out = []
    for _ in range(max_pages):
        url = f"https://api-one-wscn.awtmt.com/apiv1/content/lives?channel={channel}&client=pc&limit=50"
        if cursor:
            url += f"&cursor={cursor}"
        d = get_json(url).get("data", {})
        items = d.get("items", [])
        if not items:
            break
        for it in items:
            sc = it.get("score") or 0
            if sc < min_score:
                continue
            ts = it.get("display_time")
            dt = datetime.datetime.fromtimestamp(ts, BJT) if ts else None
            txt = re.sub(r"<[^>]+>", "", it.get("content") or "").strip()
            out.append({
                "id": it.get("id"),
                "date": dt.strftime("%Y-%m-%d") if dt else "",
                "time_bjt": dt.strftime("%Y-%m-%d %H:%M BJT") if dt else "",
                "score": sc,
                "channels": it.get("channels") or [],
                "title": (it.get("title") or "").strip(),
                "text": txt[:260],
                "uri": it.get("uri") or "",
            })
        cursor = d.get("next_cursor") or ""
        if not cursor:
            break
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", default="2026-12-03")
    ap.add_argument("--end", default="2026-12-11")
    ap.add_argument("--out", required=True)
    ap.add_argument("--with-lives", action="store_true")
    a = ap.parse_args()

    macro = fetch_macro(a.start, a.end)
    payload = {"start": a.start, "end": a.end, "macro_count": len(macro), "macro": macro}
    if a.with_lives:
        lives = fetch_lives()
        payload["lives_count"] = len(lives)
        payload["lives"] = lives

    p = pathlib.Path(a.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    hi = [m for m in macro if m["importance"] >= 2 and (m["actual"] or m["forecast"])]
    print(f"已拉取华尔街见闻日历 {a.start}→{a.end}：共 {len(macro)} 条，其中二星以上带数值 {len(hi)} 条 -> {p}")
    if a.with_lives:
        print(f"同时拉取重要 7x24 快讯 {len(payload['lives'])} 条。")


if __name__ == "__main__":
    main()
