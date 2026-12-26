"""One experimental paper portfolio; existing market feeds + GS Quant local analytics."""
from copy import deepcopy
from datetime import datetime
import json
import math
from pathlib import Path
from statistics import median, NormalDist
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import arena as a
import bibi as b

VERSION = 10
H = b.PERIOD
START = b.INITIAL

def quant_indicators(d):
    # Real GS Quant functions, all local; no Marquee session or credentials.
    from gs_quant.timeseries.statistics import std, mean, exponential_std
    out = a.indicators(d)
    c = d.close.astype(float)
    r = c.pct_change().dropna()
    sigma = float(std(r, 24).iloc[-1])
    ewma = float(exponential_std(r, beta=.94).iloc[-1])
    slow_mean = float(mean(c, 48).iloc[-1])
    # Disjoint 6-hour returns avoid overlapping historical risk samples.
    r6 = c.iloc[::-6].iloc[::-1].pct_change().dropna()
    loss = float(r6.quantile(.10)) if len(r6) >= 40 else None
    recent = float(std(r.iloc[:-1], 6).iloc[-1])
    baseline = float(std(r.iloc[:-1], 48).iloc[-1])
    out.update(sigma=sigma, ewma=ewma, trend=float(c.iloc[-1]/slow_mean-1),
               tail_6h=loss, tail_samples=int(len(r6)),
               compression=bool(baseline>0 and recent<.65*baseline),
               breakout=bool(c.iloc[-1]>c.iloc[-25:-1].max()),
               quant_engine="GS Quant")
    return out

def fresh(previous=None):
    s = dict(mode="PAPER_ONLY", version=VERSION, cycles=0, last=None,
             started=None, history=[], signals={}, models={}, model_hour=None,
             wallet=dict(b.initial_state(), equity=START, max_dd=0., marked=None,
                         action="Attente", reason="Nouveau portefeuille fictif"))
    if previous is not None:
        if previous.get("mode") != "PAPER_ONLY" or previous.get("version") not in (2, None):
            raise ValueError("Invalid archive")
        s["archive_previous"] = deepcopy(previous)
    return s

def restore(path):
    if not path.exists():
        return fresh()
    s = json.loads(path.read_text())
    if s.get("version") != VERSION:
        return fresh(s)
    w = s["wallet"]
    if s.get("mode") != "PAPER_ONLY" or w.get("mode") != "PAPER_ONLY":
        raise ValueError("Not paper mode")
    if not all(math.isfinite(w[k]) and w[k]>=0 for k in ("cash","equity","peak","max_dd")):
        raise ValueError("Invalid paper balances")
    pos = w["position"]
    if pos and not all(math.isfinite(pos[k]) and pos[k]>0 for k in ("qty","paid")):
        raise ValueError("Invalid position")
    return s

def rank(rows, quotes, pairs):
    # Relative momentum is calculated only from simultaneously eligible pairs.
    valid = [x["ind"]["r12"] for x in rows.values()
             if not x.get("skip") and x.get("ind") and math.isfinite(x["ind"].get("r12", math.nan))]
    center = median(valid) if len(valid)>=3 else None
    eligible = set(b.eligible(pairs, quotes))
    choices = []
    for sym,x in rows.items():
        x["decision"] = {"status":"Wait","reason":"Données ou validation insuffisantes"}
        if x.get("skip") or sym not in eligible:
            x["decision"]["reason"]="Cotations écartées"
            continue
        ind = x.get("ind", {})
        ml = x.get("ml", {})
        votes = a.votes(x)
        required = ("sigma","ewma","tail_6h","trend","r12","r1")
        if ind.get("quant_engine")!="GS Quant" or any(
            ind.get(k) is None or not math.isfinite(ind[k]) for k in required
        ) or ind.get("tail_samples",0)<40:
            continue
        if not (0<=ind["sigma"]<=.035 and 0<=ind["ewma"]<=.035 and ind["tail_6h"]>=-.08):
            x["decision"]["reason"]="Risque GS Quant trop élevé"
            continue
        # FreqAI's validation must be positive after costs.
        net = ml.get("validation_mean_net")
        if ("Original" not in votes or ml.get("validation_trades",0)<5 or
            net is None or not math.isfinite(net) or net<=0):
            x["decision"]["reason"]="FreqAI non confirmé hors entraînement"
            continue
        cost = quotes[sym]["spread"]+2*(b.FEE+b.SLIP)
        edge = ml["prediction"]-cost
        if not math.isfinite(edge) or edge<.004:
            x["decision"]["reason"]="Prévision nette sous le seuil"
            continue
        confirms = [k for k in ("Momentum","Rebond","Flow") if k in votes]
        if center is not None and ind["r12"]>max(center,0) and ind["trend"]>0:
            confirms.append("Rotation relative")
        if ind.get("compression") and ind.get("breakout") and ind["r1"]>0:
            confirms.append("Rupture compression")
        # Correlated price-based signals are treated as one family; flow separately.
        families = int(any(k!="Flow" for k in confirms))+int("Flow" in confirms)
        if not families:
            x["decision"]["reason"]="Aucune confirmation complémentaire"
            continue
        risk = max(.005, abs(min(0,ind["tail_6h"])), ind["ewma"]*math.sqrt(6))
        score = edge/risk * (1+.15*families)
        x["decision"] = dict(status="Candidat",reason="FreqAI + "+", ".join(confirms),
                              edge=edge,score=score,estimated_cost=cost,risk_scale=risk)
        choices.append((score,sym))
    return sorted(choices, key=lambda x:(-x[0],x[1]))

def advance(s,now,pairs,quotes,rows):
    if s["last"] is not None and now<=s["last"]:
        raise ValueError("Cycle not newer than saved state")
    w = s["wallet"]
    candidates = rank(rows,quotes,pairs)
    pos = w["position"]
    w.update(action="Attente",reason="Aucun signal confirmé")
    if pos and pos["symbol"] not in quotes:
        w.update(action="Donnée absente",reason="Dernière valorisation conservée")
    else:
        b.manage(w,quotes,now)
        if pos and w["position"] and now-pos["opened"]>=6*H:
            value = b.sell_value(pos,quotes[pos["symbol"]])
            w["cash"] += value
            w["trades"].append(dict(side="SELL_PAPER",symbol=pos["symbol"],utc_ms=now,
                                    received=value,pnl=value-pos["paid"],reason="horizon-6h"))
            w["position"] = None
        if w["halted"]:
            w.update(action="Pause risque",reason="Repli de 5 % depuis le sommet")
        elif pos:
            w.update(action="Conservation" if w["position"] else "Vente",
                     reason="Seuils non atteints" if w["position"] else w["trades"][-1]["reason"])
        elif w["last_signal_candle"]==now//H:
            w["reason"]="Entrée déjà simulée dans cette heure"
        else:
            for _,sym in candidates:
                if b.enter(w,sym,quotes,pairs,now):
                    w["last_signal_candle"]=now//H
                    w.update(action="Achat",reason=sym+" : "+rows[sym]["decision"]["reason"])
                    break
            else:
                if candidates:
                    w["reason"]="Lots minimaux ou plafonds incompatibles"
        a.mark(w,quotes,now)
    if not s["cycles"]:
        s["started"]=now
        s["history"]=[[now-1,START]]
    s.update(last=now,cycles=s["cycles"]+1,signals=rows)
    s["history"].append([now,round(w["equity"],6) if w["marked"]==now else None])
    s["history"]=s["history"][-1500:]
    return s

def solana_watch():
    # Reuse the actual X9 discovery and RugCheck risk filters, without calling trade().
    from x9 import run as legacy
    legacy.stats.clear()
    rows=legacy.optional("découverte",lambda:legacy.scan({"seen":{}}),[])
    accepted=0
    for mint,pair in rows:
        cause=legacy.optional("rapport",lambda:legacy.risk(mint,pair["pairAddress"]),"rapport absent")
        if cause:
            legacy.stats[cause]+=1
        else:
            accepted+=1
    return {"mode":"observation uniquement","observed":int(legacy.stats["tokens observés"]),
            "candidates":len(rows),"risk_passed":accepted,
            "checks":dict(legacy.stats)}

def report(s):
    fmt=lambda ms: datetime.fromtimestamp(ms/1000,ZoneInfo("Europe/Paris")).strftime("%d/%m/%Y %H:%M")
    w=s["wallet"]
    stale=w["marked"]!=s["last"]
    position=w["position"]["symbol"] if w["position"] else "EUR"
    lines=["# Bibi X10 · portefeuille unique", "",
           f'**{fmt(s["last"])} (Paris)** · Cycle {s["cycles"]} · Simulation uniquement',
           "", f'Capital de départ : **{START:.2f} €** · Valeur : **{w["equity"]:.4f} €**'+(" (périmée)" if stale else ""),
           f'Résultat : {w["equity"]-START:+.4f} € · Repli observé maximal : {100*w["max_dd"]:.2f} %',
           f'Position : {position} · {w["action"]} · {w["reason"]}',
           "", "## Analyse des paires", "",
           "| Paire | Risque 6 h (quantile 10 %) | Prévision nette | Décision |",
           "|---|---:|---:|---|"]
    for sym,x in s["signals"].items():
        d=x["decision"]; tail=x.get("ind",{}).get("tail_6h"); edge=d.get("edge")
        fmtpct=lambda v: "—" if v is None else f"{100*v:+.2f} %"
        lines.append(f'| {sym} | {fmtpct(tail)} | {fmtpct(edge)} | {d["reason"]} |')
    if s.get("errors"):
        lines += ["","Collecte partielle : "+", ".join(s["errors"])]
    if s.get("solana"):
        sol=s["solana"]
        lines += ["","## Surveillance Solana (X9 intégré, sans position)",
                  f'{sol.get("observed",0)} tokens observés · {sol.get("candidates",0)} candidats · {sol.get("risk_passed",0)} contrôles de risque franchis.',
                  "Aucune transaction sur ces microcapitalisations. [Historique X9 archivé](x9/DASHBOARD.md)."]
        if sol.get("error"):
            lines.append("Flux Solana indisponible : "+sol["error"])
    lines += ["","## Dernières opérations simulées",""]
    for t in reversed(w["trades"][-12:]):
        value=t["cost"] if t["side"]=="BUY_PAPER" else t["received"]
        lines.append(f'- {fmt(t["utc_ms"])} · {t["side"]} · {t["symbol"]} · {value:.4f} €')
    lines += ["","Échantillon expérimental, frais et glissement hypothétiques. Aucun ordre réel.",
              "Les anciennes simulations sont conservées dans archive_previous de state.json.",
              "[État](state.json) · [Règles](README.md) · [Exécutions](https://github.com/vincennes44b-bit/-bibi-trading/actions/workflows/paper.yml)",""]
    return "\n".join(lines)

def run(path):
    # Fail before touching state when the quantitative dependency is missing.
    from gs_quant.timeseries.statistics import std
    s=restore(path)
    advance(s,*a.collect(s,indicator_fn=quant_indicators))
    try:
        s["solana"]=solana_watch()
    except Exception as exc:
        s["solana"]={"mode":"observation uniquement","error":type(exc).__name__}
    md=report(s)
    b.write_state(path,s)
    path.with_name("DASHBOARD.md").write_text(md, encoding="utf-8")
    print(md)

def option_report(spot,strike,days,iv,rate,premium=None):
    """European call model, no dividends. Manual inputs; never a market quote."""
    if not all(math.isfinite(v) for v in (spot,strike,days,iv,rate)) or min(spot,strike,days,iv)<=0:
        raise ValueError("Positive spot, strike, days and IV required")
    if premium is not None and (not math.isfinite(premium) or premium<0):
        raise ValueError("Invalid premium")
    n=NormalDist()
    def model(s,t,v):
        if t<=0:
            return max(s-strike,0), None, None
        d1=(math.log(s/strike)+(rate+v*v/2)*t)/(v*math.sqrt(t))
        d2=d1-v*math.sqrt(t)
        return s*n.cdf(d1)-strike*math.exp(-rate*t)*n.cdf(d2),d1,d2
    t=days/365
    price,d1,d2=model(spot,t,iv)
    scenarios=[]
    for move in (-.20,-.10,0,.10,.20):
        s=spot*(1+move)
        for left in (days,days/2,0):
            p,_,_=model(s,left/365,iv)
            scenarios.append(dict(spot=s,days_left=left,theoretical_price=p,
                                  pnl_per_unit=None if premium is None else p-premium))
    return dict(model="Black-Scholes European call, no dividends; hypothetical",
                units="USD per underlying unit if inputs in USD",
                price=price,delta=n.cdf(d1),gamma=n.pdf(d1)/(spot*iv*math.sqrt(t)),
                vega_per_vol_point=spot*n.pdf(d1)*math.sqrt(t)/100,
                theta_one_day=model(spot,max(0,t-1/365),iv)[0]-price,
                terminal_itm_risk_neutral=n.cdf(d2),
                break_even_at_expiry=None if premium is None else strike+premium,
                scenarios=scenarios)
