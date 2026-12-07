# CoinoSwap Social Analytics — operational sources (7 December 2026)

## Active providers

- Facebook: Meta Graph API GET-only metrics for verified Page receipts.
- Instagram and LinkedIn: Buffer read-only post metrics and separately labeled 30-day channel summaries. Missing or ambiguous zero-filled values remain unavailable.
- Telegram: public post views, explicit non-paid reaction counters when exposed, and public subscriber count.
- X: official public API, capped at two distinct post lookups per UTC day; no repeat reads on the same day. Owner-authorized private click collection remains separately gated and must never enter the public repository.

Metricool is retired. Do not use its connector, API, exports, inbox, or publishing routes. Previous verified immutable snapshots remain historical archive evidence only; they are not refreshed. The former importer and connector inbox are removed. No new Metricool records are accepted by the scheduled collector.

## Collection and reporting

- Full read-only collector: `.github/workflows/coinoswap-social-analytics.yml` (08:05 and 20:05 SAST, scheduled best effort).
- Lightweight heartbeat: independently scheduled export with bounded Facebook/Telegram refreshes and budget-gated X reads. Actual provider check times and last usable observations are distinct from feed freshness.
- Buffer on-demand read-only workflow: existing request budget, no posting.
- Cloudflare Access-protected dashboard: production build from `main`; latest ten publications by default, full historical CSV. Historical snapshots are retained without relabeling their origin.

All measurements must be tied to verified publication identities. Missing, unsupported, or denied values stay N/A. Genuine zero is distinct from missing data. Post views are not unique reach, clicks are not sessions, and no completed swaps or volume are claimed without verified website/backend instrumentation. No credentials or private click data may be committed to the public repository. Publishing schedules and protections are independent of analytics.
