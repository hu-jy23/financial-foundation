"""Two independent rankings over the same strictly historical corpus."""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
import threading
import time
from contextlib import closing

import numpy as np
from scipy.sparse import csr_matrix
from sklearn.feature_extraction.text import TfidfTransformer

if __package__:
    from . import corpus, indexer, vectors, releases
else:
    import corpus, indexer, vectors, releases


def _sparse(db, query, cutoff, limit, rows, excluded=""):
    # FTS5's BM25 uses GLOBAL df and average length even with a SQL WHERE.
    # When replaying earlier cutoffs, materialize only eligible rows in RAM.
    terms = list(dict.fromkeys(corpus.terms(query,query=True)))[:128]
    if not terms:
        return []
    expr = ' OR '.join('"'+t+'"' for t in terms)
    sql = '''SELECT search.rowid, bm25(search,1.6,1.0) AS cost
             FROM search CROSS JOIN allowed a ON a.rid=search.rowid
             WHERE search MATCH ? AND a.published_at < ?
             ORDER BY cost,a.cid LIMIT ?'''
    args = (expr,cutoff,limit)
    def rank(con):
        con.execute('CREATE TEMP TABLE allowed(rid INTEGER PRIMARY KEY,cid TEXT,published_at INTEGER)')
        con.executemany('INSERT INTO allowed VALUES(?,?,?)', rows)
        return [x[0] for x in con.execute(sql,args)]

    if not excluded and not db.execute('SELECT 1 FROM chunks WHERE published_at>=? LIMIT 1',(cutoff,)).fetchone():
        return rank(db)
    with closing(sqlite3.connect(':memory:')) as mem:
        mem.execute(indexer.FTS)
        mem.executemany('INSERT INTO search(rowid,heading,body) VALUES(?,?,?)',db.execute(
            """SELECT s.rowid,s.heading,s.body FROM chunks c INDEXED BY eligible
               CROSS JOIN search s ON s.rowid=c.rowid WHERE c.published_at<? AND eligible_doc(c.doc_id)""",(cutoff,)))
        return rank(mem)


def _matrix(blobs):
    # Each row is a sorted list of (hashed char/word feature, raw frequency).
    offsets=[0]
    payload=bytearray()
    for blob in blobs:
        payload.extend(blob)
        offsets.append(len(payload)//8)
    pairs=np.frombuffer(payload,dtype=np.uint32).reshape(-1,2)
    return csr_matrix((pairs[:,1].astype(np.float32),pairs[:,0].astype(np.int32),
                       np.asarray(offsets,dtype=np.int32)),shape=(len(offsets)-1,indexer.FEATURES))


_lock = threading.Lock()
_prefix = None


def _offline(db, query, cutoff, ids):
    global _prefix
    with _lock:
        if _prefix is None or _prefix[0] != ids:
            counts = _matrix(row[0] for row in db.execute(
                'SELECT tf FROM chunks WHERE published_at<? AND eligible_doc(doc_id) ORDER BY rowid',(cutoff,)))
            tfidf = TfidfTransformer(sublinear_tf=True,norm='l2')
            matrix = tfidf.fit_transform(counts)
            _prefix = (ids,tfidf,matrix)
        _,tfidf,matrix = _prefix
    q = tfidf.transform(_matrix([indexer.terms_blob(corpus.terms(query))]))
    return (matrix @ q.T).toarray().ravel()


def _remote(name, query, ids):
    cached, vectors_all = vectors.load_cache(indexer.INDEX,name)
    locations = {cid:i for i,cid in enumerate(cached)}
    try:
        # Only cutoff-qualified chunk IDs get a score, including on replay.
        mask = np.asarray([locations[cid] for cid in ids],dtype=np.intp)
    except KeyError:
        raise vectors.Unavailable('cache incomplete; run sync-stream') from None
    encoder = vectors.Encoder(name)
    try:
        q = encoder.encode([query])[0]
    finally:
        encoder.session.close()
    if len(q) != vectors_all.shape[1]:
        raise vectors.Unavailable('incompatible cache')
    return vectors_all[mask] @ q


def _format(db, ranked, scores, cutoff, max_chars, top_k):
    hits, refs, pieces = [], [], []
    left = max_chars
    for rid in ranked:
        if len(hits)>=top_k or left<=0:
            break
        row = db.execute('''SELECT c.chunk_id, c.doc_id, c.text, d.title, d.author,
                 d.published_at_iso AS published_at,d.source_kind,d.url
                 FROM chunks c JOIN docs d ON d.doc_id=c.doc_id
                 WHERE c.rowid=? AND c.published_at<?''',(rid,cutoff)).fetchone()
        hit = dict(row)
        prefix = ('\n\n' if hits else '') + (
            f"[{hit['doc_id']} | {hit['published_at']} | {hit['author']}] {hit['title']}\n")
        if len(prefix)>=left:
            break
        hit['text'] = hit['text'][:left-len(prefix)]
        hit['score'] = float(scores[rid])
        hits.append(hit)
        if hit['doc_id'] not in refs:
            refs.append(hit['doc_id'])
        pieces.append(prefix+hit['text'])
        left -= len(pieces[-1])
    return hits,refs,''.join(pieces)


def _release_peers(db, source_id, cutoff):
    """Only use the anchor and neighbours in this read transaction."""
    if not source_id:
        return set()
    docs = (source_id, 'wscn-live-' + source_id, 'wscn-macro-' + source_id)
    peers = set()
    for anchor in db.execute("""SELECT published_at_iso,body_text FROM docs
                               WHERE doc_id IN (?,?,?) AND source_kind IN ('live_flash','macro_calendar')""", docs):
        ts = corpus.instant(anchor[0])
        if ts > cutoff:
            continue
        key = releases.release(anchor[1])
        if not key:
            continue
        span = releases.WINDOW_SECONDS * 1_000_000
        for doc, body in db.execute("""
            SELECT DISTINCT d.doc_id,d.body_text FROM chunks c INDEXED BY eligible
            JOIN docs d ON d.doc_id=c.doc_id
            WHERE c.published_at BETWEEN ? AND ? AND c.published_at < ?
            AND d.source_kind IN ('live_flash','macro_calendar')""", (ts-span, ts+span, cutoff)):
            other = releases.release(body)
            if other and other['batch'] == key['batch']:
                peers.add(doc)
    return peers


def retrieve(query: str, cutoff_ts: str, top_k: int = 8, max_chars: int = 10000,
             recency_weight: float = 0.0, dense_backend: str = 'auto', exclude_source_id=None) -> dict:
    """Search a stable SQLite snapshot. Tie order is independent of insertion order."""
    start = time.perf_counter()
    cutoff = corpus.instant(cutoff_ts)
    if dense_backend not in vectors.BACKENDS or not isinstance(query,str) or not query.strip():
        raise ValueError('invalid backend or empty query')
    if not (isinstance(top_k,int) and top_k>0 and isinstance(max_chars,int) and max_chars>=0
            and math.isfinite(recency_weight) and recency_weight>=0):
        raise ValueError('invalid retrieval limits or weight')
    path = indexer.INDEX/indexer.DB
    if not path.exists():
        raise FileNotFoundError('run indexer.py build first')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=15)) as db:
        db.row_factory = sqlite3.Row
        # The event carries the upstream id, while archive/stream ids are namespaced.
        excluded = str(exclude_source_id or "").strip()
        db.execute('PRAGMA temp_store=MEMORY')
        db.execute('PRAGMA mmap_size=536870912')
        db.execute('PRAGMA cache_size=-131072')
        db.execute('BEGIN')
        peers = _release_peers(db, excluded, cutoff)
        db.create_function("eligible_doc", 1, lambda doc: not excluded or
                           (doc not in peers and doc != excluded and not doc.endswith("-" + excluded)),
                           deterministic=True)
        backend = indexer.get_meta(db,'backend','tfidf') if dense_backend=='auto' else dense_backend
        rows = list(db.execute('''SELECT rowid,chunk_id,published_at FROM chunks INDEXED BY eligible
                                  WHERE published_at<? AND eligible_doc(doc_id) ORDER BY rowid''',(cutoff,)))
        hits,refs,context=[],[],''
        if rows and max_chars:
            depth=max(80,top_k*8)
            sparse=_sparse(db,query,cutoff,depth,rows,excluded)
            ids=tuple(r[1] for r in rows)
            if backend != 'tfidf':
                try:
                    similarity = _remote(backend,query,ids)
                except vectors.Unavailable:
                    if dense_backend!='auto':
                        raise
                    backend='tfidf'
            if backend=='tfidf':
                similarity=_offline(db,query,cutoff,ids)
            dense=[rows[i][0] for i in sorted(
                np.flatnonzero(similarity>0),key=lambda i:(-similarity[i],ids[i]))[:depth]]
            scores={}
            for ranking in (sparse,dense):
                for rank,rid in enumerate(ranking,1):
                    scores[rid]=scores.get(rid,0.0)+1/(60+rank)
            meta={row[0]:row for row in rows}
            if recency_weight:
                for rid in scores:
                    days=(cutoff-meta[rid][2])/86_400_000_000
                    scores[rid] *= 1+recency_weight*2**(-days/7)
            ranked=sorted(scores,key=lambda rid:(-scores[rid],meta[rid][1]))
            hits,refs,context=_format(db,ranked,scores,cutoff,max_chars,top_k)
    return dict(query=query,cutoff_ts=cutoff_ts,backend=backend,
                latency_sec=round(time.perf_counter()-start,6),hits=hits,context_text=context,refs=refs)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--query',required=True)
    parser.add_argument('--cutoff',required=True)
    parser.add_argument('--top-k',type=int,default=8)
    parser.add_argument('--max-chars',type=int,default=10000)
    parser.add_argument('--recency-weight',type=float,default=0.0)
    parser.add_argument('--dense-backend',choices=vectors.BACKENDS,default='auto')
    args=parser.parse_args()
    print(json.dumps(retrieve(args.query,args.cutoff,args.top_k,args.max_chars,
                              args.recency_weight,args.dense_backend),ensure_ascii=False,indent=2))
