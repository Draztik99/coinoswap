"""Best-effort daily Google Trends RSS evidence. Search interest is not hashtag use."""
import argparse
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
import unicodedata
from html import unescape
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from campaign_hashtags import ASSET_TOPICS

BASE_URL = 'https://trends.google.com/trending/rss'
SOURCE = BASE_URL
ROOT = Path(__file__).resolve().parents[1] / 'docs' / 'hashtag-google-trends'
# CoinoSwap's established audience/partner markets, sampled independently once daily.
MARKETS = ('US', 'GB', 'CA', 'AU', 'ZA', 'IN', 'NG', 'KE', 'DE', 'FR', 'BR', 'SG')
MAX_BYTES = 2_000_000
MAX_ITEMS_PER_MARKET = 500  # safety ceiling, not a top-20 filter
MAX_MATCHES_PER_MARKET = 50
MAX_RECORD_BYTES = 500_000

ASSET_ALIASES = {
    'BTC': ('bitcoin', 'btc'), 'ETH': ('ethereum', 'ether', 'eth'),
    'XMR': ('monero', 'xmr'), 'SOL': ('solana', 'sol'), 'TAO': ('bittensor', 'tao'),
    'LYX': ('lukso', 'lyx'), 'ZEC': ('zcash', 'zec'), 'XLM': ('stellar lumens', 'stellar', 'xlm'),
    'GRAM': ('toncoin', 'ton blockchain', 'gram token'), 'DGB': ('digibyte', 'dgb'),
    'KAS': ('kaspa', 'kas'), 'BDX': ('beldex', 'bdx'), 'TRX': ('tron', 'trx'),
    'USDC': ('usd coin', 'usdc'), 'USDT': ('tether', 'usdt'), 'DCR': ('decred', 'dcr'),
    'LTC': ('litecoin', 'ltc'), 'ARRR': ('pirate chain', 'arrr'), 'ALGO': ('algorand', 'algo'),
    'DOGE': ('dogecoin', 'doge'), 'NEAR': ('near protocol', 'near'),
    'CC': ('canton network', 'canton coin'),
}
# Specific terminology, including the main languages of configured markets.
# Generic "market", "price", "coin", "wallet" alone are not crypto evidence.
CRYPTO_CONTEXT = re.compile(r'\b(?:crypto(?:currency|currencies|s)?|cryptomonnaies?|kryptow[aä]hrungen?|krypto|criptomoedas?|criptomonedas?|blockchains?|defi|web\s?3|digital assets?|actifs num[eé]riques|ativos digitais|activos digitales|altcoins?|stablecoins?|bitcoin|ethereum|monero|solana|litecoin|dogecoin|tokeni[sz]ation)\b|क्रिप्टो|बिटकॉइन|एथेरियम|加密货币|加密貨幣|比特币|比特幣', re.I)
PRICE_CONTEXT = re.compile(r'\b(?:prices?|quotes?|kurs[e]?|preis[e]?|cours|cotations?|prix|pre[cç]os?|cota[cç][aã]o|precios?|cotizaci[oó]n|valor)\b|कीमत|भाव|价格|價格', re.I)
MARKET_CONTEXT = re.compile(r'\b(?:market|markets|mercado|march[eé]|markt)\b',re.I)
NEWS_CONTEXT = re.compile(r'\b(?:news|updates?|today|latest|nachrichten|aktuell|actualit[eé]s|not[ií]cias|noticias|hoy|heute|hoje|aujourd.hui)\b',re.I)
TECH_TERMS = {
    'Crypto': r'\bcrypto(?:currency)?\b',
    'CryptoMarket': r'\b(?:crypto(?:currency)? market|crypto prices|cryptocurrency prices)\b',
    'MarketUpdate': r'\bcrypto(?:currency)? market update\b',
    'CryptoPrices': r'\b(?:crypto(?:currency)? prices|bitcoin price|ethereum price)\b',
    'DigitalMoney': r'\b(?:digital money|digital currency)\b',
    'SmartContracts': r'\bsmart contracts?\b', 'Web3': r'\bweb\s?3\b',
    'Privacy': r'\b(?:privacy coins?|crypto privacy)\b',
    'DigitalCash': r'\bdigital cash\b', 'DecentralizedAI': r'\b(?:decentralized|decentralised) ai\b',
    'AI': r'\b(?:crypto ai|blockchain ai)\b', 'CrossBorderPayments': r'\bcross[- ]border payments?\b',
    'CryptoPayments': r'\bcrypto payments?\b', 'ProofOfWork': r'\bproof[- ]of[- ]work\b',
    'ProofOfStake': r'\bproof[- ]of[- ]stake\b', 'Stablecoins': r'\bstablecoins?\b',
    'OnChainGovernance': r'\bon[- ]chain governance\b', 'BlockDAG': r'\bblockdag\b',
    'OnChainFinance': r'\bon[- ]chain finance\b', 'Tokenization': r'\btokeni[sz]ation\b',
}
ASSET_PRIMARY_TAG = {ticker: tags[0] for ticker, tags in ASSET_TOPICS.items()}
AMBIGUOUS_ALIASES = {'stellar', 'tron', 'ether', 'tether'}
# Only these unambiguous tickers may use price context without a crypto keyword.
PRICE_TICKERS = {'BTC','ETH','XMR'}
COVERED_ASSETS = {'BTC','ETH','XMR'}
LOCAL_ASSET_NAMES = {'BTC': ('बिटकॉइन','比特币','比特幣'), 'ETH': ('एथेरियम','以太坊'), 'XMR': ('门罗币','門羅幣')}

def _has_term(text, term):
    return re.search(r'(?<!\w)' + re.escape(term) + r'(?!\w)', text, re.I) is not None

def classify_query(title):
    """Use query text only, never unrelated article headlines or generic prices."""
    text = unicodedata.normalize('NFKC', unescape(re.sub(r'<[^>]*>', ' ', str(title or ''))))
    if not text or len(text) > 500:
        return (), ()
    crypto = bool(CRYPTO_CONTEXT.search(text))
    price = bool(PRICE_CONTEXT.search(text))
    assets = []
    for ticker, aliases in ASSET_ALIASES.items():
        found = any(name in text for name in LOCAL_ASSET_NAMES.get(ticker, ()))
        for alias in aliases:
            if not _has_term(text, alias):
                continue
            if alias.casefold() == ticker.casefold() or len(alias) <= 4 or alias == 'near':
                if crypto or (ticker in PRICE_TICKERS and price) or _has_term(text, '$'+alias):
                    found = True
            elif alias.casefold() not in AMBIGUOUS_ALIASES or crypto:
                found = True
        if found:
            assets.append(ticker)
    topics = [tag for tag, pattern in TECH_TERMS.items() if re.search(pattern, text, re.I)]
    if not assets and not crypto:
        return (), ()
    # Broad crypto-only suggestions: no automatic competing asset hashtags.
    # Explicit crypto vocabulary or a covered asset supplies general interest;
    # price/news tags require the corresponding query wording.
    broad = crypto and not assets or bool(COVERED_ASSETS.intersection(assets))
    if broad:
        topics.extend(('Crypto','CryptoMarket'))
        if price:
            topics.append('CryptoPrices')
        if MARKET_CONTEXT.search(text) and NEWS_CONTEXT.search(text):
            topics.append('MarketUpdate')
    for ticker in assets:
        primary = ASSET_PRIMARY_TAG.get(ticker)
        if primary:
            topics.append(primary)
    return tuple(sorted(set(assets))), tuple(sorted(set(topics)))

def _local_name(tag):
    return tag.rsplit('}', 1)[-1].split(':')[-1]

def scan_feed(payload, geo):
    if geo not in MARKETS or not isinstance(payload, bytes) or len(payload) > MAX_BYTES:
        raise ValueError('Invalid or oversized RSS feed')
    if b'<!DOCTYPE' in payload.upper() or b'<!ENTITY' in payload.upper():
        raise ValueError('RSS declarations are not accepted')
    root = ET.fromstring(payload)
    if _local_name(root.tag).casefold() != 'rss':
        raise ValueError('Unexpected Google Trends feed format')
    items = [node for node in root.iter() if _local_name(node.tag) == 'item']
    if not items:
        raise ValueError('Empty RSS feed: coverage cannot be established')
    results, seen = [], set()
    matched = rejected = duplicates = 0
    for source_rank, item in enumerate(items[:MAX_ITEMS_PER_MARKET], start=1):
        fields = {_local_name(child.tag): (child.text or '').strip() for child in item}
        title = unescape(fields.get('title', '')).strip()
        identity = unicodedata.normalize('NFKC',title).casefold()
        if identity in seen:
            duplicates += 1
            continue
        seen.add(identity)
        assets, topics = classify_query(title)
        if not assets and not topics:
            rejected += 1
            continue
        matched += 1
        if len(results) >= MAX_MATCHES_PER_MARKET:
            continue
        traffic = fields.get('approx_traffic', '')
        if not re.fullmatch(r'\d+(?:\.\d+)?[KMB+]*', traffic, re.I):
            traffic = ''
        results.append({
            'query': title[:240], 'approx_searches': traffic,
            'published_at': fields.get('pubDate', '')[:80], 'query_rank': source_rank,
            'asset_matches': list(assets), 'topic_tags': list(topics),
        })
    examined = min(len(items), MAX_ITEMS_PER_MARKET)
    return results, dict(feed_entries=len(items), examined=examined, matched=matched,
                         rejected=rejected, duplicates=duplicates,
                         scan_truncated=examined<len(items), matches_truncated=matched>len(results))

def parse_feed(payload, geo):
    return scan_feed(payload, geo)[0]

def feed_url(geo):
    if geo not in MARKETS:
        raise ValueError('Unsupported Google Trends market')
    return BASE_URL + '?' + urlencode({'geo': geo})

def collect_market(geo, opener=urlopen):
    url = feed_url(geo)
    try:
        req = Request(url, headers={'User-Agent': 'CoinoSwap public trend evidence/1.0', 'Accept': 'application/rss+xml, application/xml'})
        with opener(req, timeout=12) as response:
            final = urlsplit(response.geturl())
            if final.scheme != 'https' or final.hostname != 'trends.google.com':
                raise ValueError('Unexpected Google Trends redirect')
            payload = response.read(MAX_BYTES + 1)
        queries, coverage = scan_feed(payload, geo)
        return {'status': 'ok', 'feed': url, 'crypto_related': queries, 'coverage': coverage}
    except (OSError, ValueError, TypeError, ET.ParseError):
        # Per-market failure is retained as a status only; it does not fail publishing.
        return {'status': 'unavailable', 'feed': url, 'crypto_related': [], 'coverage': None}

def snapshot(markets, day):
    valid_day = datetime.strptime(day, '%Y-%m-%d').date().isoformat()
    if not isinstance(markets, dict) or not markets:
        raise ValueError('No Google Trends markets supplied')
    clean = {geo: result for geo, result in markets.items() if geo in MARKETS and isinstance(result, dict)
             and result.get('status') in ('ok', 'unavailable') and result.get('feed') == feed_url(geo)
             and isinstance(result.get('crypto_related'), list)}
    if not clean or not any(result['status'] == 'ok' for result in clean.values()):
        raise ValueError('No Google Trends RSS market succeeded')
    return {'schema': 1, 'source': SOURCE, 'observed_on': valid_day, 'markets': clean}

def main():
    parser = argparse.ArgumentParser(description='Collect Google Trends public RSS evidence')
    parser.add_argument('--sample', action='store_true', help='Store one immutable two-hour observation')
    parser.add_argument('--probe', action='store_true', help='Read feeds and report coverage without writing evidence')
    args = parser.parse_args()
    now = datetime.now(ZoneInfo('Africa/Johannesburg'))
    day = now.date().isoformat()
    slot = f'{now.hour//2*2:02d}'
    path = ROOT / 'intraday' / day / (slot+'.json') if args.sample else ROOT / (day + '.json')
    if path.exists() and not args.probe:
        print('Google Trends evidence already recorded for '+str(path.relative_to(ROOT)))
        return
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(zip(MARKETS,pool.map(collect_market,MARKETS)))
    try:
        record = snapshot(results, day)
        if args.sample:
            record.update(slot_sast=slot, collected_at_sast=now.isoformat(timespec='seconds'))
        encoded = json.dumps(record, indent=2, ensure_ascii=False) + '\n'
        if len(encoded.encode('utf-8')) > MAX_RECORD_BYTES:
            raise ValueError('Google Trends evidence exceeds size limit')
    except (ValueError, TypeError):
        print('Google Trends RSS unavailable; no snapshot written, no retry or paid API use.')
        if args.probe:
            raise SystemExit(1)
        return
    if not args.probe:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('x', encoding='utf-8') as out:
            out.write(encoded)
    available = sum(result['status'] == 'ok' for result in results.values())
    matched = sum(len(result['crypto_related']) for result in results.values())
    for geo,result in results.items():
        coverage = result.get('coverage')
        if coverage:
            print(f"{geo}: examined {coverage['examined']}/{coverage['feed_entries']} queries; "
                  f"{coverage['matched']} crypto matches, {coverage['rejected']} rejected, "
                  f"{coverage['duplicates']} duplicates; stored {len(result['crypto_related'])}")
        else:
            print(f'{geo}: feed unavailable or empty')
    scanned = sum((result.get('coverage') or {}).get('examined',0) for result in results.values())
    label = 'Probe (no write)' if args.probe else 'Recorded'
    print(f'{label} Google Trends search evidence for {available}/{len(MARKETS)} markets ({scanned} examined, {matched} retained crypto queries); not social hashtag popularity.')
    broad = {'Crypto','CryptoPrices','MarketUpdate'}
    suggestions = sorted({tag for result in results.values() for item in result['crypto_related']
                          for tag in item['topic_tags'] if tag in broad})
    print('Broad search-interest suggestions: '+(', '.join('#'+tag for tag in suggestions) or 'none'))

if __name__ == '__main__':
    main()
