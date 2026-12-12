"""Best-effort daily Google Trends RSS evidence. Search interest is not hashtag use."""
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime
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
MAX_BYTES = 300_000
MAX_ITEMS_PER_MARKET = 20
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
CRYPTO_CONTEXT = re.compile(r'\b(?:crypto(?:currency)?|blockchain|coin|token|wallet|defi|web3|digital asset|altcoin|trading|trader|price|market|swap|airdrop|bitcoin|ethereum|monero|solana|litecoin|dogecoin|tether|stablecoin)\b', re.I)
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
AMBIGUOUS_ALIASES = {'stellar', 'tron'}

def _has_term(text, term):
    return re.search(r'(?<![A-Za-z0-9])' + re.escape(term) + r'(?![A-Za-z0-9])', text, re.I) is not None

def classify_query(title):
    """Return only defensibly crypto-related tracked assets and topic terms."""
    text = unescape(re.sub(r'<[^>]*>', ' ', str(title or '')))
    if not text or len(text) > 500:
        return (), ()
    assets = []
    for ticker, aliases in ASSET_ALIASES.items():
        found_full_name = any(_has_term(text, alias) and
                              (alias.casefold() not in AMBIGUOUS_ALIASES or CRYPTO_CONTEXT.search(text))
                              for alias in aliases if len(alias) > 4)
        found_ticker = any(_has_term(text, alias) for alias in aliases if len(alias) <= 4)
        if found_full_name or (found_ticker and CRYPTO_CONTEXT.search(text)):
            assets.append(ticker)
    topics = [tag for tag, pattern in TECH_TERMS.items() if re.search(pattern, text, re.I)]
    if not assets and not (topics and CRYPTO_CONTEXT.search(text)):
        return (), ()
    for ticker in assets:
        primary = ASSET_PRIMARY_TAG.get(ticker)
        if primary and primary not in topics:
            topics.append(primary)
    if CRYPTO_CONTEXT.search(text) and 'CryptoMarket' not in topics:
        topics.append('CryptoMarket')
    return tuple(sorted(set(assets))), tuple(sorted(set(topics)))

def _local_name(tag):
    return tag.rsplit('}', 1)[-1].split(':')[-1]

def parse_feed(payload, geo):
    if geo not in MARKETS or not isinstance(payload, bytes) or len(payload) > MAX_BYTES:
        raise ValueError('Invalid or oversized RSS feed')
    if b'<!DOCTYPE' in payload.upper() or b'<!ENTITY' in payload.upper():
        raise ValueError('RSS declarations are not accepted')
    root = ET.fromstring(payload)
    if _local_name(root.tag).casefold() != 'rss':
        raise ValueError('Unexpected Google Trends feed format')
    results = []
    for source_rank, item in enumerate((node for node in root.iter() if _local_name(node.tag) == 'item'), start=1):
        if source_rank > MAX_ITEMS_PER_MARKET:
            break
        fields = {_local_name(child.tag): (child.text or '').strip() for child in item}
        title = unescape(fields.get('title', '')).strip()
        assets, topics = classify_query(title)
        if not assets and not topics:
            continue
        traffic = fields.get('approx_traffic', '')
        if not re.fullmatch(r'\d+(?:\.\d+)?[KMB+]*', traffic, re.I):
            traffic = ''
        results.append({
            'query': title[:240],
            'approx_searches': traffic,
            'published_at': fields.get('pubDate', '')[:80],
            'query_rank': source_rank,
            'asset_matches': list(assets),
            'topic_tags': list(topics),
        })
        if len(results) >= MAX_ITEMS_PER_MARKET:
            break
    return results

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
        queries = parse_feed(payload, geo)
        return {'status': 'ok', 'feed': url, 'crypto_related': queries}
    except (OSError, ValueError, TypeError, ET.ParseError):
        # Per-market failure is retained as a status only; it does not fail publishing.
        return {'status': 'unavailable', 'feed': url, 'crypto_related': []}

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
    day = datetime.now(ZoneInfo('Africa/Johannesburg')).date().isoformat()
    path = ROOT / (day + '.json')
    if path.exists():
        print('Daily Google Trends evidence already recorded.')
        return
    results = {geo: collect_market(geo) for geo in MARKETS}
    try:
        record = snapshot(results, day)
        encoded = json.dumps(record, indent=2, ensure_ascii=False) + '\n'
        if len(encoded.encode('utf-8')) > MAX_RECORD_BYTES:
            raise ValueError('Google Trends evidence exceeds size limit')
    except (ValueError, TypeError):
        print('Google Trends RSS unavailable; no snapshot written, no retry or paid API use.')
        return
    ROOT.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as out:
        out.write(encoded)
    available = sum(result['status'] == 'ok' for result in results.values())
    matched = sum(len(result['crypto_related']) for result in results.values())
    print(f'Recorded Google Trends search evidence for {available}/{len(MARKETS)} markets ({matched} crypto-related queries); not social hashtag popularity.')

if __name__ == '__main__':
    main()
