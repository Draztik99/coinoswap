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
