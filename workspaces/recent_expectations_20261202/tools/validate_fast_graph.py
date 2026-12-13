"""校验快图 v3（shocks.jsonl + nodes/*.jsonl + claims/*.jsonl + expectations/*.jsonl）的拓扑、外键、数值与时间一致性。

用法（在 wt-recent 根目录）：
  python3 workspaces/recent_expectations_20261202/tools/validate_fast_graph.py [--as-of 2026-12-03]
"""
import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
RECENT = ROOT / "graph" / "50_recent"
CATALOG = ROOT / "graph" / "00_start" / "catalog_index.json"
GPT_STYLE_RE = re.compile(
    r"不能据此|尚不足以|不代表|不等于|不等同于|不能由此|不声称|不挂接|不挂.{0,4}节点|留空|已打开|所开研报|未将.{0,12}写成|不外推|不推定|须逐家|不能将.{0,8}概括|http://|https://"
)


def load_catalog_nodes():
    d = json.loads(CATALOG.read_text(encoding="utf-8"))
    nodes = {}
    for g in d.get("concepts", []):
        for it in g.get("items", []):
            nodes[it["name"]] = "对象"
    for g in d.get("mechanisms", []):
        for it in g.get("items", []):
            nodes[it["name"]] = "关系"
    return nodes


def num(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "").strip())
    except Exception:
        return None


def read_jsonl(path):
    rows = []
    if not path.exists():
        return rows
    for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        s = line.strip()
        if not s:
            continue
        rows.append((idx, json.loads(s)))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--as-of", default=None, help="检查是否存在晚于该日期的记录")
    a = ap.parse_args()

    cat_nodes = load_catalog_nodes()
    errors, warns = [], []

    shocks = {}
    shock_path = RECENT / "shocks.jsonl"
    if not shock_path.exists():
        errors.append("缺少 shocks.jsonl")
    else:
        for idx, s in read_jsonl(shock_path):
            sid = s.get("shock_id")
            if not sid:
                errors.append(f"shocks.jsonl:{idx} 缺少 shock_id")
                continue
            if sid in shocks:
                errors.append(f"shocks.jsonl:{idx} shock_id 重复: {sid}")
            shocks[sid] = s
            if a.as_of and (s.get("date") or "") > a.as_of:
                errors.append(f"shocks.jsonl:{idx} 超过 as_of({a.as_of}): {sid} ({s.get('date')})")
            m_gpt = GPT_STYLE_RE.findall(str(s.get("gist") or ""))
            if m_gpt:
                warns.append(f"shocks.jsonl:{idx} {sid} gist 含 GPT味/审计词 {m_gpt}")
            b, act, dev = s.get("baseline") or {}, s.get("actual") or {}, s.get("deviation") or {}
            bn, an = num(b.get("value")), num(act.get("value"))
            if bn is not None and an is not None and (b.get("unit") or "") == (act.get("unit") or ""):
                diff = an - bn
                dirn = dev.get("direction") or ""
                if "高于" in dirn and not (diff > 0):
                    errors.append(f"shocks.jsonl:{idx} {sid} 方向'高于'与数值({an} vs {bn})矛盾")
                elif "低于" in dirn and not (diff < 0):
                    errors.append(f"shocks.jsonl:{idx} {sid} 方向'低于'与数值({an} vs {bn})矛盾")
                elif "符合" in dirn and abs(diff) > abs(bn) * 0.02:
                    warns.append(f"shocks.jsonl:{idx} {sid} 方向'符合'但差值较大({an} vs {bn})")

    node_dir = RECENT / "nodes"
    node_count = entry_count = 0
    for p in sorted(node_dir.glob("*.jsonl")) if node_dir.exists() else []:
        node_name = p.stem.replace("／", "/")
        node_count += 1
        if node_name not in cat_nodes:
            errors.append(f"nodes/{p.name}: 节点名({node_name})不在慢层 catalog_index.json 中")
        expected_type = cat_nodes.get(node_name)
        seen_ids = set()
        for idx, r in read_jsonl(p):
            entry_count += 1
            eid = r.get("entry_id")
            if eid in seen_ids:
                errors.append(f"nodes/{p.name}:{idx} entry_id 重复: {eid}")
            seen_ids.add(eid)
            if r.get("node") != node_name:
                errors.append(f"nodes/{p.name}:{idx} node 字段({r.get('node')})与文件名不一致")
            if expected_type and r.get("node_type") != expected_type:
                errors.append(f"nodes/{p.name}:{idx} node_type({r.get('node_type')})与慢层({expected_type})不一致")
            sid = r.get("shock_id")
            if sid not in shocks:
                errors.append(f"nodes/{p.name}:{idx} shock_id 不存在: {sid}")
            else:
                sdate = shocks[sid].get("date") or ""
                edate = r.get("date") or ""
                if edate and sdate and edate < sdate:
                    errors.append(f"nodes/{p.name}:{idx} 条目日期({edate})早于冲击日期({sdate})")
            if a.as_of and (r.get("date") or "") > a.as_of:
                errors.append(f"nodes/{p.name}:{idx} 超过 as_of({a.as_of}): {r.get('date')}")
            for fld in ("node_note", "gist"):
                m_gpt = GPT_STYLE_RE.findall(str(r.get(fld) or ""))
                if m_gpt:
                    warns.append(f"nodes/{p.name}:{idx} {fld} 含 GPT味/审计词 {m_gpt}")

    claim_dir = RECENT / "claims"
    claim_count = 0
    for p in sorted(claim_dir.glob("*.jsonl")) if claim_dir.exists() else []:
        node_name = p.stem.replace("／", "/")
        if node_name not in cat_nodes:
            errors.append(f"claims/{p.name}: 节点名({node_name})不在慢层 catalog_index.json 中")
        for idx, c in read_jsonl(p):
            claim_count += 1
            lsid = c.get("latest_shock_id")
            if lsid and lsid not in shocks:
                errors.append(f"claims/{p.name}:{idx} latest_shock_id 不存在: {lsid}")
            if a.as_of and (c.get("as_of") or "") > a.as_of:
                errors.append(f"claims/{p.name}:{idx} 超过 as_of({a.as_of}): {c.get('as_of')}")
            m_gpt = GPT_STYLE_RE.findall(str(c.get("thesis") or ""))
            if m_gpt:
                warns.append(f"claims/{p.name}:{idx} thesis 含 GPT味/审计词 {m_gpt}")
            ws = c.get("watch_signals")
            if ws is not None and not (isinstance(ws, list) and all(isinstance(x, str) for x in ws)):
                errors.append(f"claims/{p.name}:{idx} watch_signals 须为字符串列表")

    VALID_EXP_TYPES = {"共识与目标", "市场隐含", "情景阈值", "催化窗口"}
    VALID_HOLDER_TYPES = {"机构/研究观点", "公司指引/目标", "市场报价隐含", "卖方共识", "公司目标"}
    exp_dir = RECENT / "expectations"
    exp_count = 0
    for p in sorted(exp_dir.glob("*.jsonl")) if exp_dir.exists() else []:
        node_name = p.stem.replace("／", "/")
        if node_name not in cat_nodes:
            errors.append(f"expectations/{p.name}: 节点名({node_name})不在慢层 catalog_index.json 中")
        expected_type = cat_nodes.get(node_name)
        seen_e = set()
        for idx, ex in read_jsonl(p):
            exp_count += 1
            eid = ex.get("exp_id")
            if not eid:
                errors.append(f"expectations/{p.name}:{idx} 缺少 exp_id")
            elif (eid, ex.get("as_of")) in seen_e:
                errors.append(f"expectations/{p.name}:{idx} (exp_id, as_of) 重复: {eid}@{ex.get('as_of')}")
            seen_e.add((eid, ex.get("as_of")))
            if ex.get("node") != node_name:
                errors.append(f"expectations/{p.name}:{idx} node 字段({ex.get('node')})与文件名不一致")
            if expected_type and ex.get("node_type") != expected_type:
                errors.append(f"expectations/{p.name}:{idx} node_type({ex.get('node_type')})与慢层({expected_type})不一致")
            etp = ex.get("type")
            if etp not in VALID_EXP_TYPES:
                errors.append(f"expectations/{p.name}:{idx} 非法 type: {etp}（须为 {sorted(VALID_EXP_TYPES)}）")
            if a.as_of and (ex.get("as_of") or "") > a.as_of:
                errors.append(f"expectations/{p.name}:{idx} 超过 as_of({a.as_of}): {ex.get('as_of')}")
            sdate = (ex.get("source_date") or "").strip()
            if not sdate:
                errors.append(f"expectations/{p.name}:{idx} {eid} 缺少原始发布日 source_date")
            elif ex.get("as_of") and sdate > ex["as_of"]:
                errors.append(f"expectations/{p.name}:{idx} {eid} source_date({sdate})晚于 as_of({ex['as_of']})")
            src = ex.get("source")
            if not isinstance(src, dict) or not (src.get("article_id") or src.get("url")) or not src.get("title"):
                errors.append(f"expectations/{p.name}:{idx} {eid} 缺少独立 source 对象（须含 title 及 article_id 或 url）")
            # 按 4 类分别检查核心非空字段（防止空壳预期通过校验）
            if etp == "共识与目标":
                for req in ("scope", "metric", "expected", "holder"):
                    if not str(ex.get(req) or "").strip():
                        errors.append(f"expectations/{p.name}:{idx} {eid} 共识与目标缺少必填字段 {req}")
                ht = ex.get("holder_type")
                if ht and ht not in VALID_HOLDER_TYPES:
                    errors.append(f"expectations/{p.name}:{idx} {eid} 非法 holder_type: {ht}")
            elif etp == "市场隐含":
                for req in ("metric", "priced_in"):
                    if not str(ex.get(req) or "").strip():
                        errors.append(f"expectations/{p.name}:{idx} {eid} 市场隐含缺少必填字段 {req}")
            elif etp == "情景阈值":
                for req in ("metric", "condition", "expected_impact"):
                    if not str(ex.get(req) or "").strip():
                        errors.append(f"expectations/{p.name}:{idx} {eid} 情景阈值缺少必填字段 {req}")
            elif etp == "催化窗口":
                for req in ("window_date", "event_desc"):
                    if not str(ex.get(req) or "").strip():
                        errors.append(f"expectations/{p.name}:{idx} {eid} 催化窗口缺少必填字段 {req}")
            for fld in ("expected", "priced_in", "condition", "expected_impact", "event_desc", "key_focus", "revision_note", "divergence"):
                m_gpt = GPT_STYLE_RE.findall(str(ex.get(fld) or ""))
                if m_gpt:
                    warns.append(f"expectations/{p.name}:{idx} {fld} 含 GPT味/审计词 {m_gpt}")

    print(f"校验汇总：shocks={len(shocks)}，nodes={node_count}（条目 {entry_count}），claims={claim_count}，expectations={exp_count}")
    if warns:
        print(f"警告 {len(warns)} 条：")
        for w in warns:
            print("  [WARN]", w)
    if errors:
        print(f"错误 {len(errors)} 条：", file=sys.stderr)
        for e in errors:
            print("  [ERR]", e, file=sys.stderr)
        sys.exit(1)
    print("校验通过：0 错误。")


if __name__ == "__main__":
    main()
