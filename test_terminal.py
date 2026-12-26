import json
import threading
import unittest
from unittest.mock import patch
from urllib.request import urlopen,Request
from urllib.error import HTTPError
import pandas as pd
import terminal_app as t
import bibi as b

class Terminal(unittest.TestCase):
    def setUp(self):
        t.CACHE.clear()
    def test_public_quotes(self):
        raw={"metadata":{"timestamp":b.utc_ms(),"region":"EEA"},
             "data":[{"symbol":"BTC/EUR","bid":"100","ask":"102","quote_volume_24h":"12345"}]}
        with patch.object(t,"public",return_value=raw) as p:
            out=t.quotes()
        p.assert_called_once_with("tickers")
        self.assertEqual(out["quotes"][0]["mid"],101)
        self.assertFalse(out["stale"])
    def test_cache_failure_is_visible(self):
        d=t.cached("test",0,lambda:{"value":100})
        self.assertFalse(d["stale"])
        def fail(): raise ValueError()
        d2=t.cached("test",0,fail)
        self.assertTrue(d2["stale"])
        self.assertEqual(d2["value"],100)
        self.assertEqual(d2["fetched_at"],d["fetched_at"])
    def test_real_gs_chart(self):
        df=pd.DataFrame(dict(t=[1000*i for i in range(300)],open=[100+i*.02 for i in range(300)],
                  high=[101+i*.02 for i in range(300)],low=[99+i*.02 for i in range(300)],
                  close=[100.5+i*.02 for i in range(300)],volume=100))
        rows=t.bands_frame(df)
        self.assertEqual(len(rows),140)
        self.assertGreater(rows[-1]["upper"],rows[-1]["mean"])
        self.assertLess(rows[-1]["lower"],rows[-1]["mean"])
        json.dumps(rows,allow_nan=False)
    def test_no_order_routes(self):
        self.assertFalse(any("trade" in p or "order" in p or "account" in p for p in t.ROUTES))
        with self.assertRaises(ValueError):
            t.crypto("UNKNOWN")
        with self.assertRaises(ValueError):
            t.options("UNKNOWN")
    def test_http_and_no_post(self):
        server=t.ThreadingHTTPServer(("127.0.0.1",0),t.Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        root=f"http://127.0.0.1:{server.server_port}"
        try:
            self.assertIn(b"Bibi Terminal",urlopen(root).read())
            with self.assertRaises(HTTPError) as err:
                urlopen(Request(root+"/api/orders",data=b"{}",method="POST"))
            self.assertEqual(err.exception.code,501)
        finally:
            server.shutdown();server.server_close();thread.join()
    def test_combined_signal_read_only(self):
        d=pd.DataFrame(dict(t=[b.PERIOD*i for i in range(500)],close=[100+i*.02 for i in range(500)]))
        q={"quotes":[{"symbol":"BTC/EUR","spread":.001}]}
        ml={"eligible":True,"prediction":.01,"estimated_cost":.004}
        ind={"sigma":.01,"ewma":.01,"tail_6h":-.03,"tail_samples":50,
             "r3":.01,"r12":.02,"r1":.01,"volume":2,"rsi":70}
        with patch.object(t,"hourly",return_value=d),patch.object(t,"quotes",return_value=q),patch.object(t.b,"forecast",return_value=ml),patch.object(t.x,"quant_indicators",return_value=ind),patch.object(t,"flow",return_value={"book":.7,"buys":.7}),patch.object(t.b,"enter") as enter:
            out=t.model("BTC/EUR")
            enter.assert_not_called()
        self.assertTrue(out["validated"])
        self.assertIn("Flow",out["signals"])

if __name__=="__main__":
    unittest.main()
