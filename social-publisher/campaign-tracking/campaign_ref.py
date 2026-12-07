"""Deterministic identifiers. No activation until the website counter is verified."""
from datetime import date,datetime
from urllib.parse import urlsplit,urlunsplit,parse_qsl,urlencode
PLATFORMS={'facebook':'fb','telegram':'tg','linkedin':'li','x':'x'}
CAMPAIGNS={'daily_rates':'dr','why_swap':'ws','weekly_gainers':'wg'}
def campaign_ref(platform,campaign,day):
    if isinstance(day,datetime): raise ValueError('pass explicit SAST calendar date')
    if isinstance(day,str): day=date.fromisoformat(day)
    if not isinstance(day,date) or day.year<2000 or day.year>2099: raise ValueError('invalid day')
    return f'cs-{PLATFORMS[platform]}-{CAMPAIGNS[campaign.replace("-","_")]}-{day:%Y%m%d}'
def link(platform,campaign,day,url='https://www.coinoswap.com/'):
    p=urlsplit(url)
    if p.scheme!='https' or p.netloc not in ('www.coinoswap.com','coinoswap.com') or p.path not in ('','/'):
        raise ValueError('only CoinoSwap landing links')
    query=parse_qsl(p.query,keep_blank_values=True)
    if any(k.lower()=='ref' for k,_ in query): raise ValueError('existing referral parameter')
    query.append(('ref',campaign_ref(platform,campaign,day)))
    return urlunsplit((p.scheme,p.netloc,p.path or '/',urlencode(query),p.fragment))
