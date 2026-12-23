import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree
import pandas as pd

import arena as a
import bibi as b
from dashboard import render

T = 500000 * a.H + 600000
BTC, ETH = a.BTC, "ETH/EUR"


def market(price=100):
    p = {s:dict(status="active",base=s[:3],quote="EUR",base_step="0.00000001",
                min_order_size="0.00000001",min_order_size_quote="0.1",max_order_size="10000")
         for s in (BTC,ETH)}
    q = {s:dict(ask=price,bid=price*.999,spread=.001,volume=20000) for s in p}
    return p,q


def signals():
    return {BTC:dict(ind=dict(r1=.003,r3=.015,r12=.02,volume=2,sigma=.01,rsi=64),
                     book=.7,buys=.7,ml=dict(eligible=True,prediction=.016,estimated_cost=.004)),
            ETH:dict(ind=dict(r1=.004,r3=-.02,r12=-.05,volume=1.5,sigma=.01,rsi=21))}


def book():
    return dict(metadata=dict(timestamp=T,region="EEA"),
                data={"bids":[dict(price=99,quantity=4)],"asks":[dict(price=100,quantity=1)]})


class Arena(unittest.TestCase):
    def test_isolated_and_funded(self):
        s=a.fresh()
        self.assertEqual(len({id(w["trades"]) for w in s["wallets"].values()}),6)
        self.assertEqual([w["cash"] for w in s["wallets"].values()],[9]*6)
        a.advance(s,T,*market(),signals())
        for n,w in s["wallets"].items():
            self.assertEqual(len(w["trades"]),1)
            self.assertTrue(8.95 < w["equity"] < 9)
            self.assertEqual(w["position"]["symbol"], ETH if n=="Rebond" else BTC)
            self.assertLessEqual(w["position"]["paid"],9 if n=="Bitcoin" else 4.5)

    def test_repeat_and_hold(self):
        s=a.advance(a.fresh(),T,*market(),signals())
        with self.assertRaises(ValueError):
            a.advance(s,T,*market(),signals())
        a.advance(s,T+a.H//2,*market(),signals())
        for w in s["wallets"].values():
            self.assertEqual(len(w["trades"]),1)

    def test_exits(self):
        s=a.advance(a.fresh(),T,*market(),signals())
        a.advance(s,T+6*a.H,*market(),signals())
        self.assertEqual([n for n,w in s["wallets"].items() if w["position"]],["Original","Bitcoin"])
        a.advance(s,T+24*a.H,*market(),{})
        self.assertIsNone(s["wallets"]["Original"]["position"])
        self.assertEqual(s["wallets"]["Original"]["trades"][-1]["reason"],"time-exit")

    def test_stop_and_benchmark(self):
        s=a.advance(a.fresh(),T,*market(),signals())
        a.advance(s,T+a.H,*market(80),signals())
        a.advance(s,T+2*a.H,*market(110),signals())
        for n,w in s["wallets"].items():
            self.assertEqual(w["halted"],n!="Bitcoin")
            self.assertGreater(w["max_dd"],.09)
            self.assertEqual(len(w["trades"]),1 if n=="Bitcoin" else 2)

    def test_take_profit(self):
        s=a.advance(a.fresh(),T,*market(),signals())
        a.advance(s,T+a.H,*market(106),signals())
        self.assertEqual(s["wallets"]["Momentum"]["trades"][-1]["reason"],"take-profit")
        self.assertGreater(s["wallets"]["Momentum"]["cash"],9)

    def test_missing_quote(self):
        s=a.advance(a.fresh(),T,*market(),signals())
        p,q=market()
        del q[ETH]
        a.advance(s,T+a.H,p,q,{})
        self.assertEqual(s["wallets"]["Rebond"]["marked"],T)
        self.assertIsNone(s["history"][-1][3])
        self.assertIn("Cours indisponible",render(s)[0])
        self.assertEqual(s["wallets"]["Flow"]["marked"],T+a.H)

    def test_book(self):
        self.assertGreater(a.book_share(book(),T),.75)
        with self.assertRaises(ValueError):
            a.book_share(book(),T+300000)
        raw=book()
        raw["data"]["asks"][0]["price"]=90
        with self.assertRaises(ValueError):
            a.book_share(raw,T)

    def test_no_false_flow(self):
        self.assertEqual(a.votes({"book":.99}),{})
        self.assertIsNone(a.trade_share({"data":[]},BTC,T))
        x=signals()[BTC]
        x.pop("book")
        x.pop("ml")
        self.assertEqual(list(a.votes(x)),["Momentum"])

    def test_no_data(self):
        s=a.advance(a.fresh(),T,*market(),{})
        for n in a.NAMES[:-1]:
            self.assertEqual(s["wallets"][n]["cash"],9)
        self.assertIn("Données insuffisantes",render(s)[0])

    def test_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"state.json"
            old=b.initial_state()
            b.enter(old,BTC,market()[1],market()[0],T-100)
            b.write_state(f,old)
            s=a.restore(f)
            self.assertEqual(s["archive_v1"],old)
            self.assertTrue(all(w["cash"]==9 for w in s["wallets"].values()))
            b.write_state(f,s)
            self.assertEqual(a.restore(f),s)
            s["wallets"]["Flow"]["cash"]=-1
            b.write_state(f,s)
            with self.assertRaises(ValueError):
                a.restore(f)

    def test_public_allowlist(self):
        for path in ["order-book/../orders","orders","trades/all?key=1","account","withdrawals"]:
            with self.assertRaises(ValueError):
                b.get_public(path)

    def test_48_cycles(self):
        s=a.fresh()
        for i in range(48):
            a.advance(s,T+i*a.H//2,*market(100+i*.2),signals())
            md,svg=render(s)
            ElementTree.fromstring(svg)
            self.assertIn("Bitcoin",md)
            self.assertTrue(all(w["cash"]>=0 for w in s["wallets"].values()))
            s=json.loads(json.dumps(s,allow_nan=False))
        self.assertEqual(s["cycles"],48)
        self.assertEqual(len(s["wallets"]["Bitcoin"]["trades"]),1)

    def test_pipeline_and_hourly_cache(self):
        p,q=market()
        def get(path,**params):
            if path=="configuration/pairs":
                return dict(data=p)
            if path=="tickers":
                return dict(metadata=dict(timestamp=T),data=[dict(symbol=k,quote_volume_24h=20000,**v) for k,v in q.items()])
            if path.startswith("order-book/"):
                return book()
            if path=="trades/all":
                return dict(data=[dict(region="EEA",symbol=params["symbol"],timestamp=T,quantity=1,price=100,side="buy")]*10)
            if path.startswith("candles/"):
                return dict(data=[[T//a.H*a.H-i*a.H,100,101,99,100,2] for i in range(500,0,-1)])
            raise AssertionError(path)
        with tempfile.TemporaryDirectory() as tmp, patch.object(b,"get_public",get), \
             patch.object(b,"utc_ms",return_value=T) as clock, \
             patch.object(b,"forecast",return_value=signals()[BTC]["ml"]) as model, patch("builtins.print"):
            f=Path(tmp)/"state.json"
            a.run(f)
            clock.return_value=T+1000
            a.run(f)
            s=a.restore(f)
            self.assertEqual(model.call_count,2)
            self.assertEqual(s["errors"],[])
            self.assertEqual(s["cycles"],2)
            self.assertTrue(s["wallets"]["Fusion"]["position"])
            self.assertTrue((f.parent/"DASHBOARD.md").exists())
            ElementTree.parse(f.parent/"performance.svg")

    def test_indicators(self):
        d=pd.DataFrame(dict(close=[100]*29+[103],volume=[2]*29+[4]))
        self.assertAlmostEqual(a.indicators(d)["volume"],2)
        self.assertAlmostEqual(a.indicators(d)["r1"],.03)

if __name__=="__main__":
    unittest.main()
