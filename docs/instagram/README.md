# CoinoSwap Instagram via Buffer

Instagram is connected through Buffer's professional Instagram authorization.
No Facebook Page link, new business portfolio or Metricool publisher is used.
The verified target is `@coinoswap`, Buffer channel `6b154a4d5ead0a865d30f984`,
organization `6b154a0d1b96fdd2e6ef9435`, timezone Africa/Johannesburg.

## Credentials and permissions

GitHub repository secret: `COINOSWAP_BUFFER_API_KEY`. Required permissions:
`account:read`, `posts:read`, `posts:write`, `assets:read`, `assets:write`,
`insights:read`. No account/channel changes, comments, direct messages, ideas,
notes or engagement writes are used. The key expires December 6, 2027 unless
the owner chooses a different expiry; replace the secret before expiry.

## Schedule and source

The Instagram workflow now runs independently on GitHub cron. It never waits for
a Facebook completion event or sends to Facebook. Why Swap targets weekdays
10:30 SAST, Weekly Top Gainers Fridays 15:00 SAST, and Daily Prices uses the
existing deterministic randomized daily slot (11:30–14:30 SAST).
Every ten minutes during the active windows it checks for a missing receipt,
with a two-hour same-day recovery window per series. No historical replay.
GitHub cron is best-effort, not an exact-time guarantee. Buffer receives
automatic immediate delivery requests, not pre-filled queue slots.

Daily prices are freshly fetched and independently cross-checked against
Kraken; both providers must be under five minutes old at delivery. Weekly
gainers are regenerated using the existing top-300 generator and the
15-minute freshness threshold. Why Swap uses the approved artwork registry
and aligns with the Facebook campaign sequence when available without
requiring Facebook's completion. Instagram's recorded coin keys prevent
repeating a previously attempted coin. Independent sources are committed
under docs/<series>/instagram-sources/ before delivery, with source paths
and hashes recorded in the Instagram receipt. Existing Facebook assets and
receipts are not overwritten.

The 1920x1080 approved design is preserved without cropping and converted into
a 1080px-wide JPEG. Daily captions use spaced market-analysis bullets, current
Fear & Greed data and Instagram-specific rotating CTAs. Other series preserve
the approved story and rotate the CTA. Instagram captions refer to the bio link.

## Duplicate and uncertain delivery protection

Serialized workflow plus a permanent remote Git tag per SAST day and series.
The reservation is pushed **before** the single Buffer `createPost` call.
Never delete tags or automatically retry a creation after timeout. Accepted
Buffer IDs are saved to `docs/<series>/instagram-publications/<date>.json`.
Only automatic `sent` readback with matching channel, caption, asset and a
valid Instagram permalink becomes a verified publication.

`ACCEPTED` is pending, not published. The read-only analytics collector checks
these IDs again. `FAILED` does not cause automatic resends. Missing receipt
after an unknown create outcome requires read-only Buffer reconciliation by
caption/time; the permanent reservation still prevents duplicates.

Pause future Instagram deliveries with repository variable
`COINOSWAP_INSTAGRAM_BUFFER_PAUSED=true`. This does not affect Facebook,
Telegram, or any pre-existing Buffer content. Manual dispatch and workflow-file deployment verify the connection and run offline tests only; neither creates an Instagram post.

## Verification and analytics

Connection check: `.github/workflows/instagram-buffer-preflight.yml` (NO POST).
Image check: `.github/workflows/instagram-buffer-draft-check.yml` creates one
lifetime private unscheduled draft and verifies image readback, never posts it.
`docs/instagram/draft-check.json` is required before recurring delivery.

Analytics retain the historical Instagram snapshots. New posts are included
only after verified automatic delivery. Buffer metrics refresh daily and can
take about 24 hours to appear. Missing values remain N/A. Buffer can zero-fill
unreported values, so ambiguous zeros remain N/A and raw provider values are
retained. Public views, unique reach and interactions keep distinct meanings.

Free plan: 10 queued posts at a time (slots refill after publishing), API usage
1,000 calls per connected channel per rolling 30 days. Immediate delivery and
bounded readback avoid filling a month's queue. Readback is bounded; the
collector stops refreshing records after 30 days. No billing changes required.

Official references checked 2026-12-06:
- https://developers.buffer.com/guides/posts-and-scheduling.md
- https://developers.buffer.com/guides/hosting-media.md
- https://developers.buffer.com/guides/post-metrics.md
- https://support.buffer.com/articles/connecting-your-instagram-account-to-buffer-n9Ad6veXsu
