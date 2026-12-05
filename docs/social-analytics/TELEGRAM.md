# Telegram monitoring

Telegram appears beside Facebook and Instagram in the Social Publishing
Dashboard. New automation receipts for Daily Prices, Why Swap and Weekly Top
Gainers supply verified post names, SAST publication times and source links.
The one-time approved test is identified as manual/test. Earlier manually
published channel history is not inferred from these receipts.

The read-only collector retrieves the public embed for each verified
`https://t.me/coinoswap/<message-id>` post. It validates the embedded channel
and message ID before accepting its displayed view counter. No bot token,
Telegram user session, client-side script, send action or paid API is used.

Views are Telegram's approximate counters, including forwarded copies and
repeat views. Rounded counters such as 1.2K are stored as 1200 with the original
text preserved in the snapshot. This is not unique reach or a count of people.
Reactions, comments, interactions, link clicks and unique audience remain N/A
because this collector does not have a verified source for them.

If the public embed is blocked, changes format or lacks an identifiable
counter, no measurement is invented. The collection run is flagged; existing
snapshots are preserved and verified posts remain visible in the dashboard.

Snapshots are timestamped and immutable in
`docs/social-analytics/snapshots/telegram/<message-id>/`.
The shared analytics workflow refreshes them at 16:05, 19:05 and 20:05 SAST,
and after the configured Telegram publishing workflows complete. The CSV
report includes Telegram rows. The dashboard's Cloudflare access controls
and deployment build remain in place.
