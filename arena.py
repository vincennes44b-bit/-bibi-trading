"""Six independent, long-only paper portfolios sharing one Revolut X snapshot."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import math
import re
import time
from pathlib import Path
import bibi as b

NAMES = ("Original", "Momentum", "Rebond", "Flow", "Fusion", "Bitcoin")
BTC = "BTC/EUR"
H = b.PERIOD
START = b.INITIAL


def fresh(previous=None):
    state = {"mode": "PAPER_ONLY", "version": 2, "cycles": 0, "started": None,
             "last": None, "history": [], "wallets": {}, "models": {}, "model_hour": None}
    if previous is not None:
        if previous.get("mode") != "PAPER_ONLY" or "version" in previous or "trades" not in previous:
            raise ValueError("Invalid V1 archive")
        state["archive_v1"] = previous
    for name in NAMES:
        state["wallets"][name] = dict(b.initial_state(), equity=START, max_dd=0.0,
                                      action="Attente", reason="", marked=None)
    return state


def restore(path):
    if not path.exists():
        return fresh()
    s = json.loads(path.read_text())
    if "version" not in s:
        return fresh(s)
    if s["mode"] != "PAPER_ONLY" or s["version"] != 2 or set(s["wallets"]) != set(NAMES):
        raise ValueError("Unexpected paper format")
    for w in s["wallets"].values():
        if w["mode"] != "PAPER_ONLY" or not math.isfinite(w["cash"]) or w["cash"] < 0:
            raise ValueError("Invalid wallet")
        if w["position"] and not (w["position"]["qty"] > 0 and w["position"]["paid"] > 0):
            raise ValueError("Invalid position")
    return s


def book_share(raw, now):
    meta = raw["metadata"]
    if meta.get("region") != "EEA" or abs(now - b.timestamp(meta["timestamp"])) > 120000:
        raise ValueError("Book region or time")
    def levels(side):
        rows = [(float(r["price"]), float(r["quantity"])) for r in raw["data"][side]]
        if not rows or any(not (p > 0 and v > 0 and math.isfinite(p*v)) for p,v in rows):
            raise ValueError("Invalid order book")
        return sorted(rows, reverse=side == "bids")[:10]
    bids, asks = levels("bids"), levels("asks")
    if bids[0][0] >= asks[0][0]:
        raise ValueError("Crossed book")
    amounts = [sum(p*v for p,v in rows) for rows in (bids, asks)]
    return amounts[0] / sum(amounts)


def trade_share(raw, symbol, now):
    volumes = []
    for r in raw["data"]:
        if r.get("region") != "EEA" or r["symbol"].replace("-", "/") != symbol:
            continue
        if not 0 <= now - b.timestamp(r["timestamp"]) <= H//2:
            continue
        amount = float(r["price"]) * float(r["quantity"])
        if r["side"] in ("buy", "sell") and amount > 0 and math.isfinite(amount):
            volumes.append((amount, r["side"]))
    if len(volumes) < 5:
        return None
    return sum(a for a,side in volumes if side=="buy") / sum(a for a,side in volumes)


def indicators(d):
    c = d.close
    vol = d.volume.iloc[-25:-1].mean()
    changes = c.pct_change()
    gains = changes.iloc[-15:-1].clip(lower=0).sum()
    losses = -changes.iloc[-15:-1].clip(upper=0).sum()
    return dict(r1=float(changes.iloc[-1]), r3=float(c.iloc[-1]/c.iloc[-4]-1),
                r12=float(c.iloc[-1]/c.iloc[-13]-1),
                sigma=float(changes.iloc[-24:].std()),
                rsi=float(100*gains/(gains+losses)) if gains+losses else 50.,
                volume=float(d.volume.iloc[-1]/vol) if vol else 0.)


def votes(x):
    # Missing feeds never count as favourable evidence.
    a = x.get("ind")
    m = x.get("ml", {})
    signals = {}
    if m.get("eligible"):
        signals["Original"] = m["prediction"] - m["estimated_cost"]
    if a and a["sigma"] <= .05:
        if a["r3"] >= .008 and a["r12"] > 0 and a["r1"] > 0 and a["volume"] >= 1.2:
            signals["Momentum"] = a["r3"] * min(3., a["volume"])
        if a["rsi"] < 33 and a["r12"] < -.01 and a["r1"] >= .002 and a["volume"] >= .7:
            signals["Rebond"] = (33-a["rsi"])/100 + a["r1"]
    book, buys = x.get("book"), x.get("buys")
    if book is not None and buys is not None and book >= .60 and buys >= .58:
        signals["Flow"] = (book + buys)/2 - .5
    if len(signals) >= 2 and a and a["sigma"] <= .035:
        signals["Fusion"] = len(signals) + sum(min(.25,v) for v in signals.values())
    return signals


def collect(s, indicator_fn=indicators):
    pairs = b.pair_info(b.get_public("configuration/pairs"))
    first = b.get_public("tickers")
    now = b.utc_ms()
    q0 = b.quotes(first, now)
    selected = [k for k in b.eligible(pairs,q0) if re.fullmatch("[A-Z0-9]+/EUR", k)]
    hour = now//H
    models = dict(s["models"]) if s["model_hour"] == hour else {}
    rows, errors = {}, []
    def fail(sym, stage, ex):
        errors.append(f"{sym} · {stage} ({type(ex).__name__})")
        print(errors[-1], str(ex)[:160], flush=True)
    for sym in selected:
        x = rows[sym] = {"ask": q0[sym]["ask"]}
        pair = sym.replace("/", "-")
        try:
            raw = b.get_public("candles/"+pair, interval=60, since=(hour-960)*H, until=hour*H-1)
            d = b.candles(raw["data"], now)
            x["ind"] = indicator_fn(d)
            if sym not in models:
                models[sym] = b.forecast(d, sym, q0[sym]["spread"], "freqai")
            x["ml"] = models[sym]
        except Exception as ex:
            fail(sym, "bougies ou FreqAI", ex)
    for sym,x in rows.items():
        pair = sym.replace("/", "-")
        try:
            end = b.utc_ms()
            raw = b.get_public("trades/all", symbol=pair, start_date=end-H//2, end_date=end, limit=100)
            x["buys"] = trade_share(raw, sym, end)
        except Exception as ex:
            fail(sym, "transactions", ex)
        try:
            raw = b.get_public("order-book/"+pair, limit=10)
            x["book"] = book_share(raw,b.utc_ms())
            x["book_at"] = b.timestamp(raw["metadata"]["timestamp"])
        except Exception as ex:
            fail(sym, "carnet", ex)
    raw = b.get_public("tickers")
    at = b.utc_ms()
    quotes = b.quotes(raw, at)
    if not quotes or not pairs:
        raise ValueError("No quotes or pairs")
    valid = set(b.eligible(pairs, quotes))
    for sym,x in rows.items():
        if sym not in valid or abs(quotes[sym]["ask"]/x["ask"] - 1) > .003 or at//H != hour:
            x["skip"] = True
            continue
        if "book_at" in x and at - x["book_at"] > 120000:
            x.pop("book")
        if x.get("ml",{}).get("eligible"):
            cost = quotes[sym]["spread"] + 2*(b.FEE+b.SLIP)
            x["ml"] = dict(x["ml"], estimated_cost=cost, eligible=x["ml"]["prediction"] >= cost+.004)
    s.update(models=models, model_hour=hour, errors=errors, quoted=len(quotes),
             market_count=len(pairs), latency_s=round((at-now)/1000,1))
    return at, pairs, quotes, rows


def mark(w, quotes, now):
    pos = w["position"]
    w["equity"] = w["cash"] + (b.sell_value(pos, quotes[pos["symbol"]]) if pos else 0)
    w["peak"] = max(w["peak"], w["equity"])
    w["max_dd"] = max(w["max_dd"], 1-w["equity"]/w["peak"])
    w["marked"] = now


def step(name, account, now, pairs, quotes, rows):
    w = deepcopy(account)
    pos = w["position"]
    w.update(action="Attente", reason="Aucun signal confirmé")
    if pos and pos["symbol"] not in quotes:
        w.update(action="Donnée absente", reason="Dernière valorisation conservée")
        return w
    if name == "Bitcoin":
        if not pos:
            t = quotes.get(BTC)
            if not t or BTC not in pairs or pairs[BTC]["status"] != "active" or t["spread"] > .003:
                raise ValueError("BTC/EUR unavailable at start")
            fill = b.round_quantity(w["cash"],t["ask"],pairs[BTC])
            if not fill:
                raise ValueError("BTC below minimum lot")
            qty, paid = fill
            w["cash"] -= paid
            w["position"] = dict(symbol=BTC, qty=qty, paid=paid, opened=now)
            w["trades"].append(dict(side="BUY_PAPER", symbol=BTC, qty=qty, cost=paid, utc_ms=now))
            w["action"] = "Achat"
        else:
            w["action"] = "Conservation"
        w["reason"] = "Référence BTC sans stop"
    else:
        b.manage(w,quotes,now)
        if pos and w["position"] and name != "Original" and now-pos["opened"] >= 6*H:
            value = b.sell_value(pos,quotes[pos["symbol"]])
            w["cash"] += value
            w["trades"].append(dict(side="SELL_PAPER", symbol=pos["symbol"], utc_ms=now,
                                    received=value, pnl=value-pos["paid"], reason="horizon-6h"))
            w["position"] = None
        if w["halted"]:
            w.update(action="Pause risque", reason="Baisse de 5 % depuis le sommet")
        elif pos:
            if w["position"]:
                w.update(action="Conservation", reason="Seuils de sortie non atteints")
            else:
                w.update(action="Vente", reason=w["trades"][-1]["reason"])
        elif name == "Original" and w["last_signal_candle"] == now//H:
            w["reason"] = "Prochaine clôture horaire"
        else:
            ready = [x for x in rows.values() if not x.get("skip")]
            feeds = {"Original":any("ml" in x for x in ready),
                     "Momentum":any("ind" in x for x in ready),
                     "Rebond":any("ind" in x for x in ready),
                     "Flow":any(x.get("book") is not None and x.get("buys") is not None for x in ready),
                     "Fusion":any("ind" in x and ("ml" in x or
                               (x.get("book") is not None and x.get("buys") is not None)) for x in ready)}
            if not feeds[name]:
                w["reason"] = "Données insuffisantes"
            else:
                if name == "Original":
                    w["last_signal_candle"] = now//H
                choices = [(x["votes"][name],sym) for sym,x in rows.items() if name in x["votes"]]
                if choices:
                    _,sym = max(choices)
                    if b.enter(w,sym,quotes,pairs,now):
                        w.update(action="Achat",reason=sym)
                    else:
                        w["reason"] = "Lot minimal ou plafond"
    mark(w,quotes,now)
    return w


def advance(s, now, pairs, quotes, rows):
    if s["last"] is not None and now <= s["last"]:
        raise ValueError("Cycle not newer than saved state")
    for sym,x in rows.items():
        x["votes"] = {} if x.get("skip") else votes(x)
    def evaluate(name):
        return step(name,s["wallets"][name],now,pairs,quotes,rows)
    with ThreadPoolExecutor(max_workers=6) as pool:
        wallets = dict(zip(NAMES,pool.map(evaluate,NAMES)))
    if not s["cycles"]:
        s["started"] = now
        s["history"] = [[now-1]+[START]*len(NAMES)]
    s.update(last=now,cycles=s["cycles"]+1,wallets=wallets,signals=rows)
    s["history"].append([now]+[round(wallets[n]["equity"],6) if wallets[n]["marked"]==now else None
                              for n in NAMES])
    s["history"] = s["history"][-1500:]
    return s


def run(path):
    from dashboard import render
    s = restore(path)
    advance(s,*collect(s))
    md, svg = render(s)
    path.with_name("DASHBOARD.md").write_text(md, encoding="utf-8")
    path.with_name("performance.svg").write_text(svg, encoding="utf-8")
    b.write_state(path,s)
    print(md)
    if s.get("errors") or any(w["marked"]!=s["last"] for w in s["wallets"].values()):
        print("::warning::Couverture incomplète. Consulter le tableau de bord.")

