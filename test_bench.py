import unittest
from unittest.mock import patch
import bench

class TestBench(unittest.TestCase):
    def test_idle(self):
        hw={'free_mib':4500}
        with patch.object(bench.engine,'detect',return_value=hw),patch.object(bench,'command',return_value='4'):
            self.assertEqual(bench.idle('amd',2000000000,0),hw)
            with self.assertRaises(RuntimeError):
                bench.idle('amd',5000000000,0)
        with patch.object(bench.engine,'detect',return_value=hw),patch.object(bench,'command',return_value='91'):
            with self.assertRaises(RuntimeError):
                bench.idle('amd',2000000000,0)

    def test_remote(self):
        with patch.object(bench,'command',side_effect=['benchmarks','unexpected']):
            with self.assertRaises(RuntimeError):
                bench.verify_remote()

    def test_totals(self):
        row=dict(track='functional',passed=True,seconds=1,decode_tps=5,input_tokens=7,output_tokens=2)
        result=bench.summarize(dict(cases=[row,dict(row,passed=False,track='patch')]))
        self.assertEqual((result['functional'],result['patch'],result['input_tokens']),(1,0,14))


    def test_failed_publication_recovers_without_second_inference(self):
        import contextlib, hashlib, json, sqlite3, tempfile, types
        from pathlib import Path
        with tempfile.TemporaryDirectory(dir=bench.ROOT) as folder, contextlib.ExitStack() as stack:
            stack.enter_context(patch('chart.draw'))
            root=Path(folder)
            for name in ['CACHE','RUNS','TMP']:
                directory=root/name
                directory.mkdir()
                stack.enter_context(patch.object(bench,name,directory))
            stack.enter_context(patch.object(bench,'DB',root/'db.sqlite'))
            for name in ['engine.py','cases.py','functional.py']:
                (root/name).write_text('fixture')
            stack.enter_context(patch.object(bench,'ROOT',root))
            payload=b'GGUF'+bytes(256)
            sha=hashlib.sha256(payload).hexdigest()
            nonce='0'*32
            managed=bench.CACHE/(sha+'-'+nonce+'.gguf')
            managed.write_bytes(payload)
            bench.fetch._marker(managed).write_text(json.dumps(dict(sha256=sha,nonce=nonce)))
            external=bench.CACHE/(sha+'-'+'1'*32+'.gguf')
            external.write_bytes(payload)
            args=types.SimpleNamespace(gpu='amd',repeat=False,publish=True,library=root,idle_wait=0)
            meta=dict(sha256=sha,repo='test/demo',size=len(payload),filename='demo.gguf')
            hw=dict(gpu='GPU')
            stack.enter_context(patch.object(bench.engine,'detect',return_value=hw))
            stack.enter_context(patch.object(bench,'idle',return_value=hw))
            stack.enter_context(patch.object(bench.subprocess,'run',return_value=types.SimpleNamespace(stdout='version: test',stderr='')))
            stack.enter_context(patch.object(bench.fetch,'_metadata',return_value=('rev',sha,len(payload))))
            get=stack.enter_context(patch.object(bench.fetch,'get',return_value=(managed,sha,'rev',True)))
            case=dict(case='x',passed=True,seconds=1,track='functional',decode_tps=5,input_tokens=3,output_tokens=1)
            run=stack.enter_context(patch.object(bench.engine,'run',return_value=dict(cases=[case])))
            publish=stack.enter_context(patch.object(bench,'publish',side_effect=[RuntimeError('offline'),None]))
            with self.assertRaisesRegex(RuntimeError,'offline'):
                bench.measure('fixture',meta,args)
            self.assertTrue(managed.exists())
            self.assertEqual(len(list(bench.RUNS.glob('*.json'))),1)
            bench.measure('fixture',meta,args)
            self.assertFalse(managed.exists())
            self.assertEqual(external.read_bytes(),payload)
            self.assertEqual((get.call_count,run.call_count,publish.call_count),(1,1,2))
            with contextlib.closing(sqlite3.connect(bench.DB)) as db:
                self.assertEqual(db.execute('select count(*) from scores').fetchone(),(1,))

    def test_comparison_excludes_uncontrolled_pilot(self):
        import chart, tempfile, json
        from pathlib import Path
        import xml.etree.ElementTree as ET
        with tempfile.TemporaryDirectory(dir=bench.ROOT) as folder:
            root=Path(folder)
            (root/'runs').mkdir()
            (root/'references').mkdir()
            cases=[dict(case=str(i),track='patch' if i<8 else 'functional',passed=i<9) for i in range(12)]
            item=dict(model='qwen35-4b',condition='pilot-uncontrolled',utc='2026',gpu='RX 6700 XT',cases=cases)
            (root/'runs'/'pilot.json').write_text(json.dumps(item))
            (root/'references'/'test.json').write_text(json.dumps(dict(model='gpt-6.3-astra',utc='2026',cases=cases)))
            chart.draw(root)
            values=[el.text for el in ET.parse(root/'comparison.svg').iter() if el.text]
            self.assertNotIn('RX 6700 XT',values)
            self.assertIn('9/12',values)
            self.assertIn('GPT-6.3 Astra',values)

    def test_device_selection_by_name_with_multiple_adapters(self):
        import types
        listing = (b'Vulkan0: AMD Radeon RX 6700 XT (12272 MiB, 11000 MiB free)\n'
                   b'Vulkan1: Intel(R) Arc(TM) Pro B65 Graphics (32768 MiB, 31000 MiB free)\n')
        with patch.object(bench.subprocess,'run',return_value=types.SimpleNamespace(stdout=listing,stderr=b'')):
            self.assertEqual(bench.engine.detect('b65')['device'],'Vulkan1')
            self.assertEqual(bench.engine.detect('amd')['device'],'Vulkan0')
        with patch.object(bench.subprocess,'run',return_value=types.SimpleNamespace(stdout=listing.splitlines()[0],stderr=b'')):
            with self.assertRaisesRegex(RuntimeError,'absent'):
                bench.engine.detect('b65')

    def test_plan_reuses_library_and_counts_only_peak_download(self):
        from types import SimpleNamespace
        catalog={str(i):dict(filename=str(i),sha256='unused',size=i) for i in [3,7,9]}
        with patch.object(bench.fetch,'_valid',side_effect=[False,False,True]), \
                patch.object(bench.shutil,'disk_usage',return_value=SimpleNamespace(free=bench.fetch.RESERVE+7)), \
                patch('builtins.print'):
            self.assertEqual(bench.plan(list(catalog),catalog,bench.ROOT),(10,bench.fetch.RESERVE+7))

    def test_staged_file_requires_owner_and_current_digest(self):
        import hashlib, json, tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory(dir=bench.ROOT) as folder:
            root=Path(folder)
            with patch.object(bench,'TMP',root),patch.object(bench,'CACHE',root):
                payload=b'GGUFfixture'
                digest=hashlib.sha256(payload).hexdigest()
                nonce='9'*32
                path=root/(digest+'-'+nonce+'.gguf')
                path.write_bytes(payload)
                meta=dict(sha256=digest,filename='sample.gguf',size=len(payload))
                revision='a'*40
                (root/'staged.json').write_text(json.dumps(dict(**meta,model='sample',revision=revision)))
                self.assertIsNone(bench.staged_file('sample',meta))
                bench.fetch._marker(path).write_text(json.dumps(dict(sha256=digest,nonce=nonce)))
                self.assertEqual(bench.staged_file('sample',meta),(path,revision))
                self.assertIsNone(bench.staged_file('other',meta))
                path.write_bytes(b'GGUFchanged')
                self.assertIsNone(bench.staged_file('sample',meta))

    def test_plan_reclaims_staged_file_only_after_its_turn(self):
        from types import SimpleNamespace
        catalog={str(i):dict(filename=str(i),sha256='unused',size=i) for i in [3,7]}
        with patch.object(bench.fetch,'_valid',return_value=False), \
                patch.object(bench,'staged_file',side_effect=lambda name,meta: name=='3'), \
                patch.object(bench.shutil,'disk_usage',return_value=SimpleNamespace(free=bench.fetch.RESERVE+7)), \
                patch('builtins.print'):
            self.assertEqual(bench.plan(['3','7'],catalog,bench.ROOT),(7,bench.fetch.RESERVE+4))
            self.assertEqual(bench.plan(['7','3'],catalog,bench.ROOT),(7,bench.fetch.RESERVE+7))
