# Weekly Top Gainers

Facebook publishes through `.github/workflows/weekly-top-gainers.yml` every Friday at 15:00 Africa/Johannesburg (13:00 UTC). The workflow prewarms from 14:40 SAST, collects fresh data near 14:56 and waits for 15:00. GitHub scheduled starts are best effort. Delayed runners have a five-minute publication grace window, then fail with an Actions error.

The existing `facebook-live` environment supplies `COINOSWAP_FB_PAGE_ACCESS_TOKEN`, shared with Daily Rates. Delivery calls Meta Graph directly. Pause the weekly series with repository variable `COINOSWAP_FB_WEEKLY_GAINERS_PAUSED=true`.

CoinGecko's top 300 current market-cap ranks are sorted by positive seven-day percentage change, matching the source used for the approved example. The first five are selected. All 300 ranks must be present, quotes must be fresh, and every selected coin logo is fetched from the matching provider record. Read-only rate-limit responses can be retried before publication. Failed or incomplete data prevents publication.

The approved full master is `assets/coinoswap_weekly_top_gainers_master.png`. The data-free rendering template is `assets/coinoswap_weekly_top_gainers_template.png`. The template retains the approved left title and footer, while runtime rendering supplies the date and five rows. Output is 1920×1080. Long labels shrink to fit the name column.

`master_tweet_format.txt` supplies the approved heading, CTA and hashtags. The five asset rows update dynamically. Dated images, source records, full selected data and verified Facebook receipts live under `docs/weekly-gainers/`.

The workflow confirms the Page identity, checks its current feed for a duplicate, commits the source image to an immutable GitHub URL, obtains a durable weekly reservation tag and sends one photo post. A separate Meta read verifies ownership and the published Page story. Failed or uncertain sends retain the reservation and require readback reconciliation before another send. Receipt artifacts are retained if Git persistence fails.

Pushes to this folder run offline checks plus a read-only live data, image and Page-identity readiness run. They do not publish. An approved immediate run uses workflow_dispatch with `approval=I_APPROVE_COINOSWAP_WEEKLY_GAINERS_FB`.
