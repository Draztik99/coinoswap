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
            extras = {}
            for name, field in (('change_1h', 'percent_change_1h'), ('change_7d', 'percent_change_7d')):
                extra = usd.get(field)
                if extra is not None:
                    extra = float(extra)
                    if not math.isfinite(extra) or extra < -100:
                        raise ValueError()
                    extras[name] = extra
            coins[symbol] = dict(quote, change_24h=change, **extras)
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


def select_focus(coins):
    # Dominant price move among tracked assets; never invent news causes.
    ranked = sorted(coins, key=lambda symbol: abs(coins[symbol]['change_24h']), reverse=True)
    first, second = ranked[:2]
    if abs(coins[first]['change_24h']) >= 5 and abs(coins[first]['change_24h']) - abs(coins[second]['change_24h']) >= 3:
        return first
    return None


# Calendar-day rotation is stable across retries and changes on consecutive days.
CTA_VARIANTS = (
    "With CoinoSwap, compare multiple exchange providers, explore competitive offers and find the swap option that works for you.",
    "Compare multiple exchange offers.\nNo account needed.",
    "Compare multiple exchanges and find competitive rates on one platform.\nNo account needed when swapping on CoinoSwap.",
    "No login. No account. Just swap.",
    "Your next swap starts with a comparison.\nExplore exchange offers on CoinoSwap.",
    "More choice for your next crypto swap.\nCompare providers and choose the offer that suits you.",
    "Skip the exchange hopping.\nFind your swap options together on CoinoSwap.",
    "See your options before you swap.\nCompare offers from multiple providers in one place.",
    "Your crypto. Your wallet. Your choice.\nCompare offers and swap with CoinoSwap.",
    "Keep your next swap simple.\nCompare offers without creating a CoinoSwap account.",
    "One place to compare. More ways to swap.\nExplore the available offers on CoinoSwap.",
    "Ready for your next swap?\nCompare providers, check the terms and choose your offer.",
)


def cta_for_day(day):
    return CTA_VARIANTS[day.toordinal() % len(CTA_VARIANTS)]


def market_caption(context, now):
    coins = context['coins']
    focus = select_focus(coins)
    names = {'BTC': 'Bitcoin', 'ETH': 'Ethereum', 'XMR': 'Monero'}
    if focus:
        coin = coins[focus]
        change = coin['change_24h']
        peers = [symbol for symbol in coins if symbol != focus]
        if change < 0 and all(change < coins[p]['change_24h'] for p in peers):
            comparison = 'falling more sharply than ' + ' and '.join(peers)
        elif change > 0 and all(change > coins[p]['change_24h'] for p in peers):
            comparison = 'rising more strongly than ' + ' and '.join(peers)
        else:
            comparison = 'the largest daily move among the three'
        move = ('is up' if change > 0 else 'is down') + f' {abs(change):.1f}%'
        lines = [f"• Daily move: {focus} {move}, {comparison}."]
        hour = coin.get('change_1h')
        if hour is not None:
            if abs(hour) < 0.05:
                detail = 'Little changed over the past hour.'
            else:
                direction = 'Up' if hour > 0 else 'Down'
                ending = (', a short-term bounce during the daily decline.' if hour > 0 and change < 0
                    else ', a short-term pullback during the daily advance.' if hour < 0 and change > 0
                    else ', with weakness continuing.' if hour < 0
                    else ', with gains continuing.')
                detail = f"{direction} {abs(hour):.1f}% over the past hour" + ending
            lines.append('• Short-term trend: ' + detail)
        week = coin.get('change_7d')
        if week is not None:
            weekly = 'Little changed over seven days.' if abs(week) < 0.05 else ('Up' if week > 0 else 'Down') + f' {abs(week):.1f}% over seven days.'
            lines.append('• Weekly picture: ' + weekly)
        if len(lines) < 3:
            for peer in peers:
                if len(lines) < 3:
                    gap = change - coins[peer]['change_24h']
                    lines.append(f"• Against {names[peer]}: {focus} is " + ('outperforming' if gap >= 0 else 'underperforming')
                        + f" {peer} by {abs(gap):.1f} percentage points over 24h.")
        heading = f"{names[focus]} in focus 📊"
    else:
        btc = coins['BTC']['change_24h']
        lines = [f"• Bitcoin: BTC {describe_change(btc)}; " + ('a sharp daily advance.' if btc >= 10
            else 'a sharp daily pullback.' if btc <= -10 else '24h momentum is positive.' if btc >= 0.05
            else '24h momentum is negative.' if btc <= -0.05 else 'the daily move is flat.')]
        for symbol in ('ETH', 'XMR'):
            change = coins[symbol]['change_24h']
            gap = change - btc
            relation = 'moving broadly in line with BTC.' if abs(gap) < 0.5 else ('outperforming' if gap > 0
                else 'underperforming') + f' BTC by {abs(gap):.1f} percentage points.'
            lines.append(f"• {names[symbol]}: {symbol} {describe_change(change)}; {relation}")
        heading = f"Your {now.day} {now.strftime('%B')} crypto market check 📊"
    fear = context['fear_greed']
    sentiment = f"Fear & Greed: {fear['value']}/100 — {fear['classification']}."
    return heading + '\n\n' + '\n\n'.join(lines) + '\n\n' + sentiment + (
        '\n\n' + cta_for_day(now.date()) + "\n\n👉 https://www.coinoswap.com/")
