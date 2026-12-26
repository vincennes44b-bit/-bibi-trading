"""Bibi: strictly fictitious EUR portfolio. Public market data only."""
import argparse, json, math, os, re, tempfile, time
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.parse import urlencode
from urllib.error import HTTPError

import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parent
BASE="https://revx.revolut.com/api/1.0/public/"
FEE=0.001  # conservative assumption, per side
SLIP=0.0005
HORIZON=6
MAX_PAIRS=6
INITIAL=9.0
STABLE={"EUR","USD","USDC","USDT","DAI","EURC","TUSD","PYUSD","USDE","USDS","RLUSD","EURI"}
PERIOD=3600_000
MODEL_PARAMS={"n_estimators":100,"learning_rate":0.04,"num_leaves":15,
              "min_child_samples":25,"random_state":42,"n_jobs":2,"verbosity":-1}
last_request=0.0

def utc_ms(): return int(time.time()*1000)

def timestamp(value):
    if isinstance(value,(int,float)): return int(value)
    return int(pd.Timestamp(value).timestamp()*1000)

def get_public(path, **params):
    """GET-only allowlist; never accepts credentials or writes."""
    global last_request
    book = re.fullmatch(r"order-book/[A-Z0-9]+-[A-Z0-9]+",path)
    if not (book or path in ("tickers","configuration/pairs","trades/all") or re.fullmatch(r"candles/[A-Z0-9]+-[A-Z0-9]+",path)):
        raise ValueError("Public path not allowed")
    base=BASE.replace("/1.0/","/2.0/") if book else BASE
    url=base+path+"?"+urlencode({"region":"EEA",**params})
    for attempt in range(3):
        time.sleep(max(0,1.1-(time.monotonic()-last_request)))
        last_request=time.monotonic()
        try:
            with urlopen(Request(url,headers={"Accept":"application/json","User-Agent":"Bibi-Paper/1.0"}),timeout=20) as r:
                if r.geturl().split("?")[0]!=url.split("?")[0]: raise ValueError("Unexpected redirect")
                return json.load(r)
        except HTTPError as e:
            if e.code not in (429,500,502,503,504) or attempt==2: raise
            delay=e.headers.get("Retry-After","1500")
            time.sleep(min(10,max(1.5,float(delay)/1000 if delay.isdigit() else 1.5)))
    raise RuntimeError("unreachable")

def pair_info(raw):
    d=raw.get("data",raw)
    return d.get("currency_pairs",d)

def quotes(raw, now):
    if raw.get("metadata",{}).get("region") not in (None,"EEA"): raise ValueError("Wrong region")
    delta=now-timestamp(raw["metadata"]["timestamp"])
    if delta>300_000 or delta< -60_000: raise ValueError("Stale ticker")
    data=raw["data"]
    if isinstance(data,dict): data=data["tickers"]
    ans={}
    for x in data:
        if x.get("region") not in (None,"EEA"): continue
        try:
            bid,ask=float(x["bid"]),float(x["ask"])
            vol=float(x.get("quote_volume_24h") or 0)
            if not all(map(math.isfinite,(bid,ask,vol))) or not 0<bid<=ask: continue
            ans[x["symbol"].replace("-","/")]={"bid":bid,"ask":ask,"volume":vol,"spread":2*(ask-bid)/(ask+bid)}
        except (ValueError,TypeError,KeyError): continue
    return ans

def eligible(pairs, q):
    out=[]
    for symbol,p in pairs.items():
        t=q.get(symbol)
        if p.get("status")!="active" or p.get("quote")!="EUR" or p.get("base") in STABLE or not t: continue
        if t["spread"]>0.003 or t["volume"]<10000: continue
        if float(p["min_order_size_quote"])>INITIAL*.5: continue
        out.append(symbol)
    return sorted(out,key=lambda s:q[s]["volume"],reverse=True)[:MAX_PAIRS]

def candles(raw, now):
    # Drop every still-open candle. Keep the final contiguous sequence only.
    end=(now//PERIOD)*PERIOD
    rows=[]
    for x in raw:
        if isinstance(x,dict):
            row=[timestamp(x["start"]),*[float(x[k]) for k in ("open","high","low","close","volume")]]
        else: row=[timestamp(x[0]),*map(float,x[1:])]
        if row[0]<end and all(math.isfinite(v) for v in row[1:]) and min(row[1:5])>0 and row[5]>=0:
            rows.append(row)
    d=pd.DataFrame(rows,columns=["t","open","high","low","close","volume"]).drop_duplicates("t").sort_values("t")
    if len(d)<300 or d["t"].iloc[-1]!=end-PERIOD: raise ValueError("Missing or stale completed candles")
    breaks=np.where(d.t.diff().fillna(PERIOD).to_numpy()!=PERIOD)[0]
    if len(breaks): d=d.iloc[breaks[-1]:]
    if len(d)<300: raise ValueError("Not enough contiguous candles")
    return d.reset_index(drop=True)

def features(d):
    c=d.close
    x=pd.DataFrame(index=d.index)
    for lag in (1,3,6,12,24): x["return_"+str(lag)]=c.pct_change(lag)
    for lag in (6,12,24,48):
        x["mean_"+str(lag)]=c/c.rolling(lag).mean()-1
        x["volatility_"+str(lag)]=c.pct_change().rolling(lag).std()
    x["range"]=(d.high-d.low)/c
    x["body"]=(c-d.open)/d.open
    x["volume"]=np.log1p(d.volume)-np.log1p(d.volume.rolling(24).mean())
    up=c.diff().clip(lower=0).rolling(14).mean()
    down=(-c.diff()).clip(lower=0).rolling(14).mean()
    x["rsi"]=up/(up+down+1e-12)
    return x.replace([np.inf,-np.inf],np.nan)

def fit_freqai(x,y, symbol, engine):
    """Use FreqAI's actual LightGBMRegressor.fit via a small integration adapter.
    The scheduling, features, validation and paper account are ours.
    A sklearn surrogate is available only in the explicitly offline test mode.
    """
    if engine=="offline-test":
        from sklearn.ensemble import HistGradientBoostingRegressor
        return HistGradientBoostingRegressor(max_iter=70,max_leaf_nodes=15,learning_rate=.04,random_state=42).fit(x,y)
    if engine!="freqai": raise ValueError("Unknown engine")
    from freqtrade.freqai.prediction_models.LightGBMRegressor import LightGBMRegressor
    from types import SimpleNamespace
    class StandaloneFit(LightGBMRegressor):
        # Only the fit interface is used; no native Freqtrade exchange or bot.
        def __init__(self):
            self.freqai_info={"data_split_parameters":{"test_size":0},"activate_tensorboard":False}
            self.model_training_parameters=dict(MODEL_PARAMS)
        def get_init_model(self,pair): return None
    with tempfile.TemporaryDirectory() as work:
        dk=SimpleNamespace(pair=symbol,data_path=Path(work))
        return StandaloneFit().fit({"train_features":x,"train_labels":y,
                                    "train_weights":np.ones(len(x)),
                                    "test_features":None,"test_labels":None,"test_weights":None},dk)

def forecast(d,symbol,spread,engine):
    x=features(d)
    y=d.close.shift(-HORIZON)/d.close-1
    clean=x.notna().all(axis=1)&y.notna()
    xx=x.loc[clean]; yy=y.loc[clean]
    if len(xx)<250 or x.iloc[-1].isna().any(): raise ValueError("Not enough model rows")
    cut=int(len(xx)*.8)
    # Embargo prevents labels of training observations crossing validation start.
    train=xx.iloc[:cut-HORIZON]; trainy=yy.iloc[:cut-HORIZON]
    val=xx.iloc[cut:]; valy=yy.iloc[cut:]
    if len(val)<50: raise ValueError("Insufficient validation")
    model=fit_freqai(train,trainy,symbol,engine)
    predictions=np.asarray(model.predict(val)).reshape(-1)
    cost=2*(FEE+SLIP)+spread
    threshold=cost+0.004
    chosen=valy.to_numpy()[predictions>=threshold]
    validation_net=float(chosen.mean()-cost) if len(chosen) else None
    if len(chosen)<5 or validation_net is None or validation_net<=0:
        return {"eligible":False,"validation_trades":int(len(chosen)),"validation_mean_net":validation_net}
    model=fit_freqai(xx,yy,symbol,engine)
    pred=float(np.asarray(model.predict(x.iloc[[-1]])).reshape(-1)[0])
    return {"eligible":bool(math.isfinite(pred) and pred>=threshold),"prediction":pred,
            "validation_trades":int(len(chosen)),"validation_mean_net":validation_net,"estimated_cost":cost}

def initial_state():
    return {"mode":"PAPER_ONLY","cash":INITIAL,"position":None,"peak":INITIAL,"halted":False,
            "last_signal_candle":None,"last_cycle":None,"trades":[],"summary":{}}

def load_state(path):
    if not path.exists(): return initial_state()
    s=json.loads(path.read_text())
    if s.get("mode")!="PAPER_ONLY" or s["cash"]<0: raise ValueError("Invalid paper state")
    return s

def write_state(path,s):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(s,indent=2,allow_nan=False)+"\n")
    os.replace(tmp,path)

def sell_value(pos,t):
    return pos["qty"]*t["bid"]*(1-SLIP)*(1-FEE)

def round_quantity(budget,ask,config):
    step=Decimal(config["base_step"])
    if step<=0: raise ValueError("Invalid lot step")
    p=Decimal(str(ask*(1+SLIP)))
    qty=(Decimal(str(budget))/(p*Decimal(str(1+FEE)))/step).to_integral_value(rounding=ROUND_DOWN)*step
    val=qty*p; paid=val*Decimal(str(1+FEE))
    if qty<Decimal(config["min_order_size"]) or val<Decimal(config["min_order_size_quote"]):
        return None
    if qty>Decimal(config["max_order_size"]) or paid>Decimal(str(budget)): return None
    return float(qty),float(paid)

def manage(s,q,now):
    pos=s["position"]
    if pos and pos["symbol"] not in q: raise ValueError("Current position has no valid quote")
    equity=s["cash"]+(sell_value(pos,q[pos["symbol"]]) if pos else 0)
    s["peak"]=max(s["peak"],equity)
    if equity<=s["peak"]*.95: s["halted"]=True
    if pos:
        value=sell_value(pos,q[pos["symbol"]])
        ratio=value/pos["paid"]-1
        reason="risk-stop" if s["halted"] else "stop-loss" if ratio<=-.025 else "take-profit" if ratio>=.04 else "time-exit" if now-pos["opened"]>=24*PERIOD else None
        if reason:
            s["cash"]+=value
            s["trades"].append({"side":"SELL_PAPER","symbol":pos["symbol"],"utc_ms":now,"received":value,"pnl":value-pos["paid"],"reason":reason})
            s["position"]=None

def enter(s, symbol, q,pairs,now):
    if s["position"] or s["halted"]: return False
    filled=round_quantity(s["cash"]*.5,q[symbol]["ask"],pairs[symbol])
    if not filled: return False
    qty,paid=filled
    s["cash"]-=paid
    s["position"]={"symbol":symbol,"qty":qty,"paid":paid,"opened":now}
    s["trades"].append({"side":"BUY_PAPER","symbol":symbol,"utc_ms":now,"qty":qty,"cost":paid})
    return True

def run_live(path):
    now=utc_ms()
    s=load_state(path)
    p=pair_info(get_public("configuration/pairs"))
    q=quotes(get_public("tickers"),utc_ms())
    selected=eligible(p,q)
    before=len(s["trades"])
    manage(s,q,now)
    cycle=now//PERIOD
    forecasts={}
    if s["last_signal_candle"]!=cycle and not s["position"] and not s["halted"] and before==len(s["trades"]):
        for symbol in selected:
            try:
                raw=get_public("candles/"+symbol.replace("/","-"),interval=60,since=(cycle-40*24)*PERIOD,until=cycle*PERIOD-1)
                d=candles(raw["data"],now)
                forecasts[symbol]=forecast(d,symbol,q[symbol]["spread"],"freqai")
            except Exception as e:
                forecasts[symbol]={"eligible":False,"error":type(e).__name__+": "+str(e)[:160]}
        # A model failure is visible. No substitute model, no real or virtual order.
        candidates=[(v["prediction"]-v["estimated_cost"],sym) for sym,v in forecasts.items() if v.get("eligible")]
        if candidates:
            # Refresh real market quote before simulating a fill.
            new_q=quotes(get_public("tickers"),utc_ms())
            _,sym=max(candidates)
            if sym in eligible(p,new_q) and abs(new_q[sym]["ask"]/q[sym]["ask"]-1)<=.003:
                enter(s,sym,new_q,p,utc_ms())
                q=new_q
        if not forecasts or any("error" not in v for v in forecasts.values()):
            s["last_signal_candle"]=cycle
    s["last_cycle"]=datetime.now(timezone.utc).isoformat()
    value=s["cash"]+(sell_value(s["position"],q[s["position"]["symbol"]]) if s["position"] else 0)
    s["summary"]={"paper_equity_eur":round(value,6),"cash_eur":round(s["cash"],6),"universe_pairs":len(p),
                  "quoted_pairs":len(q),"eligible_for_training":selected,"last_forecasts":forecasts,
                  "engine":"FreqAI LightGBMRegressor.fit","position":s["position"],"halted":s["halted"]}
    write_state(path,s)
    print(json.dumps(s["summary"],indent=2))
    if forecasts and all("error" in v for v in forecasts.values()):
        print("ATTENTION : aucun modèle n'a pu être exécuté; aucune entrée simulée.")
        raise SystemExit(2)

def offline(data_dir, engine):
    result={}
    for file in sorted(Path(data_dir).glob("*.json")):
        data=json.loads(file.read_text())
        rows=data["candles"]; end=timestamp(rows[-1][0])+PERIOD
        d=candles(rows,end)
        result[file.stem.replace("-","/")]=forecast(d,file.stem.replace("-","/"),data["spread"],engine)
    print(json.dumps({"mode":engine,"forecasts":result},indent=2,allow_nan=False))

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("--offline-data",type=Path)
    cli.add_argument("--engine",choices=("freqai","offline-test"),default="freqai")
    cli.add_argument("--state",type=Path,default=ROOT/"state.json")
    cli.add_argument("--option", nargs=5, type=float, metavar=("SPOT","STRIKE","DAYS","IV","RATE"),
                     help="Call européen : cours, strike, jours, volatilité et taux décimaux")
    cli.add_argument("--premium", type=float, default=None, help="Prime par unité, pour les scénarios")
    args=cli.parse_args()
    if args.option:
        from bibi_x10 import option_report
        print(json.dumps(option_report(*args.option, premium=args.premium), indent=2, allow_nan=False))
    elif args.offline_data: offline(args.offline_data,args.engine)
    elif args.engine!="freqai": cli.error("Offline surrogate prohibited for scheduled execution")
    else:
        from bibi_x10 import run
        run(args.state)

