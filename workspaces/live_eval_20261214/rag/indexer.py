"""Transactional archive build and append-only JSONL synchronization."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import sqlite3
import time
import zlib
from array import array
from collections import Counter
from contextlib import closing
from pathlib import Path

if __package__:
    from . import corpus, vectors
else:
    import corpus, vectors

INDEX = Path(__file__).resolve().parent/'index'
DB = 'rag.sqlite'
FEATURES = 1 << 20
FTS = "CREATE VIRTUAL TABLE search USING fts5(heading,body,tokenize='unicode61',detail=full)"
DDL = [
    'CREATE TABLE meta(k TEXT PRIMARY KEY,v TEXT NOT NULL)',
    '''CREATE TABLE docs(doc_id TEXT PRIMARY KEY,source_kind TEXT,title TEXT,
       author TEXT,published_at_iso TEXT,url TEXT,body_text TEXT)''',
    '''CREATE TABLE chunks(chunk_id TEXT UNIQUE, doc_id TEXT REFERENCES docs(doc_id),
       published_at INTEGER NOT NULL, title TEXT, text TEXT, tf BLOB)''',
    'CREATE INDEX eligible ON chunks(published_at,chunk_id)',
    FTS,
]


def terms_blob(terms):
    # Fixed feature map, independent of corpus vintage. Keep *counts* only.
    counts = Counter()
    for term in terms:
        counts[zlib.crc32(term.encode()) % FEATURES] += 1
        if term.isascii() and len(term)>3:
            for i in range(len(term)-2):
                counts[zlib.crc32(('#'+term[i:i+3]).encode()) % FEATURES] += 1
    return array('I', (x for pair in sorted(counts.items()) for x in pair)).tobytes()


def put(db, doc):
    ts = corpus.instant(doc.published_at_iso)
    # Immutable event IDs. An older indexed version is never silently replaced
    # by a revised body stamped with the same publication date.
    result = db.execute('INSERT OR IGNORE INTO docs VALUES(?,?,?,?,?,?,?)',
                        (doc.doc_id, doc.source_kind, doc.title, doc.author,
                         doc.published_at_iso, doc.url, doc.body_text))
    if not result.rowcount:
        return 0
    heading = list(corpus.terms(doc.title))
    for n, text in enumerate(corpus.chunks(doc)):
        key = json.dumps([doc.doc_id,ts,n,doc.title,text],ensure_ascii=False).encode()
        cid = hashlib.sha256(key).hexdigest()
        tokens = list(corpus.terms(text))
        row = db.execute('INSERT INTO chunks VALUES(?,?,?,?,?,?)',
                         (cid,doc.doc_id,ts,doc.title,text,terms_blob(heading+tokens)))
        db.execute('INSERT INTO search(rowid,heading,body) VALUES(?,?,?)',
                   (row.lastrowid,' '.join(heading),' '.join(tokens)))
    return 1


def get_meta(db, key, default=''):
    row = db.execute('SELECT v FROM meta WHERE k=?',(key,)).fetchone()
    return row[0] if row else default


def set_meta(db, key, val):
    db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)',(key,str(val)))


def read_stream(db, path):
    """Advance a committed byte cursor only over complete, successfully parsed lines."""
    if not path.exists():
        return 0
    with path.open('rb') as stream:
        stat = path.stat()
        offset = int(get_meta(db,'offset','0'))
        identity = f'{stat.st_dev}:{stat.st_ino}'
        if identity != get_meta(db,'inode') or stat.st_size < offset:
            offset = 0
        def signature(pos):
            stream.seek(max(pos-256,0))
            return hashlib.sha256(stream.read(min(pos,256))).hexdigest()
        if offset and signature(offset) != get_meta(db,'tail'):
            offset = 0
        if offset == stat.st_size:
            return 0
        stream.seek(offset)
        added = 0
        while stream.tell() < stat.st_size:
            line = stream.readline(stat.st_size-stream.tell())
            if not line.endswith(b'\n'):
                break
            if line.strip():
                try:
                    added += put(db,corpus.stream_doc(json.loads(line)))
                except (ValueError,AttributeError,TypeError,OverflowError):
                    raise ValueError(f'invalid stream record at byte {offset}') from None
            offset = stream.tell()
        set_meta(db,'inode',identity)
        set_meta(db,'offset',offset)
        set_meta(db,'tail',signature(offset))
        return added


def index(action='build', dense_backend='auto', *, root=None, stream=None, documents=None):
    start=time.perf_counter()
    if action not in ('build','sync-stream') or dense_backend not in vectors.BACKENDS:
        raise ValueError('unknown action or backend')
    root = Path(root or INDEX)
    root.mkdir(parents=True,exist_ok=True)
    stream = Path(stream or corpus.schemas.CORPUS_STREAM_PATH)
    stats = {'action':action}
    with (root/'writer.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        with closing(sqlite3.connect(root/DB,timeout=30)) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('PRAGMA temp_store=MEMORY')
            db.execute('PRAGMA cache_size=-196608')
            db.execute('PRAGMA mmap_size=536870912')
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('BEGIN IMMEDIATE')
            build = action=='build'
            if build or not db.execute("SELECT 1 FROM sqlite_master WHERE name='meta'").fetchone():
                for name in ('search','chunks','docs','meta'):
                    db.execute('DROP TABLE IF EXISTS '+name)
                for ddl in DDL:
                    db.execute(ddl)
            if build:
                source = corpus.archives(stats) if documents is None else documents
                stats['duplicates'] = sum(1-put(db,d) for d in source)
            stats['stream_added']=read_stream(db,stream)
            prev = get_meta(db,'backend','tfidf')
            preferred = get_meta(db,'preferred_backend','')
            if not preferred:
                if prev != 'tfidf':
                    preferred = prev
                else:
                    preferred = next(
                        (svc for svc in vectors.SERVICES if (root / svc / 'embeddings.npz').exists()),
                        'tfidf',
                    )
            # Publish the immediately searchable local index before any remote work.
            if build:
                set_meta(db,'backend','tfidf')
                if dense_backend != 'auto':
                    set_meta(db,'preferred_backend',dense_backend)
                    preferred = dense_backend
            elif dense_backend != 'auto':
                set_meta(db,'preferred_backend',dense_backend)
                preferred = dense_backend
            db.commit()
            if build:
                db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            stats['ingest_ms']=round((time.perf_counter()-start)*1000,2)
            if dense_backend=='auto':
                raw_choices = list(vectors.BACKENDS[1:]) if build else [preferred,'tfidf']
                choices = list(dict.fromkeys(raw_choices))
            else:
                choices = [dense_backend]
            for name in choices:
                if name != 'tfidf':
                    try:
                        stats['vectors_added']=vectors.update_cache(root,db,name)
                    except vectors.Unavailable as e:
                        if dense_backend!='auto':
                            raise
                        stats.setdefault('fallback',{})[name]=str(e)
                        continue
                if build and dense_backend == 'auto' and name != 'tfidf':
                    set_meta(db,'preferred_backend',name)
                if get_meta(db,'backend') != name:
                    set_meta(db,'backend',name)
                    db.commit()
                elif build and dense_backend == 'auto' and name != 'tfidf':
                    db.commit()
                stats['backend']=name
                break
            stats['documents']=db.execute('SELECT count(*) FROM docs').fetchone()[0]
            stats['chunks']=db.execute('SELECT count(*) FROM chunks').fetchone()[0]
            if build:
                stats['sources']=dict(db.execute('SELECT source_kind,count(*) FROM docs GROUP BY 1'))
            stats['elapsed_sec']=round(time.perf_counter()-start,4)
    return stats


def sync_stream(**kwargs):
    return index('sync-stream',**kwargs)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['build','sync-stream'])
    parser.add_argument('--dense-backend',choices=vectors.BACKENDS,default='auto')
    args=parser.parse_args()
    try:
        print(json.dumps(index(args.action,args.dense_backend),ensure_ascii=False,indent=2))
    except vectors.Unavailable as exc:
        parser.exit(1,f'Embedding backend unavailable: {exc}\n')
