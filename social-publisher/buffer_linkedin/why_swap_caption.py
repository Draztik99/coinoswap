"""LinkedIn-only Why Swap copy: hook, rehook, quick win, rotating CTA.

Use only approved asset identities and the existing campaign URL/tag policy.
Deterministic for a given SAST publication date; never alters other platforms.
"""
from campaign_urls import campaign_url

# Concise hooks and rehooks based on the approved Why Swap asset descriptions.
HOOKS = {
    "SOL": ("What makes Solana interesting for on-chain apps?", "It focuses on fast smart-contract execution."),
    "TAO": ("Can AI operate through an open network?", "Bittensor explores decentralized AI."),
    "LYX": ("What does digital ownership look like on-chain?", "LUKSO focuses on digital identity and ownership."),
    "ZEC": ("What if privacy were built into payments?", "Zcash offers shielded payment options through cryptography."),
    "XLM": ("Can cross-border payments be simpler?", "Stellar Lumens is built for low-cost global transfers."),
    "GRAM": ("What powers The Open Network?", "Gram, formerly Toncoin (TON), is its native asset."),
    "DGB": ("Why use multiple proof-of-work algorithms?", "DigiByte takes a multi-algorithm approach to digital payments."),
    "KAS": ("What makes Kaspa different from traditional blockchains?", "It combines proof-of-work with a blockDAG architecture."),
    "BDX": ("Privacy goes beyond a single transaction.", "Beldex focuses on privacy-first blockchain tools."),
    "TRX": ("What powers on-chain transfers on TRON?", "TRON supports smart contracts and digital asset transfers."),
    "USDC": ("Why use a dollar-linked digital asset?", "USD Coin is designed as a US dollar stablecoin."),
    "USDT": ("Why are dollar-linked transfers useful?", "Tether is a stablecoin designed for digital dollar transfers."),
    "DCR": ("Can blockchain governance combine two consensus approaches?", "Decred combines proof-of-work and proof-of-stake with community governance."),
    "LTC": ("What makes Litecoin relevant for everyday payments?", "It is proof-of-work digital money built for payments."),
    "ARRR": ("What if digital payments were shielded?", "Pirate Chain focuses on privacy through shielded payments."),
    "ALGO": ("What makes Algorand's consensus different?", "Its smart-contract network uses pure proof-of-stake."),
    "DOGE": ("Can community shape a digital currency?", "Dogecoin combines proof-of-work with a community-driven identity."),
    "NEAR": ("How can smart-contract networks scale?", "NEAR uses sharding and supports decentralized applications."),
    "CC": ("What does privacy-aware on-chain finance look like?", "Canton is built for financial applications."),
}

TRANSITIONS = (
    "Looking to swap ${ticker}? Here are more reasons to swap on CoinoSwap.",
    "Ready to swap ${ticker}? Why settle for one exchange offer?",
    "Planning your next ${ticker} swap? Discover more options on CoinoSwap.",
    "Now you know what makes {name} unique. Here's why swap on CoinoSwap.",
    "Make your next ${ticker} swap count. Explore the benefits of CoinoSwap.",
    "Looking for more flexibility when swapping ${ticker}? Compare your options on CoinoSwap.",
)

# Owner-approved benefits. No-KYC and private routes are conditional;
# account registration refers to CoinoSwap, not every third-party provider.
EXTRA_BENEFITS = (
    "3,100+ trading pairs to explore",
    "No CoinoSwap account registration needed to swap",
)
COMPARE = (
    "Compare available offers from multiple exchanges",
    "Compare competitive exchange offers in one place",
    "Explore several exchange providers before choosing your rate",
)

def linkedin_why_swap(ticker, name, day):
    hook, rehook = HOOKS[ticker]
    n = day.toordinal()
    # The campaign marker is kept in the copy for same-day duplicate detection.
    quick_win = f"Why swap {name} (${ticker})? Understand the technology before choosing your next swap."
    transition = TRANSITIONS[n % len(TRANSITIONS)].format(ticker=ticker, name=name)
    benefits = (
        COMPARE[n % len(COMPARE)],
        "No-KYC options, depending on the provider and route",
        "Private swaps where available",
        EXTRA_BENEFITS[n % len(EXTRA_BENEFITS)],
    )
    return (
        f"{hook}\n\n{rehook}\n\n{quick_win}\n\n{transition}\n\n"
        + "\n".join("✅ " + b for b in benefits)
        + f"\n\nSwap for {ticker}: " + campaign_url("linkedin", "why-swap", day, ticker)
    )
