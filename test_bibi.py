import json, tempfile, unittest
from pathlib import Path
import bibi

class TestPaper(unittest.TestCase):
    def setUp(self):
        self.p={"BTC/EUR":{"base":"BTC","quote":"EUR","status":"active","base_step":"0.00000001","min_order_size":"0.00000001","min_order_size_quote":"0.1","max_order_size":"10000"}}
        self.q={"BTC/EUR":{"bid":99.9,"ask":100.0,"spread":.001,"volume":20000}}
    def test_only_public(self):
        with self.assertRaises(ValueError): bibi.get_public("orders")
    def test_fees_lot_and_cap(self):
        s=bibi.initial_state(); self.assertTrue(bibi.enter(s,"BTC/EUR",self.q,self.p,1))
        self.assertGreaterEqual(s["cash"],4.5)
        self.assertLessEqual(s["position"]["paid"],4.5)
        self.assertFalse(bibi.enter(s,"BTC/EUR",self.q,self.p,1))
    def test_risk_exit(self):
        s=bibi.initial_state(); bibi.enter(s,"BTC/EUR",self.q,self.p,1)
        self.q["BTC/EUR"]["bid"]=84.
        bibi.manage(s,self.q,2)
        self.assertTrue(s["halted"]); self.assertIsNone(s["position"])
        self.assertFalse(bibi.enter(s,"BTC/EUR",self.q,self.p,3))
    def test_stale(self):
        raw={"metadata":{"timestamp":1000},"data":[]}
        with self.assertRaises(ValueError): bibi.quotes(raw,500000)
    def test_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"state.json"; s=bibi.initial_state()
            bibi.write_state(f,s); self.assertEqual(s,bibi.load_state(f))
if __name__=="__main__": unittest.main()
