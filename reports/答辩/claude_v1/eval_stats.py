"""Recompute the live-eval summary numbers used in the deck.

Reads the frozen 135-news edition embedded in workspaces/eval_demo/index.html.
Same filters and grouping as workspaces/eval_demo/{independent_events_v7,asset_weighted_v7}.py.
Read-only: prints tables, writes eval_stats.json next to this file.
"""
from pathlib import Path
import json, statistics as st, collections as co, random
from datetime import datetime

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
src = ROOT / 'workspaces/eval_demo/index.html'
es = json.JSONDecoder().raw_decode(src.read_text(encoding='utf8').split('const events=')[1])[0]
WS = ['30m', '1h', '2h', '4h', '1d']
SECS = [1800, 3600, 7200, 14400, 86400]
GS = ['G1', 'G2', 'G3', 'G4', 'G5']


def ts(x):
    return datetime.fromisoformat(x).timestamp()


def proxy(a):
    t, n = a['ticker'], a['name']
    return t in ['CNY=X', '511260.SS', '159928.SZ'] or (t, n) in [
        ('ZT=F', '联邦基金期货'), ('DX-Y.NYB', '美元/日元'), ('ES=F', '标普500通信服务板块')]


# Manual grouping from audit_v7 (zero-based indices in the frozen edition).
repeats = [[64, 65], [92, 93], [97, 96], [105, 104], [120, 118], [124, 123], [126, 127]]
releases = [[17, 16], [26, 25, 24], [27, 28], [33, 32], [63, 62], [69, 70], [86, 87, 88, 89, 85],
            [100, 101, 102], [117, 116], [129, 130]]
story = {i: c[0] for c in repeats for i in c}
event = {i: c[0] for c in repeats + releases for i in c}
order = {i: j for c in repeats for j, i in enumerate(c)}


def per_event(g, models=None):
    """Event-equal-weighted returns for one group. Returns {window: {event_id: ret}} plus counts."""
    seen, answered, traded, items = set(), set(), set(), []
    for i in sorted(range(len(es)), key=lambda i: (es[i]['time'], order.get(i, 0))):
        e = es[i]
        for r in e['runs']:
            m = r['m']
            if models and m not in models:
                continue
            key = (story.get(i, i), m)
            if r['g'] != g or not r['ok'] or key in seen:
                continue
            seen.add(key)
            eid = event.get(i, i)
            answered.add(eid)
            if not r['signals']:
                continue
            traded.add(eid)
            for j, a in enumerate(r['a']):
                if not a['bad'] and a['start'] and a['ticker'] and not proxy(a):
                    items.append((ts(a['start']), e['time'], e['id'], j, i, m, a))
    out = {}
    for w, dur in zip(WS, SECS):
        locked, assets = {}, co.defaultdict(list)
        for start, _, _, _, i, m, a in sorted(items, key=lambda x: x[:-1]):
            key = m, a['ticker']
            if start < locked.get(key, 0):
                continue
            x = a['w'].get(w)
            valid = x and 0 <= x[3] <= 60
            locked[key] = ts(x[2]) if valid else start + dur
            if valid:
                assets[i, m].append(x[0])
        updates = co.defaultdict(list)
        for (i, m), v in assets.items():
            updates[event.get(i, i), m].append(st.mean(v))
        models_ = co.defaultdict(list)
        for (eid, m), v in updates.items():
            models_[eid].append(st.mean(v))
        out[w] = {eid: st.mean(v) for eid, v in models_.items()}
    return out, len(answered), len(traded)


def boot(vals, n=4000, seed=7):
    if len(vals) < 3:
        return None
    rnd = random.Random(seed)
    means = sorted(st.mean(rnd.choices(vals, k=len(vals))) for _ in range(n))
    return means[int(n * .05)], means[int(n * .95)]


def latency():
    lat, tok = co.defaultdict(list), {}
    for e in es:
        for r in e['runs']:
            if r['ok']:
                lat[r['g']].append(r['t'])
    return {g: dict(n=len(v), median=st.median(v), p90=sorted(v)[int(len(v) * .9)]) for g, v in sorted(lat.items())}


def main():
    res = {'n_news': len(es), 'n_events': len({event.get(i, i) for i in range(len(es))}),
           'span': [es[-1]['time'], es[0]['time']], 'groups': {}, 'latency': latency()}
    print(f"{res['n_news']} news -> {res['n_events']} events, {res['span'][0]} .. {res['span'][1]}\n")
    print('Event-equal-weighted mean signed return, % (n events with a valid trade) [90% bootstrap CI]')
    for g in GS:
        out, ans, trd = per_event(g)
        row = {'answered': ans, 'traded': trd, 'w': {}}
        cells = []
        for w in WS:
            v = list(out[w].values())
            if v:
                ci = boot(v)
                hit = sum(x > 0 for x in v) / len(v)
                row['w'][w] = dict(mean=st.mean(v), median=st.median(v), n=len(v), ci=ci, hit=hit)
                cells.append(f"{w} {st.mean(v):+.3f} ({len(v)}) med {st.median(v):+.3f} hit {hit:.0%}"
                             + (f" [{ci[0]:+.2f},{ci[1]:+.2f}]" if ci else ''))
        res['groups'][g] = row
        print(g, f'answered {ans} traded {trd}')
        for c in cells:
            print('   ', c)
    print('\nLatency (s):')
    for g, d in res['latency'].items():
        print(f"  {g} n={d['n']} median={d['median']:.1f} p90={d['p90']:.1f}")
    (HERE / 'eval_stats.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf8')


if __name__ == '__main__':
    main()
