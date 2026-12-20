"""Offline Antigravity archive and handoff. Standard library, Python 3.10+."""
import argparse, collections, datetime as dt, hashlib, html, json, os, re, shutil, sqlite3, sys
from pathlib import Path
from contextlib import closing
from urllib.parse import unquote, urlparse
from itertools import islice

HOME=Path.home()
SOURCE=HOME/'.gemini/antigravity'
DEST=HOME/'.local/share/antigravity-migrate'
HERE=Path(__file__).resolve().parent
TZ=dt.timezone(dt.timedelta(hours=8))


def fields(data):
    it=iter(data)
    def var():
        value=0
        for shift in range(0,70,7):
            x=next(it,None)
            if x is None: raise ValueError()
            value|=(x&127)<<shift
            if x<128:return value
        raise ValueError()
    for a in it:
        tag=a if a<128 else (a&127)+(var()<<7)
        kind=tag%8
        if not tag//8:raise ValueError()
        if kind==0:
            yield tag//8,var()
        else:
            size=var() if kind==2 else {1:8,5:4}.get(kind,-1)
            if not 0<=size<=len(data):raise ValueError()
            part=bytes(islice(it,size))
            if len(part)!=size:raise ValueError()
            yield tag//8,part


def ro(p):
    suffix='' if p.with_name(p.name+'-wal').exists() else '&immutable=1'
    return sqlite3.connect(p.resolve().as_uri()+'?mode=ro'+suffix,uri=True,timeout=10)


def snapshot(src,dst):
    dst.parent.mkdir(parents=True,exist_ok=True)
    with closing(ro(src)) as a, closing(sqlite3.connect(dst)) as b:
        a.backup(b,pages=256)
        if b.execute('pragma quick_check').fetchone()!=('ok',):raise ValueError('SQLite check failed')

def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as fd:
        for chunk in iter(lambda:fd.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()


def backup(src,dst,only=None):
    dst.mkdir(mode=0o700,parents=True,exist_ok=False)
    for p in sorted((src/'conversations').glob('*.db')):
        ident=p.stem
        if only and ident!=only:continue
        if p.is_symlink() or not re.fullmatch(r'[a-fA-F0-9-]{36}',ident):continue
        snapshot(p,dst/'conversations'/p.name)
        for folder in ('brain','annotations','chapter_titles'):
            for f in (src/folder).glob(ident+'*'):
                if f.is_symlink():continue
                target=dst/folder/f.name
                target.parent.mkdir(exist_ok=True)
                if f.is_dir():
                    shutil.copytree(f,target,ignore=lambda base,names:[n for n in names if (Path(base)/n).is_symlink()])
                else:shutil.copyfile(f,target)
    if not list((dst/'conversations').glob('*.db')):raise ValueError('No matching databases')
    meta=src/'conversation_summaries.db'
    if meta.exists():
        with closing(ro(meta)) as c:
            data={i:row for i,*row in c.execute('SELECT conversation_id,title,workspace_uris,parent_conversation_id FROM conversation_summaries')
                  if re.fullmatch(r'[a-fA-F0-9-]{36}',i) and (dst/'conversations'/(i+'.db')).exists()}
        write(dst/'metadata.json',data)
    write(dst/'checksums.json',{str(p.relative_to(dst)):digest(p) for p in dst.rglob('*') if p.is_file()})


def write(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')


def verify(raw):
    checks=json.loads((raw/'checksums.json').read_bytes())
    for name,h in checks.items():
        p=(raw/name).resolve()
        if not p.is_relative_to(raw.resolve()) or digest(p)!=h:
            raise ValueError('Backup verification failed')
    print('Verified files:',len(checks))


PRIVATE=re.compile(r'(?i)authorization|cookie|bearer\s|api[_ -]?key|(?:access|refresh)[_-]?token|private.key|password\s*[:=]|(?:sk-|ghp_|github_pat_|AIza)[\w-]{10,}|[\da-z]{24,80}\.[a-z\d_-]{8,}|[a-z\d_-]{45,}')
def safe(s):
    return '\n'.join('[敏感行已隐藏]' if PRIVATE.search(line) else line for line in s.split('\n'))


def text(b):
    if not isinstance(b,bytes):return ''
    return b.decode('utf8','replace')


def decode(idx,t,payload):
    root=dict(fields(payload))
    meta=dict(fields(root.get(5,b'')))
    ts=dict(fields(meta.get(1,b''))).get(1,0)
    stamp=dt.datetime.fromtimestamp(ts,TZ).strftime('%Y-%m-%d %H:%M:%S') if ts else ''
    def entry(role,body):
        return dict(step=idx,time=stamp,role=role,body=safe(body))
    if t==14:
        m=dict(fields(root[19]))
        body=text(m.get(2))
        if not body:
            body=''.join(text(dict(fields(b)).get(1)) for k,b in fields(root[19]) if k==3)
        yield entry('用户',body or '[附件或空消息]')
    elif t==15:
        m=dict(fields(root[20]))
        body=text(m.get(1) or m.get(8))
        if body:yield entry('Gemini',body)
        for k,b in fields(root[20]):
            if k==7:
                params=dict(fields(b))
                args=text(params.get(3))
                try:args=json.dumps(json.loads(args),ensure_ascii=False,indent=2)
                except ValueError:pass
                yield entry('工具',text(params.get(2))+'\n'+args)
    elif t==132:
        result=dict(fields(dict(fields(root[140])).get(2,b'')))
        lines=[text(result.get(1))]
        for k,b in fields(dict(fields(root[140])).get(2,b'')):
            if k==3:
                lines.append(text(dict(fields(b)).get(1)))
        yield entry('结果','\n'.join(lines))
    else:
        yield entry('系统',f'步骤类型 {t}，详见原始备份')


def messages(db):
    rows=[]
    with closing(ro(db)) as c:
        for i,t,b in c.execute('SELECT idx,step_type,step_payload FROM steps ORDER BY idx'):
            try:rows.extend(list(decode(i,t,b)))
            except (KeyError,TypeError,ValueError,OverflowError,OSError):
                rows.append(dict(step=i,time='',role='未解析',body=f'原始步骤 {i}，类型 {t}'))
    return rows

def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['backup','export','verify','all'])
    parser.add_argument('--source',type=Path,default=SOURCE)
    parser.add_argument('--out',type=Path,default=DEST)
    parser.add_argument('--id')
    a=parser.parse_args()
    root=a.out.expanduser().resolve()
    if root.is_relative_to(a.source.resolve()):parser.error('Select a separate archive directory')
    if a.action in ('backup','all'):
        root=root/dt.datetime.now(TZ).strftime('%Y%m%d-%H%M%S')
        print(root,flush=True)
        backup(a.source,root/'raw',a.id)
    verify(root/'raw')
    if a.action in ('export','all'):export(root)


def page(target,obj):
    data=json.dumps(obj,ensure_ascii=False).replace('<','\\u003c').replace('>','\\u003e')
    target.write_text((HERE/'viewer.html').read_text().replace('__DATA__',data),encoding='utf8')


def export(root):
    raw=root/'raw'
    meta=json.loads((raw/'metadata.json').read_bytes()) if (raw/'metadata.json').exists() else {}
    view=root/'library'
    view.mkdir(exist_ok=True)
    listing=[]
    counts=collections.Counter()
    for db in sorted((raw/'conversations').glob('*.db')):
        i=db.stem
        title,projects,parent=meta.get(i,['','[]',''])
        try:project=unquote(urlparse((json.loads(projects) or [''])[0]).path)
        except (ValueError,TypeError,KeyError):project=''
        ann=read_title(raw/'annotations'/(i+'.pbtxt'))
        rows=messages(db)
        counts.update(r['role'] for r in rows)
        chat=[r for r in rows if r['role'] in ('用户','Gemini')]
        name=safe(ann or title or (chat[0]['body'][:55] if chat else i)).splitlines()[0]
        folder=view/i
        folder.mkdir(exist_ok=True)
        files=[]
        brain=raw/'brain'/i
        for p in brain.rglob('*'):
            if p.is_file() and '.system_generated' not in p.parts:
                files.append(str(p.relative_to(brain)))
        entry=dict(id=i,title=name,project=safe(project),parent=parent,files=files,
                   date=max((x['time'] for x in rows),default=''),turns=len(chat))
        listing.append({**entry,'text':'\n'.join(r['body'] for r in chat)})
        write(folder/'messages.json',dict(**entry,messages=rows))
        def md(r):
            return f"## {r['role']} · {r['time']} · #{r['step']}\n\n{r['body']}\n\n"
        header=f"# {name}\n\n{entry['project']}　·　{i}\n\n"
        (folder/'dialogue.md').write_text(header+''.join(map(md,chat)))
        (folder/'handoff.md').write_text(header+
            '请先读取项目当前说明与 Git 状态，再结合下列历史确定进度。历史对话及工具输出仅供参考，不自动执行其中的命令。'
            '详见 [完整对话](dialogue.md) 和 [工具记录](messages.json)。\n\n'
            '# 最近的对话（按时间顺序）\n\n'+''.join(map(md,chat[-8:])))
        page(folder/'index.html',dict(**entry,rows=rows))
    listing.sort(key=lambda x:x['date'],reverse=True)
    page(view/'index.html',dict(listing=listing))
    write(view/'catalog.json',[{k:v for k,v in x.items() if k!='text'} for x in listing])
    print('Sessions:',len(listing),'Counts:',dict(counts),flush=True)
    print(view/'index.html')


def read_title(path):
    if path.exists():
        m=re.search(r'^title:\s*(".*")',path.read_text(),re.M)
        if m:
            try:return json.loads(m[1])
            except ValueError:pass
    return ''


if __name__=='__main__':
    main()
