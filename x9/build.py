"""Rebuild the offline compatibility data from nine exact GitHub snapshots."""
from pathlib import Path
import tarfile, hashlib, json, re, urllib.request
sources = {
'xai-org/xai-sdk-python':('src/xai_sdk/chat.py','ROLE_USER'),
'sendaifun/solana-agent-kit':('packages/plugin-token/src/dexscreener/tools/get_token_data.ts','https://api.dexscreener.com/latest/dex/search?q='),
'rckprtr/pumpdotfun-sdk':('src/bondingCurveAccount.ts','virtualTokenReserves + amount'),
'kukapay/rug-check-mcp':('main.py','SOLSNIFFER_API_KEY'),
'warp-id/solana-trading-bot':('filters/renounced.filter.ts','freezeAuthorityOption'),
'helius-labs/helius-sdk':('src/rpc/methods/getPriorityFeeEstimate.ts','getPriorityFeeEstimate'),
'jito-labs/searcher-examples':('cli/src/main.rs','tip_account'),
'freqtrade/freqtrade':('freqtrade/strategy/interface.py','trailing_stop_positive_offset'),
'elizaOS/eliza':('packages/core/src/types/agent-event.vibe','AgentEventPayload')}
if __name__=='__main__':
    target=Path('sources.json')
    old=json.loads(target.read_text()) if target.exists() else {}
    out={}
    for repo,(path,symbol) in sources.items():
        name=repo.split('/')[1]
        sha=old.get(name,{}).get('commit','HEAD')
        file=Path('../upstream')/(name+'.tgz')
        if not file.exists():
            file.parent.mkdir(exist_ok=True)
            urllib.request.urlretrieve(f'https://codeload.github.com/{repo}/tar.gz/{sha}',file)
        with tarfile.open(file) as t:
            commit=t.pax_headers['comment']
            assert re.fullmatch('[a-f0-9]{40}',commit) and sha in ('HEAD',commit)
            content=t.extractfile(next(m for m in t if m.isfile() and m.name.split('/',1)[-1]==path)).read()
        s=content.decode()
        assert symbol in s
        row=dict(repo=repo,path=path,commit=commit,sha256=hashlib.sha256(content).hexdigest(),symbol=symbol)
        if name=='pumpdotfun-sdk':
            row['bps']=int(re.search(r'feeBasisPoints\) / (\d+)n',s)[1])
        if name=='eliza':
            row['streams']=re.findall(r'\| "(\w+)"',s.split('export type AgentVerboseLevel')[0])
        if name=='solana-trading-bot':
            row['authorities']=re.findall(r'deserialize\.(\w+)Option',s)
        if name=='freqtrade':
            row['trail']=sorted(set(re.findall(r'self\.(trailing_stop_positive\w*)',s)))
        out[name]=row
    if old and old!=out: raise ValueError('Source drift')
    target.write_text(json.dumps(out,indent=2)+'\n')
