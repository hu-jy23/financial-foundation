"""Local read-only monitor."""
import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit,parse_qs

sys.dont_write_bytecode=True
from data_loader import Store, ROOT, clean

STATIC=Path(__file__).parent/'static'


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_GET(self):
        url=urlsplit(self.path)
        query=parse_qs(url.query)
        get=lambda k:query.get(k,[''])[0]
        store=self.server.store
        api={'/api/overview':store.overview,'/api/feed':store.feed,'/api/ops':store.ops,
             '/api/event':lambda:store.race(get('id')),
             '/api/run':lambda:store.race(get('id'),get('run') or 'unknown')}
        files={'/':('index.html','text/html'),'/style.css':('style.css','text/css'),'/app.js':('app.js','application/javascript')}
        if url.path in files:
            name,mime=files[url.path]
            data=(STATIC/name).read_bytes()
        elif url.path in api:
            mime='application/json'
            try:
                data=json.dumps(clean(api[url.path]()),ensure_ascii=False,allow_nan=False).encode()
            except (OSError,ValueError,TypeError,AttributeError,KeyError):
                data=b'{"error":"incomplete data"}'
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'")
        self.send_header('Referrer-Policy','no-referrer')
        self.end_headers()
        self.wfile.write(data)


def make_server(port,store_dir):
    server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    server.store=Store(store_dir)
    return server


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--port',type=int,default=8765)
    ap.add_argument('--store-dir',type=Path,default=ROOT/'store')
    a=ap.parse_args()
    with make_server(a.port,a.store_dir) as server:
        print(f'http://127.0.0.1:{server.server_port}',flush=True)
        server.serve_forever()
