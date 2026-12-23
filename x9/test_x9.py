import unittest,time
from unittest.mock import patch
import run as x
class Test(unittest.TestCase):
    def setUp(self):
        x.stats.clear()
    def test_slippage(self):
        self.assertEqual(x.fill(10000,11000),9950)
        self.assertEqual(x.fill(10000,9700),0)
    def test_readonly(self):
        with self.assertRaises(ValueError): x.rpc('sendTransaction')
    def test_risk(self):
        with patch.object(x,'get',return_value=dict(mint='m',rugged=False,token={'mintAuthority':'abc'})):
            self.assertTrue(x.risk('m','a'))
    def test_exit(self):
        p=dict(cost=2,peak=2,at=time.time())
        self.assertIsNone(x.exit_reason(p,2.4))
        self.assertEqual(x.exit_reason(p,2.05),'suiveur')
        self.assertEqual(x.exit_reason(p,.2),'stop')
        self.assertEqual(x.exit_reason(p,3),'objectif')
    def test_stale(self):
        with patch.object(x,'get',return_value=dict(inputMint=x.SOL,outputMint=x.USD,inAmount=1,routePlan=[1],contextSlot=100)):
            with self.assertRaises(AssertionError): x.quote(x.SOL,x.USD,1,500)
    def test_roundtrip(self):
        s=x.initial()
        with patch.multiple(x,scan=lambda s:[('m',dict(pairAddress='p',liquidity=dict(usd=40000)))],fx=lambda:1,rpc=lambda m:1,priority=lambda:5000,tip=lambda:1000,risk=lambda m,p:None,retry=lambda a,b,n,q,slot:x.fill(q,q)),patch.object(x,'quote',side_effect=[600000,1000000000,1975000,600000,0,600000,3400000]):
            x.trade(s)
            self.assertTrue(6<s['cash']<7)
            x.trade(s)
            self.assertIn('m',s['positions'])
            self.assertIsNone(s['positions']['m']['mark'])
            x.trade(s)
            self.assertEqual(s['trades'],1)
            self.assertAlmostEqual(s['cash'],9-2+3.383-s['fees'])
