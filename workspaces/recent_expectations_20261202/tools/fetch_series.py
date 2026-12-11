"""抓取各节点的锚定指标日度序列，写成 CSV 和元数据。可重跑。

用法（在 wt-recent 根目录，Python 命令前加 PYTHONUTF8=1）：
  python workspaces/recent_expectations_20261202/tools/fetch_series.py [--start 2026-10-01] [--end 2026-12-04] [--only 黄金]

数据源（都取原始数据，不经过任何摘要）：
- FRED：fredgraph.csv，从 Windows 的 curl 取。
- Yahoo Finance chart 接口：只有从 WSL 的网络才取得到原始 JSON，所以经 wsl.exe 的 curl。
输出：graph/50_recent/series/<series_id>.csv（date,value）和 series_index.json（来源、单位、取数时间、行数、首末日期）。
"""
import argparse
import csv
import datetime
import io
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
OUT = ROOT / "graph" / "50_recent" / "series"

# 节点 -> [(series_id, 名称, 单位, 来源, 代码)]
ANCHORS = {
    "CoreWeave": [("CRWV", "CoreWeave 股价", "美元", "yahoo", "CRWV"), ("NVDA", "NVIDIA 股价", "美元", "yahoo", "NVDA")],
    "HBM与存储芯片": [("MU", "美光股价", "美元", "yahoo", "MU"), ("SKH", "SK 海力士股价", "韩元", "yahoo", "000660.KS"),
                  ("SAMSUNG", "三星电子股价", "韩元", "yahoo", "005930.KS")],
    "货币政策冲击的期限结构传导": [("DGS2", "美国2年期国债收益率", "%", "fred", "DGS2"), ("DGS10", "美国10年期国债收益率", "%", "fred", "DGS10"),
                      ("DFEDTARU", "联邦基金目标区间上限", "%", "fred", "DFEDTARU"), ("SOFR", "SOFR", "%", "fred", "SOFR"),
                      ("IORB", "准备金利率 IORB", "%", "fred", "IORB")],
    "原油供给冲击的宏观传导": [("BRENT_FRED", "Brent 现货（FRED）", "美元/桶", "fred", "DCOILBRENTEU"), ("BRENT_FUT", "Brent 期货", "美元/桶", "yahoo", "BZ=F"),
                     ("WTI_FRED", "WTI 现货（FRED）", "美元/桶", "fred", "DCOILWTICO"), ("TTF", "TTF 天然气期货", "欧元/MWh", "yahoo", "TTF=F")],
    "黄金": [("GOLD_FUT", "COMEX 黄金期货", "美元/盎司", "yahoo", "GC=F"), ("REAL10", "10年期 TIPS 实际收益率", "%", "fred", "DFII10"),
           ("USD_BROAD", "美元广义指数", "指数", "fred", "DTWEXBGS")],
    "人民币与离岸人民币": [("USDCNY_FRED", "美元兑人民币（FRED）", "元", "fred", "DEXCHUS"), ("USDCNY_YH", "美元兑人民币（雅虎，日度）", "元", "yahoo", "CNY=X")],
    "日本银行与YCC": [("USDJPY", "美元兑日元", "日元", "yahoo", "JPY=X"), ("NIKKEI", "日经225", "点", "yahoo", "^N225")],
    "比特币": [("BTC", "比特币（BTC-USD）", "美元", "yahoo", "BTC-USD"), ("IBIT", "iShares 比特币信托 IBIT", "美元", "yahoo", "IBIT")],
    "云服务与超大规模云厂商": [("ORCL", "Oracle 股价", "美元", "yahoo", "ORCL"), ("MSFT", "Microsoft 股价", "美元", "yahoo", "MSFT"),
                     ("META", "Meta 股价", "美元", "yahoo", "META"), ("GOOGL", "Alphabet 股价", "美元", "yahoo", "GOOGL"),
                     ("AMZN", "Amazon 股价", "美元", "yahoo", "AMZN")],
    "美元与外汇扩展": [("DXY", "美元指数 DXY", "指数", "yahoo", "DX-Y.NYB"), ("EURUSD", "欧元兑美元", "美元", "yahoo", "EURUSD=X")],
    "美股与大宗扩展": [("SPX", "标普500", "点", "yahoo", "^GSPC"), ("RSP", "标普500等权ETF(RSP)", "美元", "yahoo", "RSP"),
                ("NDX", "纳斯达克100", "点", "yahoo", "^NDX"), ("SOX", "费城半导体指数SOX", "点", "yahoo", "^SOX"),
                ("COPPER", "COMEX 铜期货", "美元/磅", "yahoo", "HG=F"),
                ("HSI", "恒生指数", "点", "yahoo", "^HSI"), ("CSI300", "上证综指", "点", "yahoo", "000001.SS")],
    "Batch7_10扩展": [("AVGO", "博通股价", "美元", "yahoo", "AVGO"), ("AMD", "AMD 股价", "美元", "yahoo", "AMD"),
                      ("ETH", "以太坊（ETH-USD）", "美元", "yahoo", "ETH-USD"), ("VIX", "CBOE VIX 指数", "点", "yahoo", "^VIX"),
                      ("KOSPI", "韩国 KOSPI 指数", "点", "yahoo", "^KS11"), ("NIFTY", "印度 Nifty 50 指数", "点", "yahoo", "^NSEI"),
                      ("SILVER", "COMEX 白银期货", "美元/盎司", "yahoo", "SI=F"), ("NG_US", "美国天然气期货", "美元/MMBtu", "yahoo", "NG=F"),
                      ("URA", "Global X 铀矿 ETF(URA)", "美元", "yahoo", "URA"), ("XLU", "美国公用事业/电力 ETF(XLU)", "美元", "yahoo", "XLU"),
                      ("DBMF", "管理期货 CTA ETF(DBMF)", "美元", "yahoo", "DBMF"), ("CBON", "中国债券 ETF(CBON)", "美元", "yahoo", "CBON"),
                      ("XME", "金属与矿业 ETF(XME)", "美元", "yahoo", "XME"),
                      ("IG_OAS", "美国投资级信用利差(OAS)", "%", "fred", "BAMLC0A0CM"),
                      ("HY_OAS", "美国高收益信用利差(OAS)", "%", "fred", "BAMLH0A0HYM2")],
    "房地产融资与住房按揭": [],  # 没有日频价格锚点；月度 70 城数据和 LPR 另行处理
}


import os


def curl(url, via_wsl=False):
    if os.name == "posix":
        cmd = ["curl", "-s", "-m", "30", "-A", "Mozilla/5.0", url] if via_wsl else ["curl", "-s", "-m", "30", url]
    else:
        cmd = ["wsl.exe", "-e", "curl", "-s", "-m", "30", "-A", "Mozilla/5.0", url] if via_wsl else ["curl", "-s", "-m", "30", url]
    return subprocess.run(cmd, capture_output=True, timeout=60).stdout.decode("utf-8", "replace")


def fred(code, start, end):
    t = curl(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={code}&cosd={start}&coed={end}")
    rows = list(csv.reader(io.StringIO(t)))
    if not rows or rows[0][0] != "observation_date":
        raise ValueError("FRED 返回的不是 CSV：" + t[:80])
    return [(d, float(v)) for d, v in rows[1:] if v not in ("", ".")]


def yahoo(code, start, end):
    p1 = int(datetime.datetime.fromisoformat(start).timestamp())
    p2 = int(datetime.datetime.fromisoformat(end).timestamp())
    t = curl(f"https://query1.finance.yahoo.com/v8/finance/chart/{code}?period1={p1}&period2={p2}&interval=1d", via_wsl=True)
    r = json.loads(t)["chart"]["result"][0]
    off = r["meta"].get("gmtoffset", 0)
    out = {}
    for ts, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]):
        if c is not None:
            out[datetime.datetime.fromtimestamp(ts + off, datetime.timezone.utc).strftime("%Y-%m-%d")] = round(c, 4)  # 同一天多条取最后一条
    return sorted(out.items())


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", default="2026-10-01")
    ap.add_argument("--end", default="2026-12-04")
    ap.add_argument("--only", default=None, help="只抓这个节点")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    idx_path = OUT / "series_index.json"
    idx = json.loads(idx_path.read_text(encoding="utf-8")) if idx_path.exists() else {}
    for node, items in ANCHORS.items():
        if a.only and node != a.only:
            continue
        for sid, name, unit, src, code in items:
            try:
                rows = (fred if src == "fred" else yahoo)(code, a.start, a.end)
                with (OUT / f"{sid}.csv").open("w", encoding="utf-8", newline="") as f:
                    w = csv.writer(f); w.writerow(["date", "value"]); w.writerows(rows)
                idx[sid] = {"node": node, "name": name, "unit": unit, "source": src, "code": code, "rows": len(rows),
                            "first": rows[0][0] if rows else None, "last": rows[-1][0] if rows else None,
                            "fetched_at": datetime.datetime.now().isoformat(timespec="seconds")}
                print(f"OK   {node[:8]:10}{sid:12}{len(rows):3}行 {rows[0][0]}→{rows[-1][0]}")
            except Exception as e:
                print(f"FAIL {node[:8]:10}{sid:12}{repr(e)[:90]}")
    idx_path.write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
