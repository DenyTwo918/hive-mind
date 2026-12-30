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

