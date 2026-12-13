"""Read only the four approved inputs. Timestamps in the DB are UTC microseconds."""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
_early = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # never create __pycache__ next to the shared schema
sys.path.insert(0, str(HERE.parent))
try:
    import schemas
finally:
    sys.path.pop(0)
    sys.dont_write_bytecode = _early

BJT = dt.timezone(dt.timedelta(hours=8))
EPOCH = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)


def instant(value: str) -> int:
    """Mandatory offset. Reject fractional seconds beyond storage precision."""
    if not isinstance(value, str) or not re.fullmatch(
        r'\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-]\d\d:\d\d)', value
    ):
        raise ValueError('expected an ISO-8601 timestamp with UTC offset')
    return (dt.datetime.fromisoformat(value.replace('Z', '+00:00')) - EPOCH) // dt.timedelta(microseconds=1)


def stamp(value, *, local=False):
    s = str(value or '').strip()
    if re.fullmatch(r'\d{4}-\d\d-\d\d', s):
        s += 'T23:59:59+08:00'
    if s.endswith(' BJT'):
        s = s[:-4] + '+08:00'
    if local and re.fullmatch(r'\d{4}-\d\d[T ]\d\d:\d\d(:\d\d)?', s):
        s += '+08:00'
    instant(s)
    return dt.datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(BJT).isoformat()


@dataclass(frozen=True)
class Document:
    doc_id: str
    source_kind: str
    title: str
    author: str
    published_at_iso: str
    url: str
    body_text: str

    def __post_init__(self):
        instant(self.published_at_iso)
        if not self.doc_id.strip() or not self.body_text.strip() or not self.source_kind:
            raise ValueError('incomplete document')


def stream_doc(item):
    body = str(item.get('body_text') or item.get('body') or item.get('text') or '').strip()
    return Document(str(item.get('doc_id') or item.get('event_id') or ''),
                    str(item.get('source_kind') or 'stream'), str(item.get('title') or body[:64]),
                    str(item.get('author') or ''), stamp(item.get('published_at') or item.get('published_at_iso')),
                    str(item.get('url') or ''), body)


def clean(md):
    # Drop site chrome, acquisition times, links to later local cataloguing and images.
    md = md.replace('\r', '').strip()
    md = re.sub(r'^# [^\n]*\n', '', md).lstrip()
    if re.match(r'^- (类型|页面显示时间|原文|日期|作者|发布时间)', md):
        md = re.sub(r'^(?:- [^\n]*\n)+', '', md)
    md = re.split(r'\n(?:风险提示及免责条款|以上精彩内容来自|更详细的解读，)', md)[0]
    md = re.sub(r'!\[[^\]]*\]\([^)]+\)', '', md)
    md = re.sub(r'\[([^\]]*)\]\([^)]+\)', r'\1', md)
    return html.unescape(re.sub(r'\n{3,}', '\n\n', md)).strip()


def archived(item, md, vip):
    meta = {**item, **(item.get('selection') or {})}
    def header(key):
        m = re.search(r'^- (?:' + key + r')[：:]\s*([^\n]+)', md, re.M)
        return m[1].strip() if m else ''
    title = meta.get('title') or (md.splitlines() or [''])[0].lstrip('# ').strip()
    url = meta.get('url') or ''
    if not url:
        m = re.search(r'https://wallstreetcn\.com/(?:premium/)?articles/\d+', md)
        url = m[0] if m else ''
    ident = meta.get('article_id') or meta.get('id') or url.split('?')[0].rstrip('/').split('/')[-1]
    if not ident or not title:
        raise ValueError('unidentified article')
    if vip:
        time = stamp(meta.get('display_time_bjt') or meta.get('display_date'), local=True)
    else:
        time = stamp(meta.get('page_display_time') or meta.get('display_time_bjt')
                     or meta.get('published_at') or header('页面显示时间|发布时间')
                     or meta.get('display_date'), local=True)
    author = meta.get('author') or meta.get('page_byline') or header('页面署名|作者')
    kind = 'vip' if vip else 'free'
    return Document(f'wscn-{kind}-{ident}', kind + '_article', title, author, time, url, clean(md))


def git_free(root, stats):
    """Sparse/WSL checkout: read only article.md + metadata.json blobs from this worktree's HEAD."""
    repo = root.parents[1]
    gitdir = repo / '.git'
    if gitdir.is_file():
        raw = gitdir.read_text().strip().removeprefix('gitdir: ')
        if re.match(r'^[A-Za-z]:[/\\]', raw):
            raw = '/mnt/' + raw[0].lower() + raw[2:].replace('\\', '/')
        gitdir = repo / raw
    if not gitdir.exists():
        return
    cmd = ['git', '--no-optional-locks', '--git-dir='+str(gitdir)]
    def git(*args, data=None):
        return subprocess.check_output(cmd+list(args),input=data,cwd=repo)
    rev = git('rev-parse','HEAD').decode().strip()
    stats['free_git_revision'] = rev
    prefix = (root/'SourcePost').relative_to(repo).as_posix()+'/'
    files = {}
    for line in git('ls-tree','-rz',rev,'--',prefix).split(b'\0'):
        if not line:
            continue
        attrs, path = line.decode().split('\t',1)
        rel = path.removeprefix(prefix)
        if rel.count('/') == 1 and rel.split('/')[1] in ('article.md','metadata.json'):
            files[rel] = attrs.split()[2]
    if not files:
        return
    blobs = git('cat-file','--batch',data=''.join(h+'\n' for h in files.values()).encode())
    offset = 0
    for path in files:
        end = blobs.index(b'\n', offset)
        size = int(blobs[offset:end].split()[-1])
        files[path] = blobs[end+1:end+1+size].decode('utf-8-sig')
        offset = end+2+size
    for key, md in files.items():
        if key.endswith('/article.md'):
            yield md, json.loads(files.get(key.rsplit('/',1)[0]+'/metadata.json','{}'))


def free_pairs(root, stats):
    if not (root/'SourcePost').exists():
        yield from git_free(root, stats)
        return
    for p in sorted((root/'SourcePost').glob('*/article.md')):
        meta = p.with_name('metadata.json')
        yield p.read_text(encoding='utf-8-sig'), json.loads(meta.read_bytes()) if meta.exists() else {}


def daily(x, kind):
    when = stamp(x.get('time_bjt') or x.get('published_at') or x.get('date'), local=True)
    title = (x.get('title') or '').strip()
    url = x.get('uri') or x.get('url') or ''
    if kind == 'macro':
        prefix, source = 'macro', 'macro_calendar'
        country = x.get('country') or ''
        if not title.startswith(country):
            title = country + ' ' + title
        fields = [('actual','公布'),('forecast','预期'),('previous','前值'),('unit','单位')]
        body = ' '.join([title]+[f'{label} {x[k]}' for k,label in fields if x.get(k) not in ('',None)])
        url = url or 'https://wallstreetcn.com/calendar'
    elif kind == 'lives':
        prefix, source = 'live', 'live_flash'
        body = x.get('text') or x.get('body') or title
    else:
        prefix = 'vip' if x.get('is_vip') else 'free'
        source = prefix+'_article'
        body = x.get('body') or x.get('summary') or title
        if not x.get('body'):
            source = 'article_summary'
    if not x.get('id'):
        raise ValueError('missing id')
    return Document(f'wscn-{prefix}-{x["id"]}', source, title or body[:60],
                    x.get('author') or '华尔街见闻', when, url, body.strip())


def archives(stats):
    root = schemas.VIP_ARCHIVE_ROOT
    manifest = root/'维护/manifest.json'
    if manifest.exists():
        for item in json.loads(manifest.read_bytes())['articles']:
            path = root/'SourcePost'/item['folder']/'article.md'
            if not path.resolve().is_relative_to((root/'SourcePost').resolve()):
                raise ValueError('invalid VIP folder')
            yield archived(item, path.read_text(encoding='utf-8-sig'), True)
    for md, meta in free_pairs(schemas.FREE_ARCHIVE_ROOT, stats):
        try:
            yield archived(meta, md, False)
        except ValueError:
            stats['skipped_free'] = stats.get('skipped_free', 0)+1
    for pattern in ('day_*.json','articles_*.json'):
        for path in sorted(schemas.WSCN_JOBS_ROOT.glob(pattern)):
            data = json.loads(path.read_bytes())
            for kind in ('lives','macro','articles'):
                for x in data.get(kind, []):
                    yield daily(x, kind)


def chunks(doc):
    text = doc.body_text.strip()
    if len(text) <= 700:
        yield text
        return
    start = 0
    while len(text) - start > 700:
        high = start+700
        low = start+500
        stop = -1
        for boundary in ('\n#', '\n\n','\n','。','！','？','；',' '):
            pos = text.rfind(boundary,low,high)
            if pos >= 0:
                stop = pos+1
                break
        if stop < 0:
            stop = high
        if len(text)-stop < 120:
            stop = len(text)-120
        yield text[start:stop].strip()
        start = stop-80
    yield text[start:].strip()


WORDS = re.compile(r'[a-z0-9]+|[\u3400-\u9fff]+')
def terms(text, query=False):
    """Safe FTS tokens: Latin tickers and Chinese unigram/bigram/trigram."""
    for word in WORDS.findall(unicodedata.normalize('NFKC',text).lower()):
        if word.isascii():
            yield word
        else:
            for n in range(2 if query and len(word)>1 else 1, min(3,len(word))+1):
                for i in range(len(word)-n+1):
                    yield word[i:i+n]
