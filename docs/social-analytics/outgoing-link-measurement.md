# Social platform link clicks

Owner decision recorded on 12 December 2026 in [issue #123](https://github.com/Draztik99/coinoswap/issues/123). This supersedes earlier proposals to switch to a shortener or branded tracking domain.

## What to measure

Use the existing CoinoSwap links. Count outbound link clicks that each social platform reports for verified published campaign posts. UTM parameters identify campaigns. They do not record a click. Website analytics, tracked redirects, link previews, views, reactions, generic clicks, profile visits and completed swaps are separate. Never add them to the platform count or infer missing values from them.

On the protected dashboard, open **Outbound traffic → Link clicks by platform**. Choose the period and **All channels** under **Period Insights**. The dashboard groups posts by publication date in SAST and uses the latest available cumulative measurement for each post. Report the fraction of posts measured. An explicit zero is a measurement. If the source cannot establish a count, display the coverage and reason. Never extrapolate from measured posts to the remainder.

## Accepted sources

| Channel | Accepted measurement | Limitation |
| --- | --- | --- |
| Facebook | Verified Meta lifetime link click breakdown on a post with one recognized CoinoSwap link | An empty breakdown only counts as zero with independent confirmation of zero total post clicks. |
| X | Owner-authorized URL clicks on verified campaign IDs | All-URL clicks can include the prior post link. Show the verified CoinoSwap subset separately, never as an additional count. A post outside the campaign list cannot contribute to the campaign total. |
| Instagram | An explicit post-level linkClicks count in the existing verified readback if supplied | Bio taps, profile actions and caption views do not qualify. |
| LinkedIn | An explicit post-level linkClicks count in the existing verified readback if supplied | Generic post clicks may include actions other than following a link. |
| Telegram | Require an explicit per-message outbound count from an authorized platform source | The current public counter supplies views and reactions only. |

Buffer may zero-fill unavailable fields. Keep ambiguous zero-filled fields unavailable. Never claim that the presence of a parser means the provider supplies the metric. Keep the remaining provider gaps in issue #123 open until real measurements are verified.

## Operational boundaries

Preserve publication formats, mapped URLs, historical measurements, existing credentials, spend limits and schedules. The private X collector selects up to five eligible IDs in one daily batch. Its data stays in the private store and authenticated dashboard, outside the public repository, heartbeat, logs and CSV. Do not trigger extra paid reads to populate the view. Retain previously issued redirect routes and report those observations separately.
