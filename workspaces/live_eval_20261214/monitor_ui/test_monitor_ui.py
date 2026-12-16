import sys
sys.dont_write_bytecode=True
import json
from pathlib import Path
from threading import Thread
import tempfile
import unittest
from urllib.request import build_opener, ProxyHandler
urlopen=build_opener(ProxyHandler({})).open
from urllib.parse import urlencode
from urllib.error import HTTPError
from contextlib import contextmanager
from server import make_server, ROOT
from data_loader import stats, clean


@contextmanager
def running(path):
    with make_server(0,path) as http:
        thread=Thread(target=http.serve_forever,daemon=True)
        thread.start()
        try:
            def get(route,**kw):
                with urlopen('http://127.0.0.1:'+str(http.server_port)+route+'?'+urlencode(kw),timeout=30) as res:
                    assert res.status==200
                    return json.load(res) if route.startswith('/api/') else res.read().decode()
            yield get
        finally:
            http.shutdown()
            thread.join()


class Monitor(unittest.TestCase):
    def test_live(self):
        with running(ROOT/'store') as get:
            self.assertIn('Watcher 接收与分流',get('/'))
            self.assertIn('drawer',get('/app.js'))
            self.assertIn('.rail',get('/style.css'))
            with self.assertRaises(HTTPError):
                get('/../schemas.py')
            overview=get('/api/overview')
            self.assertIn('groups',overview)
            feed=get('/api/feed')
            original={json.loads(line)['doc_id'] for line in (ROOT/'store/corpus_stream.jsonl').read_text().splitlines() if line.strip()}
            self.assertTrue(original.issubset({d.get('doc_id') for d in feed}))
            replay=[e for e in overview['recent'] if e['id'].startswith('replay-')]
            self.assertEqual(sum(e['n'] for e in replay),63)
            self.assertFalse(any(e['id'].startswith('live-20261214-11') for e in overview['recent']))
            self.assertLessEqual(len(get('/api/ops')['log']),200)
            total=found=graphs=urls=0
            for event in overview['recent']:
                eid=event['id']
                race=get('/api/event',id=eid)
                for mode in ('G2','G3','G4'):
                    r=next((r for r in race['runs'] if r['mode']==mode and r['status']=='ok'),None)
                    if not r:
                        continue
                    detail=get('/api/run',id=eid,run=r['run_id'])
                    self.assertIn('raw_output',detail)
                    refs=detail['sources']
                    if mode=='G2':
                        total+=len(refs)
                        found+=sum(bool(x['doc'] and x['doc']['published_at']) for x in refs)
                    if mode=='G3':
                        graphs+=sum(bool(x['pages']) for x in refs)
                    if mode=='G4':
                        urls+=sum(x['ref'].startswith('http') for x in refs)
            print('events',len(overview['recent']),'runs',overview['total'],'G2',found,total,'graph',graphs,'links',urls)
            self.assertTrue(total and found==total and graphs)

    def test_empty_partial(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as d,running(d) as get:
            for damaged in (False,True):
                if damaged:
                    for sub in ('events','races','quotes'):
                        (Path(d)/sub).mkdir()
                        (Path(d)/sub/'x.json').write_text('{"runs": [')
                    for name in ('corpus_stream.jsonl','daemon_heartbeat.json','evolution_queue.jsonl'):
                        (Path(d)/name).write_text('{"')
                self.assertEqual(get('/api/overview')['total'],0)
                self.assertEqual(get('/api/feed'),[])
                self.assertEqual(get('/api/ops')['log'],[])
                self.assertEqual(get('/api/event',id='x')['runs'],[])
                self.assertEqual(get('/api/run',id='x',run='r'),{})
            (Path(d)/'daemon.log').write_text('row\n'*205+'authorization: hidden')
            logs=get('/api/ops')['log']
            self.assertEqual(len(logs),200)
            self.assertNotIn('hidden',logs[-1])

    def test_windows_and_tier(self):
        from data_loader import WINDOWS, decision
        self.assertEqual(len(WINDOWS),11)
        row = dict(valid=True, fallback=False, prediction={"affected_assets":[]}, assets=[
            dict(direction="bullish", windows={"1w":dict(status="filled",signed_ret=0,hit=False)})])
        self.assertEqual(decision(row)["perf"]["1w"], [0,1])
        self.assertFalse(stats([row],None)["has_tier"])
        self.assertIsNone(stats([row],None)["perf"]["1w"][1])
        row["assets"][0]["tier"]="first_order"
        self.assertTrue(stats([row],None)["has_tier"])

    def test_stats(self):
        a=dict(session_type='continuous_intraday',tier='first_order',windows={
            '30m':dict(status='filled',signed_ret=-.03,hit=False),'2h':dict(status='pending',signed_ret=1)})
        rows=[dict(valid=True,fallback=False,assets=[a])]
        self.assertEqual(stats(rows,'')['perf']['30m'],[-.03,0,1])
        self.assertEqual(stats(rows,'overnight_next_open')['perf']['30m'][2],0)
        self.assertIsNone(stats(rows,'')['perf']['2h'][0])


if __name__=='__main__':
    unittest.main(verbosity=2)
