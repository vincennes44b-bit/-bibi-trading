"""GitHub-native report and responsive SVG, with no external resources."""
from datetime import datetime
from zoneinfo import ZoneInfo
from html import escape
from arena import NAMES, START

COLORS = ("#57d6c6","#a599ff","#f9ad7d","#6bbaff","#eb8ec0","#f9d257")
ZONE = ZoneInfo("Europe/Paris")


def when(ms, fmt="%d/%m à %Hh%M"):
    return datetime.fromtimestamp(ms/1000,ZONE).strftime(fmt)


def fr(n, digits=2, signed=False):
    if abs(n) < .5*10**(-digits):
        n = 0.
    return format(n,("+" if signed else "")+"."+str(digits)+"f").replace(".",",")


def pct(n):
    return fr(100*n,2,True)+" %"


def chart(s):
    wallets = s["wallets"]
    values = [wallets[n]["equity"] for n in NAMES]
    hist = s["history"]
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="760" height="720" viewBox="0 0 760 720" role="img" aria-labelledby="title">',
             '<title id="title">Bibi V2, évolution des six portefeuilles fictifs en pourcentage</title>',
             '<rect width="760" height="720" rx="26" fill="#0c1c2b"/>',
             '<g font-family="DejaVu Sans, sans-serif">']
    def label(x,y,t,size=20,color="#9eb4c9",bold=False,anchor="start"):
        weight = 700 if bold else 400
        parts.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-weight="{weight}" font-size="{size}" fill="{color}">{escape(t)}</text>')
    def line(x1,y1,x2,y2,c,wide=1):
        parts.append(f'<path d="M{x1} {y1} L{x2} {y2}" fill="none" stroke="{c}" stroke-width="{wide}"/>')
    label(32,46,"BIBI   /   V2",24,"#57d6c6",True)
    label(728,46,"SIMULATION   ·   "+when(s["last"],"%d/%m   %H:%M"),19,"#b5cadc",True,"end")
    stale = any(w["marked"] != s["last"] for w in wallets.values())
    label(32,96,"Valorisation partielle" if stale else "Total des six portefeuilles",22)
    label(30,157,fr(sum(values),3)+" €",54,"#f8fbff",True)
    delta = sum(values) - START*6
    label(728,151,fr(delta,3,True)+" €   /   "+pct(delta/(START*6)),24,"#ffab98" if delta < 0 else "#57d6c6",True,"end")
    line(32,184,728,184,"#2a4154")
    label(32,224,"Performance depuis le départ",25,"#f8fbff",True)
    span = hist[-1][0] - hist[0][0]
    if s["cycles"] == 1:
        label(380,320,"Premier relevé enregistré",27,"#f8fbff",True,"middle")
        label(380,360,"Les courbes apparaîtront au prochain cycle.",21,"#a9bdd0",False,"middle")
    else:
        if s["cycles"] < 1500:
            hist = hist[1:]
        span = max(1,hist[-1][0]-hist[0][0])
        magnitudes = [100*(v/START-1) for row in hist for v in row[1:] if v is not None]
        high, low = max(.04,max(magnitudes)), min(-.04,min(magnitudes))
        def y(val):
            return 258+155*(high-val)/(high-low)
        for value in (high,0,low):
            yy = y(value)
            line(120,yy,725,yy,"#536b7d" if not value else "#294254")
            if not value or min(yy-258,413-yy) == 0:
                if value or min(yy-258,413-yy)>22:
                    label(105,round(yy+6),fr(value,2)+" %",17,anchor="end")
        for i,col in enumerate(COLORS):
            path, pen = [], "M"
            for row in hist:
                v = row[i+1]
                if v is None:
                    pen = "M"
                    continue
                xx = 120+605*(row[0]-hist[0][0])/span
                yy = y(100*(v/START-1))
                path.append(f"{pen}{xx:.1f} {yy:.1f}")
                pen = "L"
            d = " ".join(path)
            parts.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-width="3" stroke-linejoin="round"/>')
        for x,t,a in ((120,hist[0][0],"start"),(725,hist[-1][0],"end")):
            label(x,451,when(t,"%d/%m  %H:%M"),18,anchor=a)
    line(32,475,728,475,"#2a4154")
    for i,name in enumerate(NAMES):
        x,y0 = 34+352*(i%2), 528+68*(i//2)
        parts.append(f'<circle cx="{x+7}" cy="{y0-7}" r="7" fill="{COLORS[i]}"/>')
        label(x+26,y0,name,22,"#f8fbff",True)
        txt = pct(values[i]/START-1) if wallets[name]["marked"]==s["last"] else "n.d."
        label(x+315,y0,txt,21,COLORS[i],True,"end")
    parts.append("</g></svg>")
    return "\n".join(parts)+"\n"


def render(s):
    ws = s["wallets"]
    base = ws["Bitcoin"]
    last = s["last"]
    stale = [n for n in NAMES if ws[n]["marked"] != last]
    lines = ["# Bibi V2 · 6 portefeuilles fictifs","",
             f'**{when(last,"%d/%m/%Y à %Hh%M")} · Paris**   /   Cycle {s["cycles"]}   /   Départ le {when(s["started"])}',
             "", "![Valeur totale et évolution des six stratégies](performance.svg)", "",
             "9 € par stratégie au départ, soit 54 € simulés. Les valeurs incluent une revente estimée, frais et glissement compris. Aucun argent réel.", ""]
    if stale:
        lines += ["**Cours indisponible** pour "+", ".join(stale)+". Le total reprend la dernière valeur connue.", ""]
    if s.get("errors"):
        lines += ["**Collecte incomplète** · "+" · ".join(s["errors"]), ""]
    lines += ["## Portefeuilles", "", "| Stratégie | Valeur | Gain net | Position |","|:---|---:|---:|:---|"]
    for n in NAMES:
        w=ws[n]
        sym=w["position"]["symbol"].split("/")[0] if w["position"] else "Euros"
        val=fr(w["equity"],4)+" €" if n not in stale else "n.d."
        pnl=fr(w["equity"]-START,4,True)+" €" if n not in stale else "n.d."
        lines.append(f"| **{n}** | {val} | {pnl} | {sym} |")
    lines += ["", "## Décisions du dernier cycle",""]
    reasons={"time-exit":"Durée de 24 h", "horizon-6h":"Durée de 6 h", "stop-loss":"Seuil de perte",
             "take-profit":"Objectif atteint","risk-stop":"Pause risque"}
    for n in NAMES:
        w=ws[n]
        reason=reasons.get(w["reason"],w["reason"])
        lines.append(f'- **{n}** · {w["action"]} · {reason}')
    lines += ["","## Risque et résultats", "", "| Stratégie | Rendement | Écart BTC¹ | Repli max. | Ventes |","|:---|---:|---:|---:|---:|"]
    for n in NAMES:
        w=ws[n]
        perf=pct(w["equity"]/START-1) if n not in stale else "n.d."
        diff=fr(100*(w["equity"]-base["equity"])/START,2,True) if n not in stale and "Bitcoin" not in stale and n!="Bitcoin" else "—"
        count=sum(t["side"]=="SELL_PAPER" for t in w["trades"])
        lines.append(f'| {n} | {perf} | {diff} | {fr(100*w["max_dd"])} % | {count} |')
    lines += ["","¹ Écart de rendement en points de pourcentage. Le repli maximal mesure la plus forte baisse depuis un sommet observé. Les courbes identiques se superposent.", "",
              "## Signaux", "", f'{s.get("quoted",0)} paires cotées sur {s.get("market_count",0)} · {len(s["signals"])} sélectionnées · collecte et calcul en {fr(s.get("latency_s",0),1)} s', "",
              "| Paire | Prévision 6 h² | Carnet³ | Achats³ | Signaux |", "|:---|---:|---:|---:|:---|"]
    for sym,x in s["signals"].items():
        pred=x.get("ml",{}).get("prediction")
        share=lambda k: fr(x[k]*100,1)+" %" if x.get(k) is not None else "—"
        names="Écarté" if x.get("skip") else ", ".join(x["votes"]) or "—"
        lines.append(f'| {sym} | {pct(pred) if pred is not None else "—"} | {share("book")} | {share("buys")} | {names} |')
    lines += ["","² Prévision brute du modèle après validation historique. Un tiret indique une prévision indisponible ou filtrée.",
              "", "³ Part acheteuse en valeur sur les dix premiers niveaux de chaque côté du carnet et sur les transactions récentes disponibles. Un tiret indique des données insuffisantes.", "",
              "## 12 dernières opérations simulées",""]
    events=sorted([(t["utc_ms"],n,t["side"],t) for n,w in ws.items() for t in w["trades"]],key=lambda t:t[0], reverse=True)
    for at,n,side,t in events[:12]:
        act="Achat" if side=="BUY_PAPER" else "Vente"
        amount=t["cost"] if act=="Achat" else t["received"]
        pnl=" · résultat "+fr(t["pnl"],4,True)+" €" if "pnl" in t else ""
        lines.append(f'- {when(at)} · **{n}** · {act} {t["symbol"]} · {fr(amount,4)} €{pnl}')
    lines += ["","Mise à jour prévue toutes les 30 minutes. Actualiser la page et vérifier l’heure du dernier cycle. Les seuils de sortie sont contrôlés à chaque passage uniquement.",
              "", "[Exécutions GitHub](https://github.com/vincennes44b-bit/-bibi-trading/actions/workflows/paper.yml) · [Règles](README.md) · [Historique et état](state.json)", ""]
    return "\n".join(lines),chart(s)
