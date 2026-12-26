import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
import bibi as b
import arena as a
import bibi_x10 as x
from test_arena import market, signals, T, BTC, ETH

def sample():
    rows=signals()
    for data in rows.values():
        data["ind"].update(ewma=.01,tail_6h=-.02,tail_samples=60,
                           trend=.02,quant_engine="GS Quant")
        data.setdefault("ml",{}).update(validation_trades=8,validation_mean_net=.003)
    return rows

class Unified(unittest.TestCase):
    def test_only_one_wallet(self):
        s=x.advance(x.fresh(),T,*market(),sample())
        self.assertNotIn("wallets",s)
        w=s["wallet"]
        self.assertEqual(w["position"]["symbol"],BTC)
        self.assertLessEqual(w["position"]["paid"],4.5)
        self.assertEqual(len(w["trades"]),1)
        self.assertEqual(w["mode"],"PAPER_ONLY")
    def test_missing_quant_or_validation_waits(self):
        for key in ("quant_engine","tail_6h","ewma"):
            rows=sample(); del rows[BTC]["ind"][key]
            self.assertEqual(x.advance(x.fresh(),T,*market(),rows)["wallet"]["cash"],9)
        rows=sample(); rows[BTC]["ml"]["validation_mean_net"]=-.01
        self.assertEqual(x.advance(x.fresh(),T,*market(),rows)["wallet"]["cash"],9)
    def test_risk_and_stale(self):
        rows=sample(); rows[BTC]["ind"]["tail_6h"]=-.2
        self.assertEqual(x.advance(x.fresh(),T,*market(),rows)["wallet"]["cash"],9)
        s=x.advance(x.fresh(),T,*market(),sample())
        p,q=market(); del q[BTC]
        x.advance(s,T+x.H,p,q,{})
        self.assertIsNone(s["history"][-1][1])
        x.advance(s,T+2*x.H,*market(80),sample())
        self.assertTrue(s["wallet"]["halted"])
        self.assertIsNone(s["wallet"]["position"])
    def test_migration(self):
        old=a.advance(a.fresh(),T,*market(),signals())
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"state.json"; b.write_state(f,old)
            s=x.restore(f)
            self.assertEqual(s["archive_previous"],old)
            self.assertEqual(s["wallet"]["cash"],9)
            x.advance(s,T+x.H,*market(),sample())
            b.write_state(f,s)
            self.assertEqual(x.restore(f)["archive_previous"],old)
    def test_duration_and_repeat(self):
        s=x.advance(x.fresh(),T,*market(),sample())
        with self.assertRaises(ValueError):
            x.advance(s,T,*market(),sample())
        x.advance(s,T+6*x.H,*market(),sample())
        self.assertEqual(s["wallet"]["trades"][-1]["reason"],"horizon-6h")
        self.assertIsNone(s["wallet"]["position"])
    def test_gs_quant(self):
        d=pd.DataFrame(dict(close=np.linspace(100,110,500)+np.sin(np.arange(500))*.1,volume=1.))
        out=x.quant_indicators(d)
        self.assertEqual(out["quant_engine"],"GS Quant")
        self.assertAlmostEqual(out["sigma"],d.close.pct_change().iloc[-24:].std(),places=12)
        self.assertGreaterEqual(out["tail_samples"],40)
        json.dumps(out,allow_nan=False)
    def test_call_model(self):
        p=x.option_report(100,100,365,.2,.05,premium=10)
        self.assertAlmostEqual(p["price"],10.45058,places=4)
        self.assertEqual(p["break_even_at_expiry"],110)
        self.assertEqual(len(p["scenarios"]),15)
        self.assertTrue(0<p["terminal_itm_risk_neutral"]<1)
    def test_actual_freqai_fit(self):
        rng=np.random.default_rng(42)
        X=pd.DataFrame(rng.normal(size=(300,3)),columns=["a","b","c"])
        y=X.a*.01+rng.normal(size=300)*.001
        m=b.fit_freqai(X,y,BTC,"freqai")
        self.assertTrue(np.all(np.isfinite(m.predict(X.iloc[:5]))))
    def test_solana_watch_read_only(self):
        from x9 import run as legacy
        def scan(state):
            legacy.stats["tokens observés"]=2
            return [("mint",{"pairAddress":"pool"})]
        with patch.object(legacy,"scan",side_effect=scan), patch.object(legacy,"risk",return_value=None), patch.object(legacy,"trade") as trade:
            out=x.solana_watch()
            trade.assert_not_called()
        self.assertEqual(out["risk_passed"],1)
        self.assertEqual(out["observed"],2)

    def test_48_cycles(self):
        s=x.fresh()
        for i in range(48):
            x.advance(s,T+i*x.H//2,*market(100+i*.2),sample())
            json.dumps(s,allow_nan=False)
            self.assertGreaterEqual(s["wallet"]["cash"],0)
        self.assertEqual(s["cycles"],48)
        self.assertIn("Bibi X10",x.report(s))

if __name__=="__main__":
    unittest.main()
