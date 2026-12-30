import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import live

class TestLive(unittest.TestCase):
    def test_queue(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/'cache').mkdir()
            (root/'catalog.json').write_text(json.dumps({key:dict(sha256=key,filename=key,size=12) for key in ['a','b']}))
            (root/'cache'/'b-1.part').write_bytes(b'GGUF')
            lines=['Selected a','Testing a Intel Arc','task1 True 0.1','task2 False 0.2']
            with patch.multiple(live,ROOT=root,events=lines,gpu='b65',order=['a','b']):
                r=live.snapshot()
                self.assertEqual((r['gpu'],r['phase'],r['done'],r['passed']),('b65','testing',2,1))
                lines.append('Publishing a')
                self.assertEqual(live.snapshot()['phase'],'publishing')
                lines.extend(['Selected b','Fetching b'])
                r=live.snapshot()
                self.assertEqual((r['queue_index'],r['bytes'],r['total'],r['done']),(2,4,12,0))
                lines.append('Waiting for idle GPU')
                self.assertEqual(live.snapshot()['phase'],'waiting')
