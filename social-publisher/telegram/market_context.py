"""Read-only, attributed 24-hour market context for Telegram Daily Prices."""
from datetime import datetime, timedelta
import math
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'daily-rates'))
from prepare_rates import SESSION, SAST, COINS, checked, Block


def fetch_context():
    try:
        response = SESSION.get('https://pro-api.coinmarketcap.com/v3/cryptocurrency/quotes/latest',
            params={'id': '1,1027,328', 'convert': 'USD'},
            headers={'X-CMC_PRO_API_KEY': os.environ['CMC_API_KEY']}, timeout=20)
        response.raise_for_status()
        result = response.json()
        if int(result['status']['error_code']) != 0:
            raise ValueError()
        rows = result['data']
        if isinstance(rows, dict):
            rows = list(rows.values())
        coins = {}
        for symbol, (asset_id, _, _) in COINS.items():
            exact = [r for r in rows if r.get('id') == asset_id and r.get('symbol') == symbol]
            if len(exact) != 1:
                raise ValueError()
            quotes = exact[0]['quote']
            if isinstance(quotes, dict):
                usd = quotes['USD']
            else:
                usd = next(q for q in quotes if q.get('symbol') == 'USD' or q.get('id') == 2781)
            quote = checked(symbol, 'CoinMarketCap', usd['price'], usd['last_updated'])
            change = float(usd['percent_change_24h'])
            if not math.isfinite(change) or change < -100:
                raise ValueError()
            coins[symbol] = dict(quote, change_24h=change)
        response = SESSION.get('https://api.alternative.me/fng/', params={'limit': 1}, timeout=20)
        response.raise_for_status()
        result = response.json()
        if result.get('metadata', {}).get('error'):
            raise ValueError()
        item = result['data'][0]
        value = int(item['value'])
        classification = item['value_classification']
        stamp = datetime.fromtimestamp(int(item['timestamp']), SAST)
        now = datetime.now(SAST)
        if not 0 <= value <= 100 or classification not in ('Extreme Fear', 'Fear', 'Neutral', 'Greed', 'Extreme Greed'):
            raise ValueError()
        if not timedelta(0) <= now - stamp <= timedelta(hours=30):
            raise ValueError()
        return dict(checked_at_sast=now.isoformat(timespec='seconds'), coins=coins,
            fear_greed=dict(value=value, classification=classification, updated_at_sast=stamp.isoformat(),
                source='Alternative.me', scope='Bitcoin sentiment'))
    except Exception:
        raise Block('Current market context or Fear & Greed data unavailable; no invented analysis') from None


def describe_change(change):
    if abs(change) < 0.05:
        return 'is little changed over 24h'
    return ('is up ' if change > 0 else 'is down ') + f'{abs(change):.1f}% over 24h'


def market_caption(context, now):
    coins = context['coins']
    btc = coins['BTC']['change_24h']
    lines = [f'$BTC {describe_change(btc)}; ' + ('a sharp daily advance.' if btc >= 10 else 'a sharp daily pullback.' if btc <= -10 else '24h momentum is positive.' if btc >= 0.05 else '24h momentum is negative.' if btc <= -0.05 else 'the daily move is flat.')]
    for symbol in ('ETH', 'XMR'):
        change = coins[symbol]['change_24h']
        gap = change - btc
        relation = 'moving broadly in line with BTC.' if abs(gap) < 0.5 else ('outperforming' if gap > 0 else 'underperforming') + f' BTC by {abs(gap):.1f} percentage points.'
        lines.append(f'${symbol} {describe_change(change)}; {relation}')
    fear = context['fear_greed']
    lines.append(f"Fear & Greed: {fear['value']}/100 — {fear['classification']} (Alternative.me; BTC sentiment).")
    return (f"Your {now.day} {now.strftime('%B')} crypto market check 📊\n\n" + '\n'.join(lines)
        + "\n\nMarket data: CoinMarketCap.\n\nCompare offers and swap in one place.\nNo account needed.\n\n👉 https://www.coinoswap.com/")
