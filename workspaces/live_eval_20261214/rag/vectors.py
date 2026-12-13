"""Embedding service adapters. Never log headers, payloads or raw errors."""
import json
import os
import re
import shutil
from pathlib import Path
import zipfile

import numpy as np
import requests

if __package__:
    from .corpus import schemas
else:
    from corpus import schemas

SERVICES = {
    'zhipu': ('https://open.bigmodel.cn/api/paas/v4/embeddings', 'embedding-3',
              '智谱API Key.txt', 'ZHIPU_API_KEY', 64),
    'openai': ('https://api.openai.com/v1/embeddings', 'text-embedding-3-small',
               'OpenAI_CodexKey.txt', 'OPENAI_API_KEY', 64),
}
BACKENDS = ('auto', *SERVICES, 'tfidf')


class Unavailable(RuntimeError):
    pass


class _LabelledPath(type(Path())):
    """Provide load_secret a filtered view of a file with a prose header."""
    def read_text(self, *args, **kwargs):
        lines = super().read_text(*args, **kwargs).splitlines()
        candidates = [token for line in lines
                      if not line.lstrip().startswith('#') and re.search(r'token|api.?key', line, re.I)
                      for token in re.findall(r'[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{6,}', line)]
        if len(candidates) != 1:
            raise ValueError('missing or ambiguous token')
        return candidates[0]


class _LabelledFilename:
    """Scoped path adapter for schemas.load_secret; no changes to process globals."""
    def __init__(self, filename):
        self.filename = filename

    def __rtruediv__(self, directory):
        return _LabelledPath(directory) / self.filename


class Encoder:
    def __init__(self, name):
        self.url, self.model, file, env, self.batch = SERVICES[name]
        self.session = requests.Session()
        try:
            secret = schemas.load_secret(file, env)
            if name == 'zhipu' and not os.getenv(env, '').strip() and not secret.isascii():
                secret = schemas.load_secret(_LabelledFilename(file))
            if not secret or not secret.isascii() or any(c.isspace() for c in secret):
                raise ValueError()
            self.session.headers['Authorization'] = 'Bearer ' + secret
        except (OSError, ValueError):
            raise Unavailable('credentials unavailable') from None

    def encode(self, texts):
        try:
            response = self.session.post(self.url, json={'model': self.model, 'input': texts},
                                         timeout=(5, 30), allow_redirects=False)
            if response.status_code != 200:
                raise Unavailable('HTTP ' + str(response.status_code))
            data = sorted(response.json()['data'], key=lambda x: x['index'])
            if [x['index'] for x in data] != list(range(len(texts))):
                raise ValueError()
            arr = np.asarray([x['embedding'] for x in data], dtype=np.float32)
            norm = np.linalg.norm(arr, axis=1, keepdims=True)
            if arr.ndim != 2 or not np.isfinite(norm).all() or (norm == 0).any():
                raise ValueError()
            return arr / norm
        except requests.RequestException:
            raise Unavailable('transport unavailable') from None
        except (ValueError, TypeError, KeyError, IndexError, OverflowError):
            raise Unavailable('invalid response') from None


def _read(root, name):
    """Use only aligned arrays from a single model, never pickle."""
    try:
        ids = json.loads((root/'chunk_ids.json').read_bytes())
        with np.load(root/'embeddings.npz', allow_pickle=False) as f:
            if str(f['model']) != SERVICES[name][1] or f['ids'].tolist() != ids:
                raise Unavailable('cache/model mismatch')
            matrix = f['vectors']
        if matrix.ndim != 2 or len(ids) != len(matrix) or not np.isfinite(matrix).all():
            raise Unavailable('invalid embedding matrix')
        return ids, matrix
    except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile):
        raise Unavailable('missing or invalid cache') from None


def load_cache(root, name):
    try:
        return _read(root, name)
    except Unavailable:
        return _read(root/name, name)


def _publish(root, name):
    # Preserve each provider when switching models. Readers verify IDs on both files.
    for filename in ('embeddings.npz','chunk_ids.json'):
        src = root/name/filename
        dst = root/filename
        if dst.exists() and src.samefile(dst):
            continue
        tmp = root/(filename+'.tmp')
        tmp.unlink(missing_ok=True)
        try:
            os.link(src, tmp)
        except OSError:
            shutil.copyfile(src, tmp)
        tmp.replace(dst)


def save_cache(root, name, ids, matrix):
    root = root/name
    root.mkdir(exist_ok=True)
    with (root/'embeddings.tmp').open('wb') as f:
        np.savez(f, vectors=matrix, model=SERVICES[name][1], ids=np.asarray(ids))
    (root/'chunk_ids.tmp').write_text(json.dumps(ids), encoding='utf-8')
    (root/'embeddings.tmp').replace(root/'embeddings.npz')
    (root/'chunk_ids.tmp').replace(root/'chunk_ids.json')


def update_cache(root, db, name):
    try:
        ids, matrix = _read(root/name, name)
    except Unavailable:
        ids, matrix = [], None
    known = set(ids)
    missing = [(rid,cid) for rid,cid in db.execute(
        'SELECT rowid,chunk_id FROM chunks INDEXED BY eligible ORDER BY rowid') if cid not in known]
    if not missing:
        if ids:
            _publish(root, name)
        return 0
    encoder = Encoder(name)
    pending = []
    # Persist completed batches on quota/transport interruption.
    try:
        for pos in range(0, len(missing), encoder.batch):
            batch = missing[pos:pos+encoder.batch]
            texts = ['\n'.join(db.execute(
                'SELECT title,text FROM chunks WHERE rowid=?',(rid,)).fetchone()) for rid,_ in batch]
            block = encoder.encode(texts)
            if ((matrix is not None and block.shape[1] != matrix.shape[1])
                    or (pending and pending[0].shape[1] != block.shape[1])):
                raise Unavailable('embedding dimension changed')
            ids.extend(cid for _,cid in batch)
            pending.append(block)
    finally:
        encoder.session.close()
        if pending:
            arrays = ([matrix] if matrix is not None else []) + pending
            save_cache(root, name, ids, np.concatenate(arrays))
    _publish(root, name)
    return len(missing)
