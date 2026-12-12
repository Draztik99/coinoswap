"""Evidence-gated campaign hashtags. No network calls in the publishing path."""
from datetime import date, datetime
import json
import re
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit

EVIDENCE_DIR = Path(__file__).resolve().parents[1] / 'docs' / 'hashtag-evidence'
PLATFORMS = {'facebook', 'instagram', 'telegram', 'linkedin'}
HOSTS = {'linkedin': {'linkedin.com','www.linkedin.com','fr.linkedin.com','it.linkedin.com'},
         'facebook': {'facebook.com','www.facebook.com','m.facebook.com'},
         'instagram': {'instagram.com','www.instagram.com'},
         'telegram': {'t.me','telegram.me'}}
ASSET_TOPICS = {
    'BTC': ('Bitcoin','DigitalMoney','CryptoMarket'), 'ETH': ('Ethereum','SmartContracts','Web3'),
    'XMR': ('Monero','Privacy','DigitalCash'),
    'SOL': ('Solana','SmartContracts','Web3'), 'TAO': ('Bittensor','DecentralizedAI','AI'),
    'LYX': ('LUKSO','DigitalIdentity','Web3'), 'ZEC': ('Zcash','Privacy','DigitalCash'),
    'XLM': ('Stellar','CrossBorderPayments','CryptoPayments'), 'GRAM': ('TONBlockchain','SmartContracts','Web3'),
    'DGB': ('DigiByte','ProofOfWork','CryptoPayments'), 'KAS': ('Kaspa','BlockDAG','ProofOfWork'),
    'BDX': ('Beldex','Privacy','Blockchain'), 'TRX': ('TRON','CryptoPayments','Blockchain'),
    'USDC': ('Stablecoins','CryptoPayments','DigitalMoney'), 'USDT': ('Tether','Stablecoins','CryptoPayments'),
    'DCR': ('Decred','OnChainGovernance','Blockchain'), 'LTC': ('Litecoin','ProofOfWork','CryptoPayments'),
    'ARRR': ('PirateChain','Privacy','DigitalCash'), 'ALGO': ('Algorand','ProofOfStake','SmartContracts'),
    'DOGE': ('Dogecoin','CryptoPayments','DigitalCash'), 'NEAR': ('NEARProtocol','SmartContracts','Web3'),
    'CC': ('CantonNetwork','OnChainFinance','Tokenization'),
}

# Contextual project/technology terms are not verified trends. The four-tag
# policy uses relevant terms; verified external signals may rank an optional fifth.
# The same ticker can be ambiguous, so samples must explicitly concern its asset.
GENERAL_TOPICS = ('Crypto','CryptoMarket','CryptoPrices','MarketUpdate','Cryptocurrency','DigitalAssets','CryptoSwap')
WEEKLY_TOPICS = ('CryptoGainers','CryptoMarket','CryptoPrices','MarketUpdate')
BROAD_START = date(2026,12,13)
HASHTAG_POLICY_START = date(2026,12,13)
BROAD_BASE = ('CryptoMarket','Cryptocurrency','DigitalAssets','CryptoSwap')
BROAD_CANDIDATES = ('Crypto','CryptoPrices','MarketUpdate')
BROAD_OFFSETS = {'facebook':0,'instagram':1,'telegram':2,'linkedin':3}
TAG = re.compile(r'[A-Za-z0-9_]{1,30}')

def as_day(day):
    if isinstance(day, datetime):
        return day.date()
    if isinstance(day, date):
        return day
    if isinstance(day, str):
        return date.fromisoformat(day)
    return None

def normalized(raw):
    return str(raw or '').lstrip('$#')

def direct_post(platform, value):
    try:
        u = urlsplit(value)
        if u.scheme != 'https' or u.hostname not in HOSTS[platform] or u.username or u.password:
            return False
        if platform == 'telegram':
            return bool(re.fullmatch(r'/(?:s/)?[A-Za-z0-9_]+/[0-9]+/?',u.path))
        if platform == 'linkedin':
            return bool(re.fullmatch(r'/feed/update/urn:li:(?:activity|ugcPost|share):[0-9]+/?',u.path) or re.fullmatch(r'/posts/[^/]+/?',u.path))
        if platform == 'instagram':
            return bool(re.fullmatch(r'/(?:p|reel)/[A-Za-z0-9_-]+/?',u.path))
        return bool(re.search(r'/posts/|/videos/|/reel/|/share/|/permalink/',u.path) or
                    (u.path in ('/permalink.php','/story.php','/photo.php') and u.query))
    except (ValueError, TypeError, KeyError):
        return False

def load_evidence(day, directory=None):
    """Select newest immutable effective-date snapshot, never future or stale."""
    day = as_day(day)
    if day is None:
        return []
    root = Path(directory) if directory is not None else EVIDENCE_DIR
    try:
        paths = sorted(root.glob('????-??-??.json'), reverse=True)
    except OSError:
        return []
    for path in paths:
        try:
            effective = date.fromisoformat(path.stem)
            if effective > day:
                continue
            if (day-effective).days > 14:
                return []
            if path.is_symlink() or path.stat().st_size > 1_000_000:
                return []
            snapshot = json.loads(path.read_text(encoding='utf-8'))
            observed = as_day(snapshot['observed_on'])
            if snapshot['schema'] != 1 or snapshot['effective_from'] != path.stem or not observed or observed >= effective:
                return []
            if (day-observed).days > 14 or not isinstance(snapshot['records'],list):
                return []
            records = []
            for row in snapshot['records']:
                if not isinstance(row, dict):
                    continue
                clean = dict(row)
                for key in ('posts','performance'):
                    clean[key] = []
                    for item in row.get(key, []):
                        try:
                            if as_day(item['published_on']) <= observed:
                                clean[key].append(item)
                        except (TypeError,ValueError,KeyError):
                            continue
                records.append(clean)
            return records
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            # Do not silently reuse older data after an invalid current snapshot.
            return []
    return []

def own_performance(row, platform, day):
    """Small tie-break using comparable same-series, 24h post-level outcomes.
    This is association, never a causal claim about a hashtag."""
    groups = {'with': [], 'without': []}
    seen = set()
    for p in row.get('performance', []):
        try:
            group = p['group']
            url = p['url']
            exposure, interactions = p['exposure'], p['interactions']
            action = p.get('interaction_metric', 'interactions')
            age = p['age_hours']
            posted = as_day(p['published_on'])
            if (group not in groups or url in seen or not direct_post(platform,url)
                or p['campaign'] != row['campaign'] or p['metric'] not in ('views','reach')
                or action not in ('interactions', 'likes', 'reactions')
                or type(exposure) is not int or type(interactions) is not int
                or exposure <= 0 or interactions < 0 or not 20 <= age <= 28
                or not posted or not 0 <= (day-posted).days <= 30
                or not isinstance(p['source'],str) or not p['source'].startswith('https://github.com/Draztik99/coinoswap/')):
                continue
            groups[group].append(((p['metric'], action), interactions/exposure))
            seen.add(url)
        except (KeyError, TypeError, ValueError):
            continue
    if min(map(len,groups.values())) < 3:
        return None
    if len({metric for group in groups.values() for metric,_ in group}) != 1:
        return None
    a,b = (median(v for _,v in groups[g]) for g in ('with','without'))
    return min(1.0,max(0.0,0.5+(a-b)/(2*max(a,b,0.0001))))

def evidence_score(row, platform, campaign, ticker, tag, day):
    """Rank observed relevant usage, not total platform search volume."""
    if (row.get('platform'),row.get('campaign'),row.get('asset'),str(row.get('tag','')).lower()) != (platform,campaign,ticker,tag.lower()):
        return None
    if row.get('method') not in ('native_search_sample','public_post_sample'):
        return None
    samples, accounts, recent, all_posts, good = set(),set(),0,0,0
    for p in row.get('posts',[]):
        try:
            posted = as_day(p['published_on'])
            url, account = p['url'],p['account']
            age = (day-posted).days
            if not 0 <= age <= 30 or not direct_post(platform,url) or not isinstance(account,str) or not account.strip() or url in samples:
                continue
            # Require explicit review of both relevance and spam. Unknown is not evidence.
            if type(p.get('relevant')) is not bool or type(p.get('spam')) is not bool:
                continue
            samples.add(url)
            all_posts += 1
            if p['relevant'] and not p['spam']:
                accounts.add(account.strip().casefold())
                good += 1
                recent += age <= 7
        except (KeyError, TypeError, ValueError):
            continue
    # A minimum independent sample and recent activity are mandatory.
    if len(accounts)<3 or recent<2 or all_posts<3 or good/all_posts<0.8:
        return None
    popularity=min(1,len(accounts)/10)
    momentum=min(1,recent/5)
    quality=good/all_posts
    perf=own_performance(row,platform,day)
    weighted=35*popularity+30*momentum+20*quality
    return weighted/85 if perf is None else (weighted+15*perf)/100

# CoinGecko category search trends are a market-interest tie-break only.
# An exact category mapping cannot authorize an otherwise unverified social tag.
MARKET_DIR = EVIDENCE_DIR.parent / 'hashtag-market'
TRENDS_DIR = EVIDENCE_DIR.parent / 'hashtag-google-trends'
CATEGORY_TAGS = {
    'artificial intelligence (ai)': {'AI','DecentralizedAI'},
    'artificial intelligence': {'AI','DecentralizedAI'},
    'ai': {'AI','DecentralizedAI'},
    'smart contract platform': {'SmartContracts'},
    'proof of work (pow)': {'ProofOfWork'},
    'proof of stake (pos)': {'ProofOfStake'},
    'privacy coins': {'Privacy'},
    'stablecoins': {'Stablecoins'},
    'real world assets (rwa)': {'Tokenization'},
    'payment solutions': {'CryptoPayments'},
}

def market_signal(day, directory=None):
    day = as_day(day)
    if not day:
        return set()
    root = Path(directory) if directory is not None else MARKET_DIR
    for path in sorted(root.glob('????-??-??.json'), reverse=True):
        try:
            observed = date.fromisoformat(path.stem)
            if observed >= day:
                continue
            if (day-observed).days > 2 or path.is_symlink() or path.stat().st_size > 100000:
                return set()
            obj = json.loads(path.read_text(encoding='utf-8'))
            if obj['source'] != 'https://api.coingecko.com/api/v3/search/trending' or obj['observed_on'] != path.stem:
                return set()
            tags = {tag for category in obj['categories'] if isinstance(category,str)
                    for tag in CATEGORY_TAGS.get(category.casefold(),set())}
            # A trending asset actually covered by Daily Prices supports a broad
            # crypto-interest suggestion, not an assertion of price/hashtag volume.
            covered = {'bitcoin':'BTC','ethereum':'ETH','monero':'XMR'}
            if any(isinstance(item,dict) and covered.get(item.get('id')) == item.get('symbol')
                   and item.get('id') in covered for item in obj.get('coins',[])):
                tags.add('Crypto')
            return tags
        except (OSError,ValueError,TypeError,KeyError):
            return set()
    return set()

def google_trends_signal(day, directory=None):
    """Combine prior-day immutable RSS samples; deduplicate by market/query.
    The strongest observed rank per tag/market is retained, not added across polls.
    RSS rank and breadth are search-interest proxies, never social usage.
    """
    day = as_day(day)
    if not day:
        return {}
    root = Path(directory) if directory is not None else TRENDS_DIR
    from datetime import timedelta
    for age in (1,2):
        observed = (day-timedelta(days=age)).isoformat()
        paths = [root/(observed+'.json')]
        paths += [root/'intraday'/observed/(f'{hour:02d}.json') for hour in range(0,24,2)]
        successful, hits = set(), {}
        for path in paths:
            if not path.exists():
                continue
            try:
                if path.is_symlink() or path.stat().st_size > 500000:
                    continue
                obj = json.loads(path.read_text(encoding='utf-8'))
                if obj.get('schema') != 1 or obj.get('observed_on') != observed or obj.get('source') != 'https://trends.google.com/trending/rss':
                    continue
                if path.parent.name == observed:
                    stamp = datetime.fromisoformat(obj['collected_at_sast'])
                    if stamp.utcoffset() != timedelta(hours=2) or stamp.date().isoformat()!=observed or obj.get('slot_sast')!=path.stem or stamp.hour//2*2!=int(path.stem):
                        continue
                for geo, market in obj.get('markets', {}).items():
                    if not isinstance(market, dict) or market.get('status')!='ok':
                        continue
                    coverage=market.get('coverage')
                    limit=20 if coverage is None else coverage.get('examined')
                    if type(limit) is not int or not 1<=limit<=500:
                        continue
                    successful.add(geo)
                    for item in market.get('crypto_related', []):
                        if not isinstance(item,dict):
                            continue
                        rank=item.get('query_rank')
                        if type(rank) is not int or not 1<=rank<=limit:
                            continue
                        score=(limit+1-rank)/limit
                        for tag in item.get('topic_tags',[]):
                            if isinstance(tag,str) and TAG.fullmatch(tag):
                                per_market=hits.setdefault(tag,{})
                                per_market[geo]=max(per_market.get(geo,0),score)
            except (OSError,ValueError,TypeError,KeyError,AttributeError):
                continue
        if successful:
            return {tag: .5*(sum(values.values())/len(values))+.5*(len(values)/len(successful))
                    for tag,values in hits.items()}
    return {}

def broad_hashtag_decision(platform, day, rows, market, google_trends):
    """One optional broad tag; distinguish public usage, owned association,
    search-interest suggestions and controlled contextual tests. No network.
    One in four days is a baseline; one in four is a rotating trial.
    """
    offset = (day-BROAD_START).days + BROAD_OFFSETS[platform]
    phase = offset % 4
    if phase == 0:
        return None, 'baseline'
    candidates = []
    for tag in BROAD_CANDIDATES:
        matching = [r for r in rows if isinstance(r,dict) and
                    (r.get('platform'),r.get('campaign'),r.get('asset'),str(r.get('tag','')).casefold())
                    == (platform,'daily-rates','',tag.casefold())]
        public = [v for r in matching
                  if (v:=evidence_score(dict(r,performance=[]),platform,'daily-rates','',tag,day)) is not None]
        # Only explicitly broad-owned measurements produced by the new refresh
        # may contribute to experiments. Older mixed-scope records are excluded.
        performance = [v for r in matching if r.get('method')=='owned_broad_performance'
                       if (v:=own_performance(r,platform,day)) is not None]
        owned = max(performance) if performance else None
        search = google_trends.get(tag,0) if isinstance(google_trends,dict) else float(tag in google_trends)
        if type(search) not in (int,float) or not 0<=search<=1:
            search=0
        coin = tag in market
        # Missing sources contribute no evidence, not measured zeros.
        score = .35*(owned if owned is not None else 0)+.30*(max(public) if public else 0)+.20*search+.15*coin
        sources = []
        if public: sources.append('reviewed_social_usage')
        if owned is not None and owned>.5: sources.append('owned_engagement_association')
        if search: sources.append('google_search_interest')
        if coin: sources.append('coingecko_market_interest')
        if owned is not None and owned<.5:
            continue  # avoid promoting historically weaker observed combinations
        candidates.append((tag,score,sources,owned))
    if not candidates:
        return None,'baseline'
    if phase==1:
        # Rotate only within this predefined relevant pool; prioritize untested
        # tags. Each experiment changes one optional tag, not an entire set.
        ordered=sorted(candidates,key=lambda x:(x[3] is not None,BROAD_CANDIDATES.index(x[0])))
        untested=[x for x in ordered if x[3] is None] or ordered
        tag,_,sources,_=untested[(offset//4)%len(untested)]
        return tag,'contextual_trial'+('+'+'+'.join(sources) if sources else '')
    supported=[x for x in candidates if x[2]]
    if not supported:
        return None,'baseline'
    tag,_,sources,_=max(supported,key=lambda x:(x[1],-BROAD_CANDIDATES.index(x[0])))
    return tag,'+'.join(sources)

def campaign_hashtags(series, *, ticker=None, ranked_assets=(), platform='facebook', day=None, evidence=None, market=None, google_trends=None):
    ticker = str(ticker or '').upper()
    if series == 'weekly-gainers':
        # Only actual ranked assets may mix. No padding with unrelated tags.
        tags = list(ranked_assets)
        if not any(TAG.fullmatch(normalized(t)) for t in tags):
            tags = ['CryptoMarket']
        candidates = ()
    elif series == 'why-swap' or (series == 'daily-rates' and ticker in ASSET_TOPICS):
        if ticker not in ASSET_TOPICS:
            raise ValueError('Unknown featured asset')
        tags = [ticker]
        candidates = (*ASSET_TOPICS[ticker], 'Crypto')
    elif series == 'daily-rates':
        ticker = ''
        tags = ['CryptoMarket']
        candidates = GENERAL_TOPICS
    else:
        raise ValueError('Unknown campaign')
    if platform == 'x':
        return '#CoinoSwap'
    when = as_day(day)
    if platform in PLATFORMS and when is not None:
        rows = load_evidence(when) if evidence is None else evidence
        market = market_signal(when) if market is None else market
        google_trends = google_trends_signal(when) if google_trends is None else google_trends
        if series == 'daily-rates' and not ticker and when >= BROAD_START:
            tag, _ = broad_hashtag_decision(platform,when,rows,market,google_trends)
            return ' '.join('#'+t for t in (*BROAD_BASE, *((tag,) if tag else ())))
        scores = []
        for tag in candidates:
            values = [v for row in rows if isinstance(row,dict)
                      if (v:=evidence_score(row,platform,series,ticker,tag,when)) is not None]
            if values:
                # Social evidence stays dominant (90%); search interest from
                # CoinGecko and Google Trends contributes 5% each. Neither is
                # counted as native or observed hashtag usage.
                trend_weight = (google_trends.get(tag, 0) if isinstance(google_trends, dict)
                                else (1.0 if tag in google_trends else 0.0))
                if type(trend_weight) not in (int, float) or not 0 <= trend_weight <= 1:
                    trend_weight = 0.0
                scores.append((0.90*max(values)+0.05*(tag in market)+0.05*trend_weight,tag))
        tags.extend(tag for _,tag in sorted(scores,key=lambda x:(-x[0],x[1].casefold())))
    if when is not None and when >= HASHTAG_POLICY_START and platform in PLATFORMS:
        if ticker and series in ('why-swap','daily-rates'):
            # Contextual project and technology tags, not assertions of popularity.
            # Keep four relevant tags even without third-party trend evidence.
            tags.extend(ASSET_TOPICS[ticker])
        elif series == 'weekly-gainers':
            # Only actual ranked assets. Never pad with unrelated coins.
            pass
    chosen = []
    for raw in tags:
        tag = normalized(raw)
        if TAG.fullmatch(tag) and tag.lower() not in {t.lower() for t in chosen}:
            chosen.append(tag)
        if len(chosen)==5:
            break
    return ' '.join('#'+tag for tag in chosen)

def apply_hashtags(text, series, *, ticker=None, ranked_assets=(), platform='facebook', day=None, evidence=None):
    # Preserve URL fragments and cashtags; replace standalone hashtags.
    text = re.sub(r'(?<!\S)#[A-Za-z0-9_]+\b', '', text)
    text = '\n'.join(line.rstrip() for line in text.splitlines())
    text = re.sub(r'\n{3,}', '\n\n', text).strip()
    tags = campaign_hashtags(series,ticker=ticker,ranked_assets=ranked_assets,platform=platform,day=day,evidence=evidence)
    return text + ('\n\n'+tags if tags else '')
