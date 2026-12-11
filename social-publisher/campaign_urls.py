"""Shared outgoing campaign URLs; not proof of arrivals or swap execution."""
from datetime import date,datetime
from urllib.parse import urlencode
import re,json
from pathlib import Path

# Explicit route mapping using the approved query convention. TON retains its
# historical network identifier; USDT destination uses Ethereum, not TRON.
ASSETS={k:(k,k) for k in ('sol','tao','lyx','zec','xlm','dgb','kas','bdx','trx','dcr','ltc','arrr','algo','doge','near','cc','xmr')}
ASSETS.update(gram=('gram','ton'),usdc=('usdc','eth'),usdt=('usdt','eth'))
PLATFORMS=('facebook','instagram','linkedin','x','telegram')
SERIES=('daily-rates','why-swap','weekly-gainers')
BASE='https://www.coinoswap.com/'

def direct_campaign_url(platform,series,day,ticker=None):
    if isinstance(day,datetime): day=day.date()
    if isinstance(day,str): day=date.fromisoformat(day)
    if not isinstance(day,date) or platform not in PLATFORMS or series not in SERIES:
        raise ValueError('Invalid campaign identity')
    params={}
    content=series.replace('-','_')
    if series=='why-swap':
        key=ticker.lower()
        asset,network=ASSETS[key]
        params.update(to=asset,toNetwork=network,**{'from':'usdt','fromNetwork':'trx'},sell=500,amount=500,direction='direct')
        content=key
    params.update(utm_source=platform,utm_medium='social',utm_campaign=series.replace('-','_'),utm_content=f'{content}_{day:%Y%m%d}')
    return BASE+'?'+urlencode(params)

def tracker_config():
    try:
        cfg=json.loads(Path(__file__).with_name("link_tracker_config.json").read_text())
        if not isinstance(cfg,dict) or not isinstance(cfg.get("platforms"),list):return {}
        if not re.fullmatch(r"https://coinoswap-link-tracker\.[a-z0-9-]+\.workers\.dev",cfg.get("origin","")):return {}
        return cfg
    except (OSError,ValueError,TypeError):return {}

TRACKED_LINK_PATTERN=r"https://coinoswap-link-tracker\.[a-z0-9-]+\.workers\.dev/r/(?:facebook|instagram|linkedin|x|telegram)/(?:daily-rates|weekly-gainers|why-swap)/\d{4}-\d{2}-\d{2}(?:/[a-z0-9]{1,12})?"

def campaign_url(platform,series,day,ticker=None):
    direct=direct_campaign_url(platform,series,day,ticker)
    try:
        cfg=tracker_config()
        origin=cfg["origin"]
        if platform not in cfg["platforms"] or not re.fullmatch(r"https://coinoswap-link-tracker\.[a-z0-9-]+\.workers\.dev",origin):
            return direct
        if platform not in ("telegram","linkedin","x"):return direct
        if isinstance(day,datetime):day=day.date()
        if isinstance(day,str):day=date.fromisoformat(day)
        return f"{origin}/r/{platform}/{series}/{day.isoformat()}"+("/"+ticker.lower() if series=="why-swap" else "")
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return direct

def retag(text,platform,series,day,ticker=None):
    url=campaign_url(platform,series,day,ticker)
    return re.sub(r'https://(?:www\.)?coinoswap\.com/?(?:\?[^\s<>]*)?|'+TRACKED_LINK_PATTERN,lambda _:url,text)

def ticker_from_key(key):
    return {'TON':'GRAM'}.get(key.split('-',1)[1],key.split('-',1)[1])
