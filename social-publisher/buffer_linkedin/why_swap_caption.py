"""Shared educational Why Swap copy for LinkedIn, Telegram, Facebook and Instagram.

Use only approved asset identities and the existing campaign URL/tag policy.
Deterministic for a given SAST publication date; X uses the same facts in its own medium formatter.
"""
from campaign_urls import campaign_url

# Curated educational copy: hook, rehook, context, contrast, four facts, official source.
EDUCATION = {
    "SOL": [
        "What makes Solana interesting for on-chain apps?",
        "(It starts with how transactions are executed.)",
        "Applications need a network that can process many independent actions.",
        "Solana is designed to execute compatible transactions in parallel.",
        [
            "Parallel transaction execution",
            "On-chain smart contracts (programs)",
            "Stake-based validation",
            "Atomic transactions"
        ],
        "https://solana.com/developers/docs/core"
    ],
    "TAO": [
        "Can AI operate through an open network?",
        "(It starts with how useful work is rewarded.)",
        "AI services can be provided by independent contributors rather than a single operator.",
        "Bittensor organizes contributors into specialized subnets.",
        [
            "Specialized subnets for digital services",
            "Miners supplying useful work",
            "Validators evaluating contributions",
            "TAO-based network incentives"
        ],
        "https://www.bittensor.com/docs"
    ],
    "LYX": [
        "What does digital ownership look like on-chain?",
        "(It starts with how accounts are designed.)",
        "A conventional wallet address identifies an account, but has limited built-in profile information.",
        "LUKSO uses smart-contract accounts called Universal Profiles.",
        [
            "Universal Profiles",
            "On-chain profile metadata",
            "Granular controller permissions",
            "LUKSO smart-contract standards"
        ],
        "https://docs.lukso.tech/learn/overview/"
    ],
    "ZEC": [
        "What if privacy were built into payments?",
        "(It starts with what the public ledger reveals.)",
        "Transparent transactions make details visible on-chain.",
        "Zcash also supports shielded transactions.",
        [
            "Zero-knowledge proofs",
            "Shielded addresses",
            "Transparent addresses where needed",
            "Cryptographic verification of shielded transfers"
        ],
        "https://zcash.readthedocs.io/en/latest/rtd_pages/addresses.html"
    ],
    "XLM": [
        "Can cross-border payments be simpler?",
        "(It starts with how value moves between participants.)",
        "Moving money between different financial systems can involve several steps.",
        "Stellar is designed for moving and exchanging digital assets.",
        [
            "Stellar Consensus Protocol",
            "Digital asset issuance",
            "Low-cost network transfers",
            "Smart-contract functionality"
        ],
        "https://developers.stellar.org/"
    ],
    "GRAM": [
        "What powers The Open Network?",
        "(It starts with how a network scales.)",
        "As applications grow, their transactions need to be processed efficiently.",
        "TON divides work across shardchains. Gram, formerly Toncoin (TON), is its native asset.",
        [
            "Sharded blockchain architecture",
            "Proof-of-stake validation",
            "Smart-contract execution",
            "Jetton token standard"
        ],
        "https://docs.ton.org/foundations/shards"
    ],
    "DGB": [
        "Why use multiple proof-of-work algorithms?",
        "(It starts with how blocks are mined.)",
        "Some proof-of-work networks rely on one mining algorithm.",
        "DigiByte supports five independent mining algorithms.",
        [
            "Multi-algorithm proof-of-work",
            "UTXO transaction model",
            "15-second target block interval",
            "DigiAssets token functionality"
        ],
        "https://www.digibyte.org/en-us/"
    ],
    "KAS": [
        "What makes Kaspa different from traditional blockchains?",
        "(It starts with how transactions are processed.)",
        "Most traditional blockchains process blocks sequentially.",
        "Kaspa takes a different approach.",
        [
            "BlockDAG architecture",
            "Parallel block processing",
            "Fast transaction confirmations",
            "Proof-of-work consensus"
        ],
        "https://kaspa.org/lore"
    ],
    "BDX": [
        "What makes Beldex different from transparent blockchains?",
        "(It starts with what a transaction reveals.)",
        "On transparent blockchains, transaction information is visible on the public ledger.",
        "Beldex takes a privacy-focused approach to payments and digital tools.",
        [
            "Ring signatures to obscure the sender",
            "Stealth addresses to protect recipient information",
            "RingCT to conceal transaction amounts",
            "Privacy-focused applications such as BChat and BelNet"
        ],
        "https://www.beldex.io/blog/a-deep-dive-into-beldex-cores-privacy-framework"
    ],
    "TRX": [
        "What makes TRON different for on-chain transfers?",
        "(It starts with how network resources work.)",
        "Blockchains use different mechanisms to pay for computation and transfers.",
        "TRON uses Bandwidth and Energy to account for network activity.",
        [
            "Delegated proof-of-stake consensus",
            "Bandwidth and Energy resource model",
            "TRON Virtual Machine for smart contracts",
            "TRC-20 token standard"
        ],
        "https://developers.tron.network/docs/how-tron-works"
    ],
    "USDC": [
        "Why use a dollar-linked digital asset?",
        "(It starts with the value a token targets.)",
        "Many cryptocurrencies fluctuate against the US dollar.",
        "USD Coin is designed to maintain a one-dollar value.",
        [
            "US dollar stablecoin design",
            "Dollar-denominated reserve assets",
            "Availability on multiple blockchain networks",
            "Use in digital payments and settlement"
        ],
        "https://www.circle.com/usdc"
    ],
    "USDT": [
        "Why are dollar-linked transfers useful?",
        "(It starts with how value is represented.)",
        "The prices of many digital assets change with market conditions.",
        "Tether is designed to track the US dollar.",
        [
            "US dollar-linked token design",
            "Issuer-reported reserve backing",
            "Support for multiple blockchain networks",
            "Use in digital transfers and exchange markets"
        ],
        "https://tether.to/en/why-tether/"
    ],
    "DCR": [
        "Can blockchain governance combine two consensus approaches?",
        "(It starts with who participates in network decisions.)",
        "Mining and governance do not have to rely on the same mechanism.",
        "Decred combines mining with stakeholder participation.",
        [
            "Proof-of-work mining",
            "Proof-of-stake ticket voting",
            "Community-driven governance",
            "Project treasury governance"
        ],
        "https://docs.decred.org/"
    ],
    "LTC": [
        "What makes Litecoin relevant for everyday payments?",
        "(It starts with how transactions are confirmed.)",
        "Different payment networks target different block intervals.",
        "Litecoin aims for a new block roughly every two and a half minutes.",
        [
            "Scrypt proof-of-work",
            "Approximately 2.5-minute target blocks",
            "Public transaction ledger",
            "Peer-to-peer digital payments"
        ],
        "https://litecoin.com/what-is-litecoin"
    ],
    "ARRR": [
        "What if digital payments were shielded by design?",
        "(It starts with what gets disclosed on-chain.)",
        "Transparent ledgers can reveal payment addresses and amounts.",
        "Pirate Chain requires shielded peer-to-peer transactions.",
        [
            "Shielded peer-to-peer payments",
            "Zero-knowledge proof technology",
            "Shielded payment addresses",
            "Delayed proof-of-work notarization"
        ],
        "https://piratechain.com/faq/"
    ],
    "ALGO": [
        "What makes Algorand's consensus different?",
        "(It starts with how the network reaches agreement.)",
        "Blockchains can use different methods to select participants and finalize transactions.",
        "Algorand uses a consensus mechanism called Pure Proof-of-Stake.",
        [
            "Pure Proof-of-Stake consensus",
            "Transaction finality without competing confirmed forks",
            "Algorand Standard Assets",
            "Algorand Virtual Machine smart contracts"
        ],
        "https://algorand.co/blockchain"
    ],
    "DOGE": [
        "Can community shape a digital currency?",
        "(It starts with how people use it.)",
        "Cryptocurrencies can support everyday transfers as well as trading.",
        "Dogecoin combines a payment network with a community-driven culture.",
        [
            "Scrypt proof-of-work",
            "Merged mining support",
            "Peer-to-peer digital transfers",
            "Community use for tipping"
        ],
        "https://dogecoin.com/dogepedia/articles/how-does-dogecoin-work/"
    ],
    "NEAR": [
        "How can smart-contract networks scale?",
        "(It starts with how workloads are divided.)",
        "A single execution environment can become a bottleneck as usage increases.",
        "NEAR uses sharding to distribute network work.",
        [
            "Nightshade sharding",
            "Human-readable account names",
            "WebAssembly smart-contract runtime",
            "Contract-sponsored gas options"
        ],
        "https://near.org/developer-hub"
    ],
    "CC": [
        "What does privacy-aware on-chain finance look like?",
        "(It starts with who can see transaction details.)",
        "Financial workflows often need selective information sharing between participants.",
        "Canton is designed for interoperable financial applications with configurable privacy.",
        [
            "Privacy-aware smart contracts",
            "Selective transaction disclosure",
            "Shared synchronization across applications",
            "Canton Coin for network traffic fees"
        ],
        "https://www.canton.network/faq"
    ]
}

TRANSITIONS = (
    "Looking to swap ${ticker}? Here are more reasons to swap on CoinoSwap.",
    "Ready to swap ${ticker}? Why settle for one exchange offer?",
    "Planning your next ${ticker} swap? Discover more options on CoinoSwap.",
    "Now that you know what makes {name} unique, compare your next swap on CoinoSwap.",
    "Make your next ${ticker} swap count. Explore the benefits of CoinoSwap.",
    "Looking for more flexibility when swapping ${ticker}? Compare your options on CoinoSwap.",
)

# Owner-approved benefits. No-KYC and private swaps depend on provider/route.
EXTRA_BENEFITS = (
    "Explore 3,100+ trading pairs.",
    "No CoinoSwap account registration needed to swap.",
)
COMPARE = (
    "Compare available exchange offers on CoinoSwap, including no-KYC options and private swaps where available.",
    "Compare competitive rates from multiple exchanges on CoinoSwap, with no-KYC options and private swaps where available.",
    "Explore several exchange providers in one place, including no-KYC options and private swaps where available.",
)

NUMERICAL_HOOKS = {
    "KAS": "Four reasons Kaspa stands out from traditional blockchains.",
    "DGB": "Five mining algorithms. One blockchain. That's DigiByte.",
    "BDX": "Four ways Beldex approaches digital privacy.",
    "DCR": "Two consensus mechanisms. One community-driven network.",
    "LTC": "A 2.5-minute block target: what makes Litecoin different?",
    "TRX": "Two network resources: what makes TRON different?",
}

def educational_hook(ticker, day):
    # Occasional factual numerical variants, not fabricated personal stories.
    # Other days retain the approved curiosity-led opening.
    return NUMERICAL_HOOKS.get(ticker, EDUCATION[ticker][0]) if day.day % 4 == 1 else EDUCATION[ticker][0]

PLATFORM_OFFSETS = {"linkedin": 0, "telegram": 1, "facebook": 3, "instagram": 4}

def educational_cta(ticker, name, day, platform):
    n = day.toordinal() + PLATFORM_OFFSETS[platform]
    transition = TRANSITIONS[n % len(TRANSITIONS)].format(ticker=ticker, name=name)
    return f"{transition}\n\n{COMPARE[n % len(COMPARE)]} {EXTRA_BENEFITS[n % len(EXTRA_BENEFITS)]}"

def educational_why_swap(ticker, name, day, platform):
    if platform not in PLATFORM_OFFSETS:
        raise ValueError("Unsupported educational caption platform")
    _, rehook, context, contrast, facts, _source = EDUCATION[ticker]
    hook = educational_hook(ticker, day)
    points = "\n".join(f"{i}. {fact}." for i, fact in enumerate(facts, 1))
    # Instagram uses the approved medium format, without the two context paragraphs.
    introduction = f"{hook}\n\n{rehook}\n\n"
    if platform != "instagram":
        introduction += f"{context}\n\n{contrast}\n\n"
    return (
        introduction
        + f"Here's what makes {name} (${ticker}) interesting:\n\n{points}\n\n"
        + educational_cta(ticker, name, day, platform) + "\n\n"
        + ("💱 " if platform == "telegram" else f"💱 Swap for {ticker}: ") + campaign_url(platform, "why-swap", day, ticker)
    )


def linkedin_why_swap(ticker, name, day):
    return educational_why_swap(ticker, name, day, "linkedin")
