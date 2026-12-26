"""Bibi Terminal: local read-only market research. No account or order interfaces."""
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import RLock
from urllib.parse import urlparse, parse_qs
from math import isfinite
import argparse, json, time, webbrowser
import pandas as pd
import bibi as b
import arena as a
import bibi_x10 as x

ROOT=Path(__file__).resolve().parent
COINS=("BTC/EUR","ETH/EUR","SOL/EUR","XRP/EUR","SUI/EUR","LINK/EUR")
STOCKS=("SNDK","AMAT","AMD","NVDA","AVGO","GS")
REV_LOCK=RLock()
CACHE_LOCK=RLock()
CACHE={}
LOCKS={}

def now_iso():
    return datetime.now(timezone.utc).isoformat()
def num(v):
    try:
        n=float(v)
        return n if isfinite(n) else None
    except (ValueError,TypeError):
        return None
def ts(ms):
    return datetime.fromtimestamp(ms/1000,timezone.utc).isoformat()
def public(path,**params):
    with REV_LOCK:
        return b.get_public(path,**params)

def cached(key,seconds,loader):
    with CACHE_LOCK:
        lock=LOCKS.setdefault(key,RLock())
    with lock:
        old=CACHE.get(key)
        if old and time.monotonic()-old[0]<seconds:
            return dict(old[1],cached=True)
        try:
            data=dict(loader(),fetched_at=now_iso(),stale=False,cached=False)
            # Strict JSON compatibility before keeping the response.
            json.dumps(data,allow_nan=False)
            CACHE[key]=(time.monotonic(),data)
            return data
        except Exception as exc:
            message=type(exc).__name__+": source indisponible ou données invalides"
            if old:
                return dict(old[1],stale=True,error=message,cached=True)
            return dict(stale=True,error=message,fetched_at=None)

def quotes():
    def go():
        raw=public("tickers")
        q=b.quotes(raw,b.utc_ms())
        t=b.timestamp(raw["metadata"]["timestamp"])
        rows=[]
        for symbol in COINS:
            if symbol in q:
                v=q[symbol]
                rows.append(dict(symbol=symbol,bid=v["bid"],ask=v["ask"],mid=(v["bid"]+v["ask"])/2,
                                 spread=v["spread"],volume=v["volume"]))
        if not rows:
            raise ValueError("No quotes")
        return {"source":"Revolut X · EEA","market_at":ts(t),"quotes":rows}
    return cached("quotes",8,go)

def hourly(symbol):
    if symbol not in COINS:
        raise ValueError("Unsupported symbol")
    cycle=b.utc_ms()//b.PERIOD
    def go():
        raw=public("candles/"+symbol.replace("/","-"),interval=60,
                   since=(cycle-960)*b.PERIOD,until=cycle*b.PERIOD-1)
        return b.candles(raw["data"],cycle*b.PERIOD)
    key=("hourly",symbol,cycle)
    # Keep one frame per instrument, not an unbounded history.
    with CACHE_LOCK:
        lock=LOCKS.setdefault(("frame",symbol),RLock())
    with lock:
        old=CACHE.get(("frame",symbol))
        if old and old[0]==cycle:
            return old[1].copy()
        d=go()
        CACHE[("frame",symbol)]=(cycle,d)
        return d.copy()

def bands_frame(d):
    from gs_quant.timeseries.statistics import mean,std
    c=d.close
    m=mean(c,20).reindex(d.index)
    v=std(c,20).reindex(d.index)
    change=c.diff()
    gain=change.clip(lower=0).rolling(14).mean()
    loss=(-change).clip(lower=0).rolling(14).mean()
    rsi=(100*gain/(gain+loss).replace(0,float("nan"))).fillna(50)
    rows=[]
    for i,r in d.tail(140).iterrows():
        rows.append(dict(t=int(r.t),o=float(r.open),h=float(r.high),l=float(r.low),c=float(r.close),
                         v=num(r.volume),mean=num(m.loc[i]),upper=num(m.loc[i]+2*v.loc[i]),
                         lower=num(m.loc[i]-2*v.loc[i]),rsi=num(rsi.loc[i])))
    return rows

def crypto(symbol):
    if symbol not in COINS:
        raise ValueError("Unsupported symbol")
    def go():
        d=hourly(symbol)
        quant=x.quant_indicators(d)
        return dict(symbol=symbol,source="Revolut X · bougies horaires clôturées",
                    market_at=ts(int(d.t.iloc[-1])+b.PERIOD),bars=bands_frame(d),
                    quant=quant,bar_minutes=60)
    return cached(("crypto",symbol),20,go)

def model(symbol):
    if symbol not in COINS:
        raise ValueError("Unsupported symbol")
    def go():
        d=hourly(symbol)
        q=quotes()
        if q.get("stale"):
            raise ValueError("Quotes stale")
        tick=next(v for v in q["quotes"] if v["symbol"]==symbol)
        # Reuse the already validated FreqAI algorithm; no portfolio functions.
        forecast=b.forecast(d,symbol,tick["spread"],"freqai")
        ind=x.quant_indicators(d)
        f=flow(symbol)
        confirm=dict(ind=ind,ml=forecast)
        if not f.get("stale"):
            confirm.update(book=f.get("book"),buys=f.get("buys"))
        signals=list(a.votes(confirm))
        risk_ok=(ind["sigma"]<=.035 and ind["ewma"]<=.035 and ind["tail_6h"] is not None
                 and ind["tail_6h"]>=-.08 and ind["tail_samples"]>=40)
        validated=bool(forecast.get("eligible") and risk_ok and
                       any(v in signals for v in ("Momentum","Rebond","Flow")))
        return dict(symbol=symbol,source="FreqAI LightGBM + GS Quant + flux",
                    market_at=ts(int(d.t.iloc[-1])+b.PERIOD),ml=forecast,
                    risk=ind,signals=signals,risk_ok=risk_ok,validated=validated)
    return cached(("model",symbol),120,go)

def flow(symbol):
    if symbol not in COINS:
        raise ValueError("Unsupported symbol")
    def go():
        pair=symbol.replace("/","-")
        now=b.utc_ms()
        data={"symbol":symbol,"source":"Revolut X · carnet / transactions","market_at":now_iso()}
        errors=[]
        try:
            raw=public("order-book/"+pair,limit=10)
            data["book"]=a.book_share(raw,b.utc_ms())
            data["book_at"]=ts(b.timestamp(raw["metadata"]["timestamp"]))
        except Exception as exc:
            data["book"]=None; errors.append("Carnet "+type(exc).__name__)
        try:
            end=b.utc_ms()
            raw=public("trades/all",symbol=pair,start_date=end-b.PERIOD//2,end_date=end,limit=100)
            data["buys"]=a.trade_share(raw,symbol,end)
        except Exception as exc:
            data["buys"]=None; errors.append("Transactions "+type(exc).__name__)
        data["issues"]=errors
        return data
    return cached(("flow",symbol),20,go)

def solana():
    return cached("solana",120,x.solana_watch)

def stock(symbol):
    if symbol not in STOCKS:
        raise ValueError("Unsupported symbol")
    def go():
        import yfinance as yf
        # Intraday bars, not exchange-certified streaming. The provider may delay them.
        df=yf.Ticker(symbol).history(period="5d",interval="5m",prepost=True,auto_adjust=False,timeout=10)
        df=df.dropna(subset=["Open","High","Low","Close"])
        if len(df)<25:
            raise ValueError("No bars")
        d=pd.DataFrame(dict(t=[int(v.timestamp()*1000) for v in df.index],
                            open=df.Open.to_numpy(),high=df.High.to_numpy(),low=df.Low.to_numpy(),
                            close=df.Close.to_numpy(),volume=df.Volume.to_numpy()))
        q={}
        dlast=int(d.t.iloc[-1])
        return dict(symbol=symbol,source="Yahoo Finance via yfinance · différé possible",
                    market_at=ts(dlast),bar_minutes=5,bars=bands_frame(d),last=float(d.close.iloc[-1]),
                    change=float(d.close.iloc[-1]/d.close.iloc[-2]-1),quant=q,
                    note="Horodatage du début de la dernière bougie ; dernière bougie potentiellement incomplète. Aucun flux garanti en temps réel.")
    return cached(("stock",symbol),60,go)

def options(symbol,expiry=None):
    if symbol not in STOCKS:
        raise ValueError("Unsupported symbol")
    if expiry and (len(expiry)!=10 or any(c not in "0123456789-" for c in expiry)):
        raise ValueError("Invalid expiration")
    def go():
        import yfinance as yf
        t=yf.Ticker(symbol)
        dates=list(t.options)
        if not dates:
            raise ValueError("Option chain unavailable")
        chosen=expiry or dates[0]
        if chosen not in dates:
            raise ValueError("Unknown expiration")
        chain=t.option_chain(chosen)
        def rows(frame):
            out=[]
            for _,r in frame.iterrows():
                strike=num(r.get("strike"))
                if strike is None: continue
                stamp=r.get("lastTradeDate")
                traded=stamp.isoformat() if not pd.isna(stamp) else None
                out.append(dict(strike=strike,bid=num(r.get("bid")),ask=num(r.get("ask")),
                                last=num(r.get("lastPrice")),iv=num(r.get("impliedVolatility")),
                                volume=num(r.get("volume")),oi=num(r.get("openInterest")),last_trade=traded))
            return out
        return dict(symbol=symbol,source="Yahoo Finance via yfinance · cotations non garanties en temps réel",
                    expiries=dates,expiry=chosen,calls=rows(chain.calls),puts=rows(chain.puts))
    return cached(("option",symbol,expiry),90,go)

ROUTES={
 "/api/quotes":lambda p:quotes(),
 "/api/crypto":lambda p:crypto(p.get("symbol","")),
 "/api/model":lambda p:model(p.get("symbol","")),
 "/api/flow":lambda p:flow(p.get("symbol","")),
 "/api/solana":lambda p:solana(),
 "/api/stock":lambda p:stock(p.get("symbol","")),
 "/api/options":lambda p:options(p.get("symbol",""),p.get("expiry"))
}

class Handler(BaseHTTPRequestHandler):
    def send(self,status,data,mime):
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:")
        self.end_headers()
        try:
            self.wfile.write(data)
        except BrokenPipeError:
            pass
    def do_GET(self):
        # Local-only listener. No POST, account, order or credential route.
        parsed=urlparse(self.path)
        if parsed.path=="/":
            self.send(200,(ROOT/"terminal"/"index.html").read_bytes(),"text/html; charset=utf-8"); return
        if parsed.path not in ROUTES:
            self.send(404,b"Not found","text/plain"); return
        params={k:v[0] for k,v in parse_qs(parsed.query).items() if v}
        try:
            value=ROUTES[parsed.path](params)
            self.send(200,json.dumps(value,ensure_ascii=False,allow_nan=False).encode(),"application/json; charset=utf-8")
        except Exception as exc:
            self.send(400,json.dumps({"error":type(exc).__name__,"stale":True}).encode(),"application/json")
    def log_message(self,fmt,*args):
        return

def main():
    parser=argparse.ArgumentParser(description="Bibi Terminal, read-only.")
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--no-browser",action="store_true")
    args=parser.parse_args()
    server=ThreadingHTTPServer(("127.0.0.1",args.port),Handler)
    print(f"Bibi Terminal : http://127.0.0.1:{args.port} — lecture seule",flush=True)
    if not args.no_browser: webbrowser.open(f"http://127.0.0.1:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
if __name__=="__main__":
    main()
