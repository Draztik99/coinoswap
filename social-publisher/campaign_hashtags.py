"""Shared curated campaign hashtags; no unverified trend ranking."""
import re

# Relevant curated topic tags, not measured Telegram-wide trend rankings.
# A single-asset promotion must never include a competing asset's hashtag.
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

def campaign_hashtags(series, *, ticker=None, ranked_assets=()):
    ticker = str(ticker or '').upper()
    if series == 'why-swap' or (series == 'daily-rates' and ticker in ASSET_TOPICS):
        if ticker not in ASSET_TOPICS:
            raise ValueError('Unknown featured asset for Telegram hashtags')
        tags = (ticker, *ASSET_TOPICS[ticker], 'Crypto')
    elif series == 'weekly-gainers':
        tags = (*ranked_assets, 'CryptoGainers','CryptoMarket','CryptoPrices','MarketUpdate')
    elif series == 'daily-rates':
        tags = ('CryptoMarket','CryptoPrices','MarketUpdate','Crypto')
    else:
        raise ValueError('Unknown Telegram campaign for hashtags')
    chosen = []
    for raw in tags:
        tag = str(raw).lstrip('$#')
        if re.fullmatch(r'[A-Za-z0-9_]{1,30}', tag) and tag.lower() not in {t.lower() for t in chosen}:
            chosen.append(tag)
        if len(chosen) == 5:
            break
    return ' '.join('#' + tag for tag in chosen)

def apply_hashtags(text, series, *, ticker=None, ranked_assets=()):
    # Preserve URL fragments and cash tags; replace standalone hashtags.
    text = re.sub(r'(?<!\S)#[A-Za-z0-9_]+\b', '', text)
    text = '\n'.join(line.rstrip() for line in text.splitlines())
    text = re.sub(r'\n{3,}', '\n\n', text).strip()
    return text + '\n\n' + campaign_hashtags(series, ticker=ticker, ranked_assets=ranked_assets)
