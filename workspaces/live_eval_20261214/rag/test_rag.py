"""Run directly with python3. No writes to the live corpus or to the live index."""
import json
from pathlib import Path
import statistics
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

if __package__:
    from . import corpus, indexer, retriever, vectors
else:
    import corpus, indexer, retriever, vectors

AT = '2026-12-12T23:59:59+08:00'
OLD = '2026-12-12T15:59:58.999999Z'
NEXT = '2026-12-12T16:00:00Z'


def doc(ident, when, body):
    return corpus.Document(ident,'live_flash',ident,'作者',corpus.stamp(when),'',body)


class Isolated(unittest.TestCase):
    def setUp(self):
        indexer.INDEX.mkdir(exist_ok=True)
        folder=tempfile.TemporaryDirectory(dir=indexer.INDEX)
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.stream=self.root/'corpus_stream.jsonl'
        p=patch.object(indexer,'INDEX',self.root)
        p.start()
        self.addCleanup(p.stop)

    def build(self,docs,backend='tfidf'):
        return indexer.index('build',backend,stream=self.stream,documents=docs)

    def sync(self):
        return indexer.sync_stream(stream=self.stream)

    def append(self, ident, text, stamp=OLD, newline=True):
        data=dict(doc_id=ident,source_kind='live_flash',published_at=stamp,title=ident,body_text=text)
        with self.stream.open('ab') as f:
            f.write(json.dumps(data,ensure_ascii=False).encode()+ (b'\n' if newline else b''))

    def test_batch_excluded_before_scoring(self):
        q = "日本11月CPI同比"
        self.build([doc("prior", "2026-12-12T20:00:00+08:00", q+" 2.5%，前值 2%。"),
                    doc("forecast", OLD, q+"预期 2.5%，前值 2.3%。"),
                    doc("other", OLD, "美国11月CPI同比 2.5%，前值 2%。")])
        before = retriever.retrieve(q, AT)
        self.assertEqual(set(before["refs"]), {"prior","forecast","other"})
        self.append("wscn-live-3217160",q+" 2.5%，预期 2.5%，前值 2.3%。")
        self.append("wscn-live-3217162","日本11月CPI(除生鲜食品)同比 2.6%，前值 2.2%。")
        self.append("wscn-macro-1600133",q+"｜今值=2.5%｜市场预期=2.5%")
        self.sync()
        for source in ("3217160","3217162","1600133"):
            self.assertEqual(retriever.retrieve(q, AT, exclude_source_id=source)["hits"],before["hits"])
        with patch.object(retriever,"_remote",side_effect=lambda backend,query,ids: np.ones(len(ids))) as remote:
            result = retriever.retrieve(q,AT,dense_backend="zhipu",exclude_source_id="3217160")
            self.assertEqual(len(remote.call_args.args[2]),3)
            self.assertEqual(set(result["refs"]),set(before["refs"]))

    def test_exclude_source_before_scoring(self):
        q = "CoreWeave 甲骨文"
        self.build([doc("old", OLD, q)])
        before = retriever.retrieve(q, AT)
        self.append("wscn-live-321", q*100)
        self.append("wscn-macro-321", q)
        self.sync()
        result = retriever.retrieve(q, AT, exclude_source_id="321")
        self.assertEqual(result["hits"], before["hits"])
        self.assertIn("wscn-live-321", retriever.retrieve(q, AT)["refs"])

    def test_cutoff_ranking_and_context_invariance(self):
        self.build([doc('old',OLD,'CoreWeave 预付款 预付款'),doc('old2',OLD,'CDS 违约')])
        q='CoreWeave 预付款 债务 违约'
        before=retriever.retrieve(q,AT)
        self.assertIn('old',before['refs'])
        self.append('equal','机密 '+q,'2026-12-12T15:59:59Z')
        for i in range(100):
            self.append('after'+str(i),'机密 '+q,NEXT)
        self.sync()
        after=retriever.retrieve(q,AT)
        for k in ('hits','refs','context_text'):
            self.assertEqual(before[k],after[k])
        self.assertTrue(all(corpus.instant(x['published_at'])<corpus.instant(AT) for x in after['hits']))
        self.assertNotIn('机密',after['context_text'])
        self.assertEqual(retriever.retrieve('机密',OLD)['hits'],[])
        self.assertIn('equal',retriever.retrieve('机密',NEXT)['refs'])
        self.assertFalse(retriever.retrieve('机密',AT)['hits'])

    def test_sync_cursor_rotation_and_partial_lines(self):
        self.build([])
        self.append('a','HBM3E 新品 SOFR 利率',newline=False)
        self.assertEqual(self.sync()['stream_added'],0)
        with self.stream.open('ab') as f:
            f.write(b'\n')
        stats=self.sync()
        print('single append ms',stats['ingest_ms'])
        self.assertEqual(stats['stream_added'],1)
        self.assertEqual(retriever.retrieve('HBM3E',AT)['refs'],['a'])
        self.assertEqual(self.sync()['stream_added'],0)
        self.append('a','替换的新闻')
        self.assertEqual(self.sync()['stream_added'],0)
        self.stream.rename(self.root/'old.jsonl')
        self.append('b','ORCL 甲骨文')
        self.assertEqual(self.sync()['stream_added'],1)
        self.assertEqual(retriever.retrieve('甲骨文',AT)['refs'][0],'b')
        self.assertIn('a',retriever.retrieve('SOFR',AT)['refs'])

    def test_bad_record_rolls_back_cursor(self):
        self.build([])
        self.append('a','安全')
        self.append('bad','bad','no timezone')
        with self.assertRaises(ValueError):
            self.sync()
        self.assertEqual(retriever.retrieve('安全',AT)['hits'],[])
        self.stream.write_bytes(self.stream.read_bytes().splitlines(keepends=True)[0])
        self.assertEqual(self.sync()['stream_added'],1)

    def test_budget_and_timestamp(self):
        self.build([doc('h',OLD,'人民币与离岸人民币 信用违约互换 '+('ORCL '*100))])
        for bad in (None,'','2026-12-12','2026-12-12T23:59:59','invalid'):
            with self.assertRaises(ValueError):
                retriever.retrieve('人民币',bad)
        for n in (0,5,95,185,9999):
            r=retriever.retrieve('离岸人民币 ORCL',AT,max_chars=n)
            self.assertLessEqual(len(r['context_text']),n)
            for hit in r['hits']:
                self.assertIn(hit['text'],r['context_text'])
        self.assertEqual(retriever.retrieve('ORCL',AT)['hits'][0]['score'],2/61)
        self.assertGreater(retriever.retrieve('ORCL',AT,recency_weight=0.5)['hits'][0]['score'],2/61)

    def test_chunking_and_dates(self):
        text=('研究报告。'*40+'\n\n')*8
        blocks=list(corpus.chunks(doc('long',OLD,text)))
        self.assertGreater(len(blocks),1)
        self.assertTrue(all(500<=len(s)<=700 for s in blocks[:-1]))
        self.assertEqual(list(corpus.chunks(doc('short',OLD,'简讯'))),['简讯'])
        a=corpus.archived(dict(id=1,title='研报',display_date='2026-12-12'),'# 研报\n\n正文',True)
        self.assertEqual(a.published_at_iso,AT)
        self.build([a])
        self.assertEqual(retriever.retrieve('研报',AT)['hits'],[])
        self.assertEqual(retriever.retrieve('研报',NEXT)['refs'],[a.doc_id])
        self.assertEqual(corpus.stamp('2026-12-12 13:01 BJT'),'2026-12-12T13:01:00+08:00')

    def test_four_inputs(self):
        vip,free,jobs=[self.root/x for x in ['vip','free','jobs']]
        for folder in [vip/'维护',vip/'SourcePost/a',free/'SourcePost/b',free/'SourcePost/info',jobs]:
            folder.mkdir(parents=True)
        (vip/'维护/manifest.json').write_text(json.dumps({'articles':[dict(id=2,title='文章',folder='a',display_date='2026-12-10')]}))
        (vip/'SourcePost/a/article.md').write_text('正文')
        (free/'SourcePost/b/article.md').write_text('# 财经\n\n内容')
        (free/'SourcePost/b/metadata.json').write_text(json.dumps(dict(article_id=3,selection={'page_display_time':OLD})))
        (free/'SourcePost/info/article.md').write_text('# README')
        data=dict(macro=[dict(id=1,title='GDP',actual=0,time_bjt=OLD)],
                  lives=[dict(id=1,text='新闻',time_bjt=OLD)],
                  articles=[dict(id=4,title='资讯',body='文章正文',time_bjt=OLD)])
        for name in ('articles_x','day_y'):
            (jobs/(name+'.json')).write_text(json.dumps(data))
        self.append('z','更新')
        with patch.multiple(corpus.schemas,VIP_ARCHIVE_ROOT=vip,FREE_ARCHIVE_ROOT=free,
                            WSCN_JOBS_ROOT=jobs,CORPUS_STREAM_PATH=self.stream):
            s=indexer.index('build','tfidf')
        self.assertEqual((s['documents'],s['duplicates'],s['skipped_free']),(6,3,1))

    def test_labelled_credentials(self):
        import os
        import secrets
        file = self.root/vectors.SERVICES['zhipu'][2]
        dummy = secrets.token_hex(16)+'.'+secrets.token_hex(8)
        labelled = '说明文字\nToken：' + dummy + '\n'
        with patch.object(corpus.schemas, 'SECRETS_DIR', self.root), patch.dict(
                os.environ, {'ZHIPU_API_KEY': ''}):
            for content in (dummy, labelled):
                file.write_text(content)
                encoder = vectors.Encoder('zhipu')
                self.assertTrue(encoder.session.headers['Authorization'] == 'Bearer '+dummy)
                encoder.session.close()
            file.write_text(labelled+labelled)
            with self.assertRaises(vectors.Unavailable):
                vectors.Encoder('zhipu')

    def test_model_switch_and_partial_retry(self):
        docs=[doc('old',OLD,'测试一'),doc('other',OLD,'测试二')]
        with patch.object(vectors,'Encoder') as stub:
            enc=stub.return_value
            enc.batch=1
            block=np.array([[1.,0.]],dtype='f')
            enc.encode.side_effect=[block,vectors.Unavailable('HTTP 429')]
            with self.assertRaises(vectors.Unavailable):
                self.build(docs,'zhipu')
            enc.encode.side_effect=None
            enc.encode.return_value=block
            self.assertEqual(self.build(docs,'zhipu')['vectors_added'],1)
            self.assertEqual(self.build(docs,'openai')['vectors_added'],2)
            self.assertEqual(self.build(docs,'zhipu')['vectors_added'],0)
            with np.load(self.root/'embeddings.npz') as cache:
                self.assertEqual(str(cache['model']),'embedding-3')
                self.assertEqual(cache['ids'].tolist(),json.loads((self.root/'chunk_ids.json').read_text()))

    def test_remote_mask_and_cache(self):
        seen=[]
        def encode(texts):
            seen.extend(texts)
            return np.array([[1.,0.] if 'future' in s or s=='xyz' else [.6,.8] for s in texts],dtype='f')
        with patch.object(vectors,'Encoder') as encoder:
            encoder.return_value.encode.side_effect=encode
            encoder.return_value.batch=8
            docs=[doc('past',OLD,'过去'),doc('future',AT,'未来')]
            self.assertEqual(self.build(docs,'zhipu')['vectors_added'],2)
            self.assertEqual(self.build(docs,'zhipu')['vectors_added'],0)
            self.assertEqual(retriever.retrieve('xyz',AT,top_k=1)['refs'],['past'])
            self.append('new','新增')
            self.assertEqual(self.sync()['vectors_added'],1)
            self.assertEqual(len(seen),4)
            encoder.return_value.encode.side_effect=vectors.Unavailable('offline')
            self.assertEqual(retriever.retrieve('新增',AT)['backend'],'tfidf')

    def test_transient_outage_auto_recovers_remote_backend(self):
        def encode(texts):
            return np.array([[1.,0.] for _ in texts],dtype='f')
        with patch.object(vectors,'Encoder') as encoder:
            encoder.return_value.batch=8
            encoder.return_value.encode.side_effect=encode
            self.assertEqual(self.build([doc('p1',OLD,'初版')],'zhipu')['backend'],'zhipu')
            # 模拟一次网络瞬断：sync 降级到 tfidf，但不永久抹除 preferred_backend
            encoder.return_value.encode.side_effect=vectors.Unavailable('transport unavailable')
            self.append('p2','瞬断期间新增')
            s1=self.sync()
            self.assertEqual(s1['backend'],'tfidf')
            self.assertIn('zhipu',s1.get('fallback',{}))
            # 网络恢复后，下一次 sync_stream('auto') 自动恢复 zhipu 并补齐缺失向量
            encoder.return_value.encode.side_effect=encode
            self.append('p3','恢复后新增')
            s2=self.sync()
            self.assertEqual(s2['backend'],'zhipu')
            self.assertEqual(s2['vectors_added'],2)


class Smoke(unittest.TestCase):
    def test_live_archive(self):
        latencies=[]
        for query in ('CoreWeave 预付款 债务 违约','甲骨文 CDS 算力'):
            result=retriever.retrieve(query,AT)
            latencies.append(result['latency_sec'])
            context=result['context_text']
            print(f"\n{query} | {result['backend']} | {latencies[-1]:.4f}s | len(context_text)={len(context)}/10000")
            self.assertLessEqual(len(context),10000)
            self.assertTrue(result['hits'])
            self.assertIn(query.split()[0].lower(),context.lower())
            printed=set()
            for hit in result['hits']:
                self.assertLess(corpus.instant(hit['published_at']),corpus.instant(AT))
                self.assertIn(hit['doc_id'],result['refs'])
                if hit['doc_id'] not in printed:
                    print(hit['published_at'],hit['doc_id'],hit['title'])
                    printed.add(hit['doc_id'])
        print(f'Mean latency {statistics.mean(latencies):.4f}s')


if __name__=='__main__':
    unittest.main(verbosity=2)
