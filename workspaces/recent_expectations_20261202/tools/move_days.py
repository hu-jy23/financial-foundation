"""用锚定指标的日度序列找出过去一个月的大波动日，作为逐日查新闻的清单。

用法（在 wt-recent 根目录，Python 命令前加 PYTHONUTF8=1）：
  python workspaces/recent_expectations_20261202/tools/move_days.py [--z 1.3] [--max 10]
输出：workspaces/recent_expectations_20261202/jobs/move_days.json
规则：日变动（价格用百分比，收益率用 bp）除以 2026-10-01 以来日变动的标准差，|z| 不小于阈值的日子入选，
窗口 2026-11-03 至 2026-12-03，每个序列最多取 |z| 最大的 --max 个。
"""
import argparse
import csv
import json
import pathlib
import statistics
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
SER = ROOT / "graph" / "50_recent" / "series"
OUT = ROOT / "workspaces" / "recent_expectations_20261202" / "jobs"
# 节点 -> 主要锚定序列（用来找大波动日）；其余序列作为背景
PRIMARY = {
    "黄金": ["GOLD_FUT"],
    "货币政策冲击的期限结构传导": ["DGS2", "DGS10"],
    "原油供给冲击的宏观传导": ["BRENT_FUT", "BRENT_FRED"],
    "CoreWeave": ["CRWV"],
    "HBM与存储芯片": ["MU", "SKH"],
    "比特币": ["BTC"],
    "日本银行与YCC": ["USDJPY", "NIKKEI"],
    "人民币与离岸人民币": ["USDCNY_YH"],
    "云服务与超大规模云厂商": ["ORCL", "MSFT"],
}
BP = {"DGS2", "DGS10", "DFEDTARU", "SOFR", "IORB", "REAL10"}


def load(sid):
    with (SER / f"{sid}.csv").open(encoding="utf-8") as f:
        r = csv.reader(f); next(r)
        return [(d, float(v)) for d, v in r]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--z", type=float, default=1.3)
    ap.add_argument("--max", type=int, default=10)
    a = ap.parse_args()
    out = {}
    for node, sids in PRIMARY.items():
        out[node] = {}
        for sid in sids:
            s = load(sid)
            ch = []
            for (d0, v0), (d1, v1) in zip(s, s[1:]):
                ch.append((d1, (v1 - v0) * 100 if sid in BP else (v1 / v0 - 1) * 100, v1))
            sd = statistics.pstdev([c for _, c, _ in ch]) or 1
            win = [(d, c, v, c / sd) for d, c, v in ch if "2026-11-03" <= d <= "2026-12-03"]
            pick = sorted([w for w in win if abs(w[3]) >= a.z], key=lambda w: -abs(w[3]))[: a.max]
            pick.sort()
            out[node][sid] = {"unit": "bp" if sid in BP else "%", "sigma": round(sd, 3),
                              "days": [{"date": d, "change": round(c, 2), "close": round(v, 4), "z": round(z, 2)} for d, c, v, z in pick]}
            print(f"{node[:8]:10}{sid:11}σ={sd:.2f}{'bp' if sid in BP else '%'}  " +
                  "  ".join(f"{d[5:]} {c:+.1f}" for d, c, _, _ in pick))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "move_days.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
