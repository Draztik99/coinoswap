# Direct CoinoSwap Telegram publishing

Uses repository secret `COINOSWAP_TELEGRAM_BOT_TOKEN`. The public destination
is configured explicitly as `@coinoswap` in the workflow; the previously saved
`COINOSWAP_TELEGRAM_CHAT_ID` secret is unused because it resolved to a private
chat. Expected bot: `@coinoswapsocialbot`.
Expected channel title: `CoinoSwap | Exchange News`.

The Telegram workflow follows the completed Facebook Daily Prices, Why Swap,
and Weekly Top Gainers workflows. Only a verified publication receipt belonging
to that exact upstream run can trigger a Telegram photo. The immutable image
and caption are reused and checked against the source commit and image hash.
The footer has four HTML links: Exchange, Twitter, YouTube and Medium.
The caption, including the footer, must fit Telegram's photo caption limit.

No historical posts are replayed. Receipts must be from today's SAST date and
at most ten minutes old. Daily Prices additionally require all three original
CoinMarketCap quote timestamps to be no older than five minutes. A delayed
workflow fails instead of publishing stale prices.

Every publication first pushes a permanent Git reservation tag. An existing
tag prevents a second send, including after an uncertain network outcome.
Never delete a reservation to retry without checking the channel and the
original workflow. Telegram receipts are stored under each series' dated
`telegram-publications` directory and retained as workflow artifacts.
Telegram confirms sends through the API response; this is not an independent
readback of channel history (the Bot API has no general history-read endpoint).

Pushes changing the Telegram code and manual workflow runs only check bot and
channel permissions. They do not publish. Set repository variable
`COINOSWAP_TELEGRAM_PAUSED=true` to pause Telegram delivery.

No Metricool, paid broadcasts, private subscriber messages or changes to the
Facebook schedule are involved. Telegram publication follows Facebook with
GitHub Actions runner latency; it is not guaranteed to arrive at the exact
same second. A failure before Facebook writes its verified receipt also
prevents Telegram publication.

Offline tests:
`python -m unittest discover -s social-publisher/telegram/tests -v`

## Footer icon support

Footer: 💱 Exchange | 𝕏  X (Twitter) | 🔴 YouTube | ⚪ Medium, with every label bold and linked.
These symbols were explicitly chosen by the user. The X symbol is a Unicode
text character; the red and white circles are standard emoji. They provide
colour cues while official brand icons would require Telegram custom emoji;
ordinary image logos cannot be embedded in a photo caption's HTML.
Do not substitute a generic bird, play emoji or writing-hand emoji for an
official social platform logo.

Official assets:
- X: https://about.x.com/en/who-we-are/brand-toolkit
- YouTube: https://brand.youtube/
- Medium: https://medium.design/logos-and-brand-guidelines-f1a01a733592

Telegram's Bot API restricts custom emoji in channel posts to bots with
additional usernames purchased on Fragment. The owner's Telegram Premium
exception applies to private, group and supergroup chats, not channels.
See https://core.telegram.org/bots/api#html-style.
No paid username or custom emoji pack has been configured by this integration.

## Daily market commentary

Daily Prices Telegram captions use 3–5 analysis lines instead of repeating
the image's spot prices. A balanced three-asset recap is used when no single
asset dominates. A focused BTC, ETH or XMR recap is selected when that asset's
absolute 24-hour move is at least 5% and exceeds the next-largest move by at
least three percentage points. This is a price-based editorial rule among
the three tracked coins, not a claim that news coverage was monitored.

Focused captions use the asset's 24-hour move, hourly direction and seven-day
performance. Missing hourly or weekly figures use measured peer comparisons.
No event causes, support levels or forecasts are invented.

Fear & Greed remains linked to Alternative.me through the visible indicator
label, without parenthetical source notes. The CoinMarketCap source line is
omitted; underlying readings and sources are retained in publication receipts.
The index describes Bitcoin sentiment and is never presented as an ETH/XMR
specific index. Every market-data fetch must pass freshness and validity
checks; unavailable inputs block the send. CTA selection is shared across social templates; market analysis currently belongs to Telegram.

## Approved reading layout (user's manual edit)

Use a blank line between three bullet paragraphs. Focused stories use
Daily move, Short-term trend and Weekly picture labels. Balanced stories
use Bitcoin, Ethereum and Monero labels. Bold each label and percentage
figure through Telegram HTML. Put the linked Fear & Greed reading on its
own paragraph below the bullets. Keep the existing CTA and approved linked
footer. This controls future messages; existing manually edited posts are
not overwritten.

## CTA variation

Telegram Daily Prices uses twelve CTA variations, combining the user's supplied
examples with concise original alternatives. Selection rotates by the SAST
calendar date, so retrying the same post preserves its CTA and consecutive days
use different wording. Both focused and balanced market stories use this same
rotation. The website link and approved social footer follow the CTA.
