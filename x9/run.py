"""X9: read-only quotes. No trading, signing, wallet or secret interface."""
import json, math, time, re
from urllib.error import URLError
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, urlopen
from urllib.parse import urlencode

SRC=json.loads(Path(__file__).with_name('sources.json').read_text())
BPS=SRC['pumpdotfun-sdk']['bps']
TRAIL=dict(zip(SRC['freqtrade']['trail'],[.12,.15]))
SOL='So11111111111111111111111111111111111111112'
USD='EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'
DEX=SRC['solana-agent-kit']['symbol'].split('latest/')[0]
GEO='https://api.geckoterminal.com/api/v2/networks/solana/'
STATE=Path('state.json')
stats=Counter()
def utc():
    return datetime.now(timezone.utc)
def get(url,method=None):
    if method not in (None,'getRecentPrioritizationFees','getSlot'):
        raise ValueError('read only')
    data=json.dumps(dict(jsonrpc='2.0',id=1,method=method,params=[])).encode() if method else None
    headers={'Accept':'application/json','User-Agent':'BibiX9-paper/1.0'}
    if method: headers['Content-Type']='application/json'
    for attempt in range(2):
        try:
            with urlopen(Request(url,data,headers),timeout=8) as res:
                return json.loads(res.read(4000000))
        except (URLError,TimeoutError) as err:
            if attempt or getattr(err,'code',500)<500: raise
            time.sleep(1)
def rpc(method):
    return get('https://api.mainnet-beta.solana.com',method)['result']
def optional(label,fn,default):
    try: return fn()
    except Exception as e:
        stats[label+' / '+str(getattr(e,'code',type(e).__name__))]+=1
        return default
def fresh(ts,seconds):
    return -10 <= time.time()-datetime.fromisoformat(ts.replace('Z','+00:00')).timestamp() <= seconds
def fx():
    d=get('https://api.frankfurter.dev/v1/latest?base=EUR&symbols=USD')
    assert d['base']=='EUR' and fresh(d['date']+'T00:00:00Z',6*86400)
    rate=float(d['rates']['USD'])
    assert .5<rate<2
    return rate
def priority():
    v=sorted(i['prioritizationFee'] for i in rpc('getRecentPrioritizationFees'))
    return max(5000,math.ceil(v[len(v)*3//4]*300000/1e6))
def tip():
    t=get('https://bundles.jito.wtf/api/v1/bundles/tip_floor')[0]
    assert fresh(t['time'],900)
    return max(1000,math.ceil(t['landed_tips_75th_percentile']*1e9))
def addr(m):
    return bool(re.fullmatch('[1-9A-HJ-NP-Za-km-z]{32,44}',m))
def quote(a,b,n,slot):
    assert addr(a) and addr(b) and n>0
    q=get('https://api.jup.ag/swap/v1/quote?'+urlencode(dict(inputMint=a,outputMint=b,amount=n,slippageBps=150)))
    assert q['inputMint']==a and q['outputMint']==b and int(q['inAmount'])==n and q['routePlan']
    assert abs(int(q['contextSlot'])-slot)<220 and abs(float(q['priceImpactPct']))<=.03
    assert int(q['outAmount'])>0
    return int(q['outAmount'])
def fill(first,second):
    # Requote after latency. Apply additional adverse 0.5%, cap improvement.
    net=min(first,second)*(BPS-50)//BPS
    return net if net*BPS>=first*(BPS-150) else 0
def retry(a,b,n,first,slot):
    time.sleep(2)
    return fill(first,quote(a,b,n,slot))
def pools(page):
    d=get(GEO+'new_pools?page='+str(page))['data']
    return [p['relationships']['base_token']['data']['id'].split('_')[-1] for p in d]
def profiles():
    return [p['tokenAddress'] for p in get(DEX+'token-profiles/latest/v1') if p['chainId']=='solana']
def pairs(ms):
    return get(DEX+'tokens/v1/solana/'+','.join(ms))
def selected(p):
    t=p['txns']['m5']
    return (p['chainId']=='solana' and 60<=time.time()-p['pairCreatedAt']/1000<=21600
        and float((p.get('liquidity') or {}).get('usd') or 0)>=20000 and 0<float(p['priceChange']['m5'])<80
        and t['sells']>=3 and t['buys']>=10 and t['buys']>t['sells'] and float(p['volume']['m5'])>=500)
def risk(m,pair):
    d=get('https://api.rugcheck.xyz/v1/tokens/'+m+'/report')
    if d['mint']!=m or d['rugged'] is not False or any(d['token'][k]!=None for k in SRC['solana-trading-bot']['authorities']):
        return 'autorités ou fraude'
    if d['graphInsidersDetected'] or d['insiderNetworks'] or float(d['transferFee']['pct'])!=0 or any(r['level'] in ['danger','warn'] for r in d['risks']):
        return 'alerte RugCheck'
    markets=d['markets']
    if not any(x['pubkey']==pair and float(x['lp']['lpLockedPct'])>=95 for x in markets):
        return 'liquidité non verrouillée'
    owners=Counter()
    pools={v for x in markets for v in (x['pubkey'],x.get('liquidityA'),x.get('liquidityB')) if v}
    for h in d['topHolders']:
        if h['owner'] not in pools and h['address'] not in pools:
            owners[h['owner']]+=float(h['pct'])
    if len(owners)<10 or not 0<sum(sorted(owners.values())[-10:])<20:
        return 'concentration'
    return None
def scan(s):
    with ThreadPoolExecutor(4) as ex:
        jobs=[ex.submit(optional,'Gecko',lambda i=i:pools(i),[]) for i in (1,2,3)]
        ms=optional('profils',profiles,[])+[m for j in jobs for m in j.result()]
    ms=list(dict.fromkeys(m for m in ms if addr(m) and m not in (USD,SOL)))
    stats['tokens observés']=len(ms)
    best={}
    for i in range(0,len(ms),30):
        for p in optional('Dex',lambda:pairs(ms[i:i+30]),[]) or []:
            m=p['baseToken']['address']
            if m not in ms or not optional('paire incomplète',lambda:selected(p),False): continue
            if time.time()-s['seen'].get(m,0)<86400: continue
            if m not in best or p['liquidity']['usd']>best[m]['liquidity']['usd']: best[m]=p
    stats['signaux']=len(best)
    if ms and sum(v for k,v in stats.items() if k.startswith('Dex /'))>=math.ceil(len(ms)/30): stats['flux DEX absent']=1
    return sorted(best.items(),key=lambda z:z[1]['volume']['m5'],reverse=True)[:4]
def initial():
    return dict(cash=9.,positions={},seen={},events=[],cycles=0,trades=0,fees=0)
def event(s,msg):
    s['events']= (s['events']+[dict(runId=s['cycles'],seq=len(s['events']),stream=next(k for k in SRC['eliza']['streams'] if k=='action'),ts=utc().isoformat(),data={'message':msg})])[-60:]
def exit_reason(pos,value):
    pos['peak']=max(pos['peak'],value)
    r=value/pos['cost']-1
    if r<=-.20: return 'stop'
    if r>=.50: return 'objectif'
    if pos['peak']>=pos['cost']*(1+TRAIL['trailing_stop_positive_offset']) and value<=pos['peak']*(1-TRAIL['trailing_stop_positive']): return 'suiveur'
    if time.time()-pos['at']>=3600*4: return 'durée'
def trade(s):
    started=time.monotonic()
    with ThreadPoolExecutor(5) as ex:
        fxjob=ex.submit(fx)
        tipjob=ex.submit(optional,'Jito forfait',tip,20000)
        prjob=ex.submit(optional,'priorité forfait',priority,10000)
        slotjob=ex.submit(rpc,'getSlot')
        scanjob=ex.submit(scan,s)
        rate=fxjob.result()
        candidates=optional('découverte',scanjob.result,[])
        slot=slotjob.result()
        if time.monotonic()-started>25: slot=rpc('getSlot')
        sol=quote(SOL,USD,10000000,slot)/10000/rate
        assert 0<sol<10000
        base=(5000+prjob.result())*sol/1e9
        fee=base+tipjob.result()*sol/1e9
    rent=2039280*sol/1e9
    s['market']=dict(eurusd=rate,sol_eur=sol,fee_eur=fee,slot=slot)
    for m,pos in list(s['positions'].items()):
        q=optional('sortie indisponible',lambda:quote(m,USD,pos['units'],slot),0)
        if not q: continue
        pos['mark']=q*.995/1e6/rate-fee+pos['rent']*sol
        why=exit_reason(pos,pos['mark'])
        if why: pos['pending']=why
        why=pos.get('pending')
        if not why or s['cash']<fee: continue
        out=optional('devis vente',lambda:retry(m,USD,pos['units'],q,slot),None)
        if out is None: continue
        if not out:
            s['cash']-=min(s['cash'],base)
            s['fees']+=base
            event(s,'Vente échouée '+m)
            continue
        proceeds=out/1e6/rate-fee+pos['rent']*sol
        s['cash']+=proceeds
        s['fees']+=fee
        s['trades']+=1
        event(s,f"Vente {why} {m} · {proceeds-pos['cost']:+.4f} EUR · {out} µUSDC")
        del s['positions'][m]
    if fee>.05 or len(s['positions'])>=2 or any(p['mark'] is None for p in s['positions'].values()): return
    budget=min(2.,s['cash']-rent-fee-.25)
    if budget<1: return
    n=int(budget*rate*1e6)
    for m,p in candidates:
        if m in s['positions']: continue
        if time.monotonic()-started>75: break
        cause=optional('rapport',lambda:risk(m,p['pairAddress']),'rapport absent')
        if cause:
            stats[cause]+=1
            continue
        # Constant product stress check, independent of Jupiter route.
        depth=float(p['liquidity']['usd'])/2
        if depth/(depth+n/1e6)<.99: continue
        first=optional('devis achat',lambda:quote(USD,m,n,slot),0)
        if not first: continue
        rev=optional('test revente',lambda:quote(m,USD,first,slot),0)
        if rev<n*.94:
            stats['revente refusée']+=1
            continue
        units=optional('second achat',lambda:retry(USD,m,n,first,slot),None)
        if units is None: continue
        s['seen'][m]=time.time()
        if not units:
            s['cash']-=min(s['cash'],base)
            s['fees']+=base
            event(s,'Achat échoué '+m)
            break
        cost=n/1e6/rate+fee+rent
        s['cash']-=cost
        s['fees']+=fee
        s['positions'][m]=dict(first_quote=first,reverse_test=rev,entry_usdc_micro=n,entry_slot=slot,units=units,at=time.time(),cost=cost,peak=cost,rent=.00203928,mark=None)
        event(s,f'Achat {m} · {cost:.4f} EUR dont dépôt {rent:.4f} · {units} unités brutes')
        break
def save(s):
    positions=s['positions']
    marks=[p['mark'] for p in positions.values()]
    nav='en attente de devis' if None in marks else f"{s['cash']+sum(marks):.4f} €"
    lines=['# Bibi X9 · Solana','**Simulation uniquement** · départ 9 € · '+s['last'],'',
           '| Capital estimé | Liquidités | Positions | Ventes | Passages |','|---:|---:|---:|---:|---:|',
           f"| {nav} | {s['cash']:.4f} € | {len(marks)} | {s['trades']} | {s['cycles']} |",
           '',s['status'], '',f"Frais réseau simulés cumulés {s['fees']:.5f} €",'','## Dernier contrôle']
    lines += [f'- {k} · {v}' for k,v in stats.items()]
    lines+=['','## Positions']+[f"- {m} · {p['units']} unités brutes" for m,p in positions.items()]
    lines+=['','## Journal fictif']+['- '+e['ts'][:19]+' UTC · '+e['data']['message'] for e in reversed(s['events'][-12:])]
    lines+=['','[Méthode](README.md) · [Données](state.json)']
    Path('DASHBOARD.md').write_text('\n'.join(lines)+'\n')
    Path('tmp.json').write_text(json.dumps(s,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    Path('tmp.json').replace(STATE)
    print('\n'.join(lines[:16]))
if __name__=='__main__':
    if not __debug__: raise RuntimeError('Checks require normal Python mode')
    if not STATE.exists() and Path('DASHBOARD.md').exists(): raise RuntimeError('Missing prior state')
    s=json.loads(STATE.read_text()) if STATE.exists() else initial()
    s['cycles']+=1
    assert len(SRC)==9 and __debug__
    s['seen']={m:t for m,t in s['seen'].items() if time.time()-t<86400}
    s.pop('market',None)
    for p in s['positions'].values(): p['mark']=None
    try:
        trade(s)
        s['status']='Relevé effectué' if stats['tokens observés'] and not stats['flux DEX absent'] else 'Flux de découverte indisponible'
    except Exception as err:
        import traceback
        traceback.print_exc()
        s['status']='Données incomplètes · '+type(err).__name__+' '+str(getattr(err,'code',''))
    s['checks']=dict(stats)
    s['last']=utc().strftime('%Y-%m-%d %H:%M:%S UTC')
    save(s)

