import tempfile,unittest,sqlite3,json
from pathlib import Path
import migrate as m


class ArchiveTest(unittest.TestCase):
    def test_offline(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            src=base/'source'
            (src/'conversations').mkdir(parents=True)
            sid='12345678-1234-1234-1234-123456789abc'
            path=src/'conversations'/(sid+'.db')
            db=sqlite3.connect(path)
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE steps(idx,step_type,step_payload)')
            db.execute('INSERT INTO steps VALUES(1,14,?)',(b'\x9a\x01\x0b\x12\x09</script>',))
            db.commit()
            out=base/'saved'
            m.backup(src,out/'raw')
            db.close()
            m.verify(out/'raw')
            m.export(out)
            folder=out/'library'/sid
            self.assertIn('</script>',(folder/'dialogue.md').read_text())
            self.assertEqual((folder/'index.html').read_text().count('</script>'),1)
            self.assertEqual(m.safe('Authorization: sample'),'[敏感行已隐藏]')
            with self.assertRaises(FileExistsError):m.backup(src,out/'raw')
            (out/'raw/conversations'/path.name).write_bytes(b'corrupt')
            with self.assertRaises(ValueError):m.verify(out/'raw')


if __name__=='__main__':unittest.main()
