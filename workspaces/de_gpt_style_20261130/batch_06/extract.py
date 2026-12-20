"""抽出第4、5批里改写出来的“缺口说明／变相防御”句，配上基线原句，分块供复查。"""
import subprocess, re, json, difflib, os

W = 'workspaces/de_gpt_style_20261130/'
OUT = W + 'batch_06/'
RX = re.compile('未取得|未予|未作|未估计|未计算|未量化|未报告|无从|尚未|未能|未核|分开(看|计|记|列|算|读|引|使用|核|取值|统计|考核|审|表述)|仅作|只作|另行|为准|看待')
SPLIT = re.compile(r'(?<=[。；])|\||\n')


def sents(t):
    return [s.strip() for s in SPLIT.split(t) if s.strip()]


jobs = [(base, p) for batch, base in (('batch_04', '7272d70'), ('batch_05', '6d43cf7'))
        for p in open(W + batch + '/pages.txt', encoding='utf8').read().split('\n') if p]
# 单个 git 进程批量取基线内容
raw = subprocess.run(['git', 'cat-file', '--batch'], capture_output=True, timeout=500,
                     input=''.join(f'{b}:{p}\n' for b, p in jobs).encode('utf8')).stdout
olds, pos = [], 0
for _ in jobs:
    nl = raw.index(b'\n', pos)
    size = int(raw[pos:nl].split()[-1])
    olds.append(raw[nl + 1:nl + 1 + size].decode('utf8').replace('\r', ''))
    pos = nl + 2 + size
print('baseline loaded', len(olds), flush=True)

items = []
if True:
    for (base, p), old in zip(jobs, olds):
        cur = open(p, encoding='utf8').read()
        os_, cs = sents(old), sents(cur)
        oset, cset = set(os_), set(cs)
        gone = [s for s in os_ if s not in cset]
        for s in dict.fromkeys(cs):
            if s in oset or not RX.search(s) or s.startswith('#'):
                continue
            m = difflib.get_close_matches(s, gone, n=1, cutoff=0.3)
            # 原文本就有同样的缺口词且几乎没改的，不复查
            if m and difflib.SequenceMatcher(None, m[0], s).ratio() > 0.93:
                continue
            items.append({'id': len(items) + 1, 'page': p, 'old': m[0] if m else '', 'cur': s})

json.dump(items, open(OUT + 'items.json', 'w', encoding='utf8'), ensure_ascii=False, indent=0)

# 按页分块，每块约70句
chunks, cur = [], []
for k, it in enumerate(items):
    cur.append(it)
    nxt = items[k + 1]['page'] if k + 1 < len(items) else None
    if len(cur) >= 60 and nxt != it['page']:
        chunks.append(cur)
        cur = []
if cur:
    chunks.append(cur)
for n, ch in enumerate(chunks, 1):
    lines, page = [], None
    for it in ch:
        if it['page'] != page:
            page = it['page']
            lines.append(f"\n=== {page.split('/')[-1][:-3]} ===")
        lines.append(f"[{it['id']}]\n原: {it['old'] or '（无对应原句）'}\n现: {it['cur']}")
    open(OUT + f'chunk_{n:02d}.txt', 'w', encoding='utf8').write('\n'.join(lines))
print(len(items), 'items', len({i['page'] for i in items}), 'pages', len(chunks), 'chunks')
