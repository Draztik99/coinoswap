# CoinoSwap social publishing — production and shadow components

## Current channel ownership (verified 30 November 2026)

- **Daily Rates — Facebook:** recurring direct Meta Page-photo publication through `.github/workflows/daily-rates.yml` on `main`. The workflow first generates and validates a fresh daily image/manifest, then publishes one Facebook post in the selected SAST slot. It uses the protected `facebook-live` environment, the Page-token secret, a one-post-per-day Git tag reservation, Meta Page identity/readback checks, and a separately committed publication receipt. It does not blindly retry an uncertain Meta POST.
- **Daily Rates — Instagram:** Metricool only, brand ID `8283300`. The active ChatGPT slot watcher runs at 11:59, 12:59, 13:59 and 14:59 SAST. It may schedule Instagram only when a current validated GitHub manifest proves the exact next-minute target is one of the top-of-hour slots (12:00, 13:00 or 14:00). The 14:59 run is an audit, not a new post.
- **Popular Coin / Why Swap — Facebook:** weekday content-preparation task at 10:30 SAST, using the saved 12-coin queue. It prepares the image/caption and varies the hook. It is **not an unattended live publisher**; no Facebook test post may be published without explicit approval and a separately verified direct-publishing path.
- **X:** no publication is authorized by these tasks.
- **Metricool Facebook:** must remain disabled. Never publish, schedule, retry or re-enable Daily Rates or Popular Coin Facebook posts through Metricool.

## Randomized Daily Rates slots

The GitHub generator's `daily-rates/posting_slots.py` selects exactly one of seven slots per calendar week in shuffled order: 11:30, 12:00, 12:30, 13:00, 13:30, 14:00 or 14:30 SAST. The generator workflow runs every five minutes through the preparation windows and only creates the selected day's asset. It is best-effort and fails closed if the selected preparation window is missed.

**Instagram coverage limitation:** the active Metricool watcher currently covers only 12:00, 13:00 and 14:00 (via the :59 runs). A separate :29 watcher exists but is paused because the account has reached its five-active-task limit. Consequently, the four half-hour slots are not currently covered for Instagram. Do not describe all seven slots as active Instagram publishing until the :29 watcher can be enabled or the scheduling architecture is changed. This limitation does not stop the separate GitHub direct Facebook workflow from using the selected daily slot.

## Caption variation

Daily Rates image/manifest captions use a deterministic rotating introductory sentence in `daily-rates/prepare_rates.py`; only the short hook varies. Date, BTC/ETH/XMR tickers, price details, comparison message, no-account message and CTA remain unchanged. The Instagram watcher uses the same variation principle.

Popular Coin captions use coin-specific varied hooks and preserve the ordered queue: SOL, TAO, LYX, ZEC, XLM, TON, DGB, KAS, BDX, TRX, USDC, USDT. Do not reset the queue or drop the final two stablecoins. Only count independently verified live publications as published items.

## Safety and verification

- A source manifest with `approval_state=NOT_PUBLISHED` records source preparation state; it is not proof that a social post was not published.
- Facebook publication is confirmed only by the dated receipt under `docs/daily-rates/facebook-publications/` with `status=PUBLISHED`, provider post ID, permalink and `META_PAGE_PHOTO_READBACK`.
- Instagram states must be reported distinctly as scheduled, confirmed published, or unverified. A missing scheduled-post result is not proof that no post was published.
- Unknown delivery outcomes must never trigger a blind repost.
- Never put Page tokens, Metricool credentials or other secrets in repository files, issues, logs or chat.
- No test posts on public accounts without explicit approval.

## Validation commands

Run the offline suite before changing publishing logic:

```shell
python -m unittest discover -s social-publisher/tests -v
python -m unittest discover -s social-publisher/live/tests -v
python -m unittest discover -s daily-rates/tests -v
```

The tests validate local safety logic only; they do not prove that external credentials, Meta permissions, Metricool access or future scheduled runs will succeed.

## Key paths

- Generator and randomized slot selection: `daily-rates/`
- Scheduled generator + direct Facebook publisher: `.github/workflows/daily-rates.yml`
- Facebook one-post transport and receipt: `social-publisher/live/`
- Facebook publication receipts: `docs/daily-rates/facebook-publications/`
- Read-only social publishing foundation: `social-publisher/`
