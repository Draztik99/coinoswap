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

## Presentation and LinkedIn verification

The five-platform outbound table must retain explicit N/A labels even if the general dashboard preference hides unavailable metrics. Non-X link totals, campaign breakdowns and CTR must exclude X from both numerator and denominator. Show measured/eligible counts by campaign, and the latest actual measurement date on each native platform tile; label measurements older than 48 hours refresh overdue, rather than implying that a recent heartbeat refreshed the clicks. Views are not interchangeable with impressions for CTR.

On 12 December, the owner-authorized native LinkedIn company-post inspection and XLS export confirmed only generic Clicks, CTR and Offsite Views. See [the four verified post-panel links and export findings](https://github.com/Draztik99/coinoswap/issues/123#issuecomment-7657107823). Preserve existing LinkedIn impressions, reach and engagement collection. Do not import those fields as outbound link clicks or repeat the same authorization/export experiments without a newly documented distinct company-post URL-click metric. Historical snapshots remain unchanged.

All new public campaign destinations continue to use https://www.coinoswap.com/ with existing UTM values. No go.coinoswap.com, workers.dev, or other redirect destination for new posts. Preserve historically issued links and their distinct measurement records; a display label must not conceal an unrelated redirect destination.

## LinkedIn general post clicks (separate engagement metric)

Owner authorized collection and display of generic LinkedIn Clicks and native-style CTR as Platform Insights, not Outbound Traffic. Reviewed native company panels on 12 December are recorded in `linkedin-native-post-clicks.json` with publication date, campaign, verified Buffer share permalink and native activity ID, observation day, explicit clicks and matching impressions. The reviewed day/campaign matches are unique; share URNs and activity URNs are distinct identifiers and not assumed numerically interchangeable. See the native panel evidence above. The data file can be updated from a fresh authenticated company export or panel review only after matching the exact verified receipt and documenting provenance; do not infer data from generic engagement rate. Display measured/eligible coverage and source date; weighted CTR uses only paired same-observation impressions. Buffer's existing scheduled reader already accepts an explicit positive clicks field, and the dashboard can use a newer verified sample when it is actually supplied. Ambiguous Buffer zeros are still unavailable. Current stored responses omit clicks, so this is a manual native observation import, not a new automated native collection capability. The actual XLS was not available in this session; no additional rows are asserted. Keep all existing publication and outbound metrics unchanged.
