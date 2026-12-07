# Direct X account analytics
App-only Bearer Token: COINOSWAP_X_BEARER_TOKEN. Existing COINOSWAP_X_DIRECT_METRICS_ENABLED=true enables account reads. No additional authentication needed. Official X API public post metrics only; no account writes.
- Recent verified posts: three distinct IDs per UTC day, same 30-minute check schedule.
- Public profile: once per UTC day; follower snapshots retain 180 observation days.
- Historical original posts: initial ten, then one page of five every seven days, backward from oldest imported post; excludes replies and reposts; no recursive pagination. Keep 200 sampled posts. History is separate from publishing receipts. No raw post text stored.
- Estimated 31 days: $0.465 post reads + $0.31 profile reads + $0.15 historical reads (10 + 4*5), total $0.925 under daily deduplication. No guaranteed bill; X $1 console cap and disabled auto-recharge are hard safeguards. Initial partial cycle can include prior collector's usage.
- Dashboard account metrics and follower growth; sample campaign and period cohort totals, public interaction rates and ranked posts. No claim of full-account historic impressions, audience demographics or website-link clicks. Historical counts are observations of lifetime totals, not daily impression time series. Profile and history states are public statistics, no token or raw response stored.
- Buffer remains publishing route and recent analytics fallback; existing publishing schedules unchanged.
