"""套用 decisions_*.txt。默认试跑；加 --write 才改页面。"""
import json, re, sys, glob, collections

D = 'workspaces/de_gpt_style_20261130/batch_06/'
items = {i['id']: i for i in json.load(open(D + 'items.json', encoding='utf8'))}
dec = {}
bad = []
for f in sorted(glob.glob(D + 'decisions_*.txt')):
    for l in open(f, encoding='utf-8-sig').read().split('\n'):
        l = l.strip()
        if not l:
            continue
        p = l.split('|', 2)
        k = p[0].strip(' []')
        if not k.isdigit() or len(p) < 2 or p[1] not in ('删', '留', '改'):
            bad.append((f[-6:], l[:80]))
            continue
        dec[int(k)] = (p[1], p[2].strip() if len(p) > 2 else '')
override = {}
try:
    for l in open(D + 'override.txt', encoding='utf8').read().split('\n'):
        if l.strip():
            p = l.split('|', 2)
            override[int(p[0])] = (p[1], p[2] if len(p) > 2 else '')
except FileNotFoundError:
    pass
dec.update(override)

NUM = re.compile(r'\d+(?:[.,]\d+)*')
KEEP = re.compile(r'\]\([^)]*\)|\[S-[A-Za-z0-9\-]+\]|S-[A-Z][A-Z0-9\-]{3,}|https?://[^\s)\]]+|<a id="[^"]+">')
NEG = ['未必', '不一定', '不能', '不是', '不代表', '不等于', '并非']


def check(it, act, new):
    cur, old = it['cur'], it['old']
    both = cur + old
    why = []
    if act == '删':
        if KEEP.search(cur):
            why.append('删掉链接/来源')
    elif act == '改':
        if not new:
            return ['空改写']
        for t in KEEP.findall(cur):
            if t not in new:
                why.append('丢链接 ' + t[:30])
        extra = set(NUM.findall(new)) - set(NUM.findall(both))
        if extra:
            why.append('新数字 ' + ','.join(extra))
        for w in NEG:
            if new.count(w) > cur.count(w) and w not in old:
                why.append('新否定 ' + w)
        if len(new) > max(len(cur), len(old)) + 12:
            why.append('变长')
        if new.count('**') % 2 != cur.count('**') % 2:
            why.append('加粗不成对')
        if cur.count('|') != new.count('|'):
            why.append('表格线')
    return why


def punct(cur, new):
    """沿用现句的结尾标点。"""
    end = cur[-1] if cur[-1] in '。；' else ''
    new = new.rstrip('。；')
    return new + end


rejected, stats = [], collections.Counter()
missing = [k for k in items if k not in dec]
pages = collections.defaultdict(list)
for k, it in items.items():
    act, new = dec.get(k, ('留', ''))
    if act == '改':
        if it['cur'].startswith('**') and it['cur'].count('**') % 2 and not new.startswith('**'):
            new = '** ' + new
        new = punct(it['cur'], new) if new else new
        if new == it['cur']:
            act = '留'
    why = check(it, act, new)
    if why and k not in override:
        rejected.append((k, act, why, it, new))
        stats['拦下'] += 1
        continue
    stats[act] += 1
    if act != '留':
        pages[it['page']].append((k, it['cur'], act, new))


def locate(text, cur):
    """只认整句：前面是句界，后面也到句界。"""
    i = text.find(cur)
    while i >= 0:
        before = text[:i].rstrip(' \t')
        after = text[i + len(cur):].lstrip(' \t')
        if (not before or before[-1] in '。；|\n') and (cur[-1] in '。；' or not after or after[0] in '|\n'):
            return i
        i = text.find(cur, i + 1)
    return -1


def strip_copy(text, i, cur, new):
    """改写句如果重抄了紧邻的前一句或后一句，去掉重抄部分；返回 None 表示整句可删。"""
    prev = [s for s in re.split(r'(?<=[。；])|\||\n', text[:i]) if s.strip()]
    nxt = [s for s in re.split(r'(?<=[。；])|\||\n', text[i + len(cur):]) if s.strip()]
    core = new.rstrip('。；')
    for s in (prev[-1:] + nxt[:1]):
        s = s.strip().rstrip('。；')
        if len(s) < 8:
            continue
        if core == s:
            return None
        if core.startswith(s) and core[len(s)] in '，；。':
            new = new[len(s) + 1:].lstrip()
            core = new.rstrip('。；')
        elif core.endswith(s) and core[-len(s) - 1] in '；。':
            new = core[:-len(s) - 1] + (new[-1] if new[-1] in '。；' else '')
            core = new.rstrip('。；')
    return new


def delete(text, cur):
    i = locate(text, cur)
    if i < 0:
        return None
    a = text.rfind('\n', 0, i) + 1
    b = text.find('\n', i)
    b = len(text) if b < 0 else b
    line = text[a:b]
    j = i - a
    head, tail = line[:j], line[j + len(cur):]
    keep = '**' if cur.startswith('**') and cur.count('**') % 2 else ''
    head += keep
    if line.lstrip().startswith('|'):
        if head.rstrip().endswith('|') and (tail.lstrip().startswith('|') or not tail.strip()):
            return None  # 单元格会空
        if tail.lstrip().startswith('|') and head.rstrip().endswith('；'):
            head = head.rstrip()[:-1] + ' '
        return text[:a] + head + tail + text[b:]
    if not tail.strip() and head.rstrip().endswith('；'):
        head = head.rstrip()[:-1] + '。'
    new = (head + tail.lstrip() if head.endswith(('。', '；', ' ')) or not head else head + tail).rstrip()
    if re.fullmatch(r'\s*(?:[-*>]|\d+\.)?\s*(?:\*\*[^*]{0,30}\*\*[：:。]?)?\s*', new):
        # 只剩标签或列表符号：整行去掉
        end = b + 1
        if (a == 0 or text[:a].endswith('\n\n')) and text[end:end + 1] == '\n':
            end += 1
        return text[:a] + text[end:]
    return text[:a] + new + text[b:]


write = '--write' in sys.argv
notfound = []
for p, ops in pages.items():
    t = open(p, encoding='utf8', newline='').read()
    crlf = '\r\n' in t
    t = t.replace('\r\n', '\n')
    for k, cur, act, new in ops:
        if act == '改':
            i = locate(t, cur)
            if i < 0:
                r = None
            else:
                new = strip_copy(t, i, cur, new)
                r = delete(t, cur) if new is None else t[:i] + new + t[i + len(cur):]
        else:
            r = delete(t, cur)
        if r is None:
            notfound.append((k, p.split('/')[-1], act, cur[:80]))
        else:
            t = r
    if write:
        t = re.sub(r'(?m)^updated: .*$', lambda m: re.sub(r'\d{4}-\d{2}-\d{2}', '2026-12-03', m[0]), t, count=1)
        open(p, 'w', encoding='utf8', newline='').write(t.replace('\n', '\r\n') if crlf else t)

print(dict(stats), 'missing', len(missing), missing[:20], 'badlines', len(bad), bad[:5])
print('notfound', len(notfound))
for x in notfound:
    print(' ', x)
with open(D + 'rejected.txt', 'w', encoding='utf8') as f:
    for k, act, why, it, new in rejected:
        f.write(f"[{k}] {act} {why} {it['page'].split('/')[-1][:-3]}\n原: {it['old']}\n现: {it['cur']}\n拟: {new}\n")
import random
random.seed(1)
alld = [(k, c, a, n) for ops in pages.values() for k, c, a, n in ops]
with open(D + 'sample.txt', 'w', encoding='utf8') as f:
    for k, c, a, n in sorted(random.sample(alld, min(90, len(alld)))):
        f.write(f"[{k}] {a}\n原: {items[k]['old'][:200]}\n现: {c[:220]}\n" + (f"拟: {n[:220]}\n" if a == '改' else ''))
