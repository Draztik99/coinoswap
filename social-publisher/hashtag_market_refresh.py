"""One best-effort, free public CoinGecko request per SAST day. No publishing."""
import json
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

URL = 'https://api.coingecko.com/api/v3/search/trending'
ROOT = Path(__file__).resolve().parents[1] / 'docs' / 'hashtag-market'

def snapshot(payload, day):
    if not isinstance(payload, dict) or not isinstance(payload.get('categories'), list) or not isinstance(payload.get('coins'), list):
        raise ValueError('Unexpected CoinGecko response')
    categories = [c['name'] for c in payload['categories'] if isinstance(c,dict) and isinstance(c.get('name'),str)]
    coins = [{k: c['item'][k] for k in ('id','name','symbol')}
             for c in payload['coins'] if isinstance(c,dict) and isinstance(c.get('item'),dict)
             and all(isinstance(c['item'].get(k),str) for k in ('id','name','symbol'))]
    if not categories and not coins:
        raise ValueError('Empty CoinGecko trend snapshot')
    return dict(schema=1, source=URL, observed_on=day, categories=categories, coins=coins)

def main():
    day = datetime.now(ZoneInfo('Africa/Johannesburg')).date().isoformat()
    path = ROOT / (day+'.json')
    if path.exists():
        print('Daily market evidence already recorded.')
        return
    try:
        with urlopen(Request(URL, headers={'User-Agent':'CoinoSwap trend research/1.0','Accept':'application/json'}), timeout=12) as res:
            if res.geturl() != URL:
                raise ValueError('Unexpected redirect')
            raw = res.read(500001)
        if len(raw)>500000:
            raise ValueError('Oversized response')
        record = snapshot(json.loads(raw),day)
    except (OSError,ValueError,TypeError,KeyError) as exc:
        print('CoinGecko public data unavailable; no snapshot written, no retry or paid API use.')
        return
    ROOT.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf-8') as out:
        json.dump(record,out,indent=2,ensure_ascii=False)
        out.write('\n')
    print('Recorded CoinGecko market interest; not social hashtag rankings.')

if __name__ == '__main__':
    main()
