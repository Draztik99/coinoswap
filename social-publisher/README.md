# CoinoSwap social publishing — production and shadow components

## Current channel ownership (updated 7 December 2026)

- **Daily Rates — Facebook:** recurring direct Meta Page-photo publication through `.github/workflows/daily-rates.yml` on `main`. The workflow first generates and validates a fresh daily image/manifest, then publishes one Facebook post in the selected SAST slot. It uses the protected `facebook-live` environment, the Page-token secret, a one-post-per-day Git tag reservation, Meta Page identity/readback checks, and a separately committed publication receipt. It does not blindly retry an uncertain Meta POST.
- **Instagram, LinkedIn and X:** Independent protected GitHub workflows publish through Buffer. They honor existing pause flags, due-slot checks, verified receipts and reservation safeguards. Buffer supplies Instagram and LinkedIn analytics; the official X API supplies bounded public X measurements.
- **Why Swap and Weekly Top Gainers — Facebook:** Existing protected direct Meta workflows own generation and publication, subject to current due slots and safeguards.
- **Telegram:** Independent direct Telegram publishing workflows own delivery; public counters supply analytics.
- **Retired provider:** Metricool must not be used for publishing, analytics, fallback imports, or recovery. Historical snapshots are retained as archive-only evidence.

## Mandatory Facebook credential recovery

Read [the Meta token recovery runbook](../docs/direct-social/META_TOKEN_RECOVERY.md) before any Facebook repair. Do not repeat the blocked Graph API Explorer user-token authorization/Page-selection route; preserve direct Meta and check the established Business Suite business assets first. If CoinoSwap Page access is absent, stop renewal pending an authorized Page assignment. No new app, Buffer fallback, Metricool, or repeated failed authorizations. This is an explicit owner instruction dated 11 December 2026.

## Randomized Daily Rates slots

The GitHub generator's `daily-rates/posting_slots.py` selects exactly one of seven slots per calendar week in shuffled order: 11:30, 12:00, 12:30, 13:00, 13:30, 14:00 or 14:30 SAST. The generator workflow runs every five minutes through the preparation windows and only creates the selected day's asset. It is best-effort and fails closed if the selected preparation window is missed.

Instagram delivery uses the independent Buffer workflow's due-slot checks and does not depend on ChatGPT slot watchers.

## Caption variation

Daily Rates image/manifest captions use a deterministic rotating introductory sentence in `daily-rates/prepare_rates.py`; only the short hook varies. Date, BTC/ETH/XMR tickers, price details, comparison message, no-account message and CTA remain unchanged. The independent Instagram publisher uses the same approved source content.

Popular Coin captions use coin-specific varied hooks and preserve the ordered queue: SOL, TAO, LYX, ZEC, XLM, TON, DGB, KAS, BDX, TRX, USDC, USDT. Do not reset the queue or drop the final two stablecoins. Only count independently verified live publications as published items.

## Instagram caption link policy

Instagram caption URLs are not clickable. Use only the plain-text domain \`coinoswap.com\` or a short reference to the link in the profile bio. Never include raw URLs, mapped swap URLs, UTM parameters, or instructions to copy and paste a campaign URL into an Instagram caption. The publisher strips legacy URL lines and validates the final caption immediately before Buffer post creation. This rule is Instagram-only; preserve mapped campaign URLs and UTM attribution on platforms where links are clickable.

## Safety and verification

- A source manifest with `approval_state=NOT_PUBLISHED` records source preparation state; it is not proof that a social post was not published.
- Facebook publication is confirmed only by the dated receipt under `docs/daily-rates/facebook-publications/` with `status=PUBLISHED`, provider post ID, permalink and `META_PAGE_PHOTO_READBACK`.
- Instagram states must be reported distinctly as scheduled, confirmed published, or unverified. A missing scheduled-post result is not proof that no post was published.
- Unknown delivery outcomes must never trigger a blind repost.
- Never put Page tokens, Buffer credentials or other secrets in repository files, issues, logs or chat.
- No test posts on public accounts without explicit approval.

## Validation commands

Run the offline suite before changing publishing logic:

```shell
python -m unittest discover -s social-publisher/tests -v
python -m unittest discover -s social-publisher/live/tests -v
python -m unittest discover -s daily-rates/tests -v
```

The tests validate local safety logic only; they do not prove that external credentials, Meta permissions, Buffer access or future scheduled runs will succeed.

## Key paths

- Generator and randomized slot selection: `daily-rates/`
- Scheduled generator + direct Facebook publisher: `.github/workflows/daily-rates.yml`
- Facebook one-post transport and receipt: `social-publisher/live/`
- Facebook publication receipts: `docs/daily-rates/facebook-publications/`
- Read-only social publishing foundation: `social-publisher/`
