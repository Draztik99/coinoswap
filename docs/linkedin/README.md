# CoinoSwap LinkedIn via Buffer

Verified destination: CoinoSwap company page https://www.linkedin.com/company/104669673
(Buffer LinkedIn channel 6b154be75ead0a865d310410; organization 6b154a0d1b96fdd2e6ef9435).
Uses the existing COINOSWAP_BUFFER_API_KEY GitHub secret. Never log the credential.
No Facebook, Instagram, Telegram or Metricool publishing calls.

## Scheduling (SAST)
- Why Swap: weekdays 10:30.
- Daily Prices: existing randomized daily slots 11:30–14:30.
- Weekly Top Gainers: Friday 15:00.
- Independent GitHub scheduled checks every ten minutes during active windows,
  with a two-hour recovery limit after each slot. No historical replay.
  GitHub cron and Buffer delivery are best-effort, not exact-time guarantees.

Daily quotes are generated and cross-checked against Kraken, with five-minute
freshness at delivery. Weekly gainers are regenerated using the existing top-300
source and 15-minute freshness threshold. Why Swap uses the approved artwork
registry and aligns with the Facebook campaign when available, without
requiring Facebook to complete. Source files and LinkedIn receipts are separate.

Live posts require verified private draft proof, exact company/channel identity,
a same-day source, a duplicate scan and a permanent per-series/day Git tag.
The tag is reserved before exactly one Buffer create call. Never retry an
ambiguous send or delete reservations. Accepted IDs are not confirmed posts;
only automatic sent readback with a LinkedIn permalink qualifies.
Pause with COINOSWAP_LINKEDIN_BUFFER_PAUSED=true.

Deployment/manual workflow runs check the connection and create at most one
private unscheduled draft, never a public post. Scheduled runs send eligible
content only. LinkedIn insights permission was confirmed, but LinkedIn metrics
are not yet integrated into the Social Publishing Analytics dashboard.
