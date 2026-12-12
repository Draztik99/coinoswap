# Public campaign link and Why Swap caption standard

Owner instruction, 12 December 2026.

## Campaign links

- Use recognizable official CoinoSwap branding in public links. The target format is https://www.coinoswap.com/ with campaign-specific parameters. Never expose workers.dev URLs after verified branded tracking cutover.
- Preserve independent click counting, platform/campaign/date/asset attribution, UTM parameters, and historical receipts. Do not silently bypass the tracker by replacing tracked links with direct UTM URLs. X does not support arbitrary hyperlink display text in ordinary captions. Where supported, display the official domain as hyperlink text with the verified tracking URL as target.
- Daily Rates and Weekly Top Gainers resolve to the homepage with UTMs. Example: https://www.coinoswap.com/?utm_source=x&utm_medium=social&utm_campaign=weekly_gainers&utm_content=weekly_gainers_20261211
- Why Swap must preserve the asset-specific mapping from social-publisher/campaign_urls.py, including target asset and network, USDT/TRON source, sell=500, amount=500, direction=direct, and ticker/date UTM content. Example: https://www.coinoswap.com/?to=kas&toNetwork=kas&from=usdt&fromNetwork=trx&sell=500&amount=500&direction=direct&utm_source=x&utm_medium=social&utm_campaign=why_swap&utm_content=kas_20261211
- Preserve special network mappings including GRAM/TON and USDC and USDT/Ethereum. Never generate ChatGPT attribution.
- Verify actual redirect destination, independent tracking event and rendering across platforms and campaigns before changing production routing. Existing tracker remains unchanged until a safe branded route is verified.

## Public-facing hyperlink text (all campaigns and platforms)

- All non-Why Swap campaign website CTAs must display only `https://coinoswap.com` (or the equivalent native display `coinoswap.com`), while linking to the verified campaign tracking destination.
- Why Swap website CTAs must display `Swap for TICKER` (e.g. Swap for XLM, Swap for KAS, Swap for SOL), linked to the verified asset-specific tracked URL. Use the current asset ticker; preserve the approved mapping and the separate previous-post URL on X.
- Where native custom link text is supported (e.g. Telegram text_link entities or HTML anchors), implement actual clickable anchors and verify the stored/published destination. Do not publish literal Markdown or HTML to plain-text platforms.
- X standard posts and other plain-text-only captions cannot hide arbitrary URLs under custom anchor text. Use a plain CTA and a verified short CoinoSwap-branded tracking URL as the closest supported fallback; X controls the visible URL. Instagram captions may not offer clickable URLs; do not claim that a non-clickable caption CTA is a tracked link. Verify supported native link surfaces before using them.
- Never bypass independent tracking, substitute an unrelated destination, or publish a fake hyperlink to achieve the visual format. Do not claim the branded route is active until DNS, redirect, attribution and platform rendering are verified.

## X Why Swap caption

1. Why swap Full Asset Name ($TICKER) on CoinoSwap?
2. Short asset-specific technology or use-case introduction, rotated deterministically.
3. Four approved feature lines with check marks.
4. Rotating approved CTA, shortened if necessary on X.
5. Current asset's mapped campaign link.
6. #CoinoSwap where length permits.
7. Verified previous Why Swap X post URL alone, without the words "Previous Why Swap:" or another heading above the current artwork. Omit this URL when no eligible previous post exists.

The attached artwork is always the current asset's approved artwork. Do not introduce a caption label that implies it belongs to an earlier post. Preserve the verified related-post URL and the existing weighted-length guard. Regression tests must verify the label is absent and the related URL remains the final caption element.

## Weekly Top Gainers CTA rotation

Use one of the following five CTAs in order, one per weekly publication, consistently across platforms. Start 18 December 2026 and repeat every five calendar weeks; retain the approved tracking link immediately after the CTA. Do not modify the other series' CTA rotations.

1. Swap for any of this week's Top 5 Gainers.
2. Compare swap rates for this week's Top 5 Gainers.
3. Which of this week's Top 5 Gainers would you swap for?
4. Swap into this week's Top 5 Gainers.
5. Explore this week's Top 5 Gainers on CoinoSwap.

## Caption spacing (all social campaigns)

- Use exactly one empty line between distinct content sections: headline, asset intro (Why Swap), prices/ranking/features, market commentary, CTA, campaign link, hashtags and related X post URL where applicable.
- Keep individual price, ranking and feature rows adjacent with one newline; do not insert blank lines between each row. Market analysis may use separate paragraphs for readability.
- Preserve platform-specific footers and limits. Do not add literal HTML or Markdown to plain-text social captions. Do not alter the mapped or tracked destinations to change spacing.
- New Why Swap caption format 6 uses two concise technology/use-case introductions per queued asset, selected deterministically from the SAST date. Previous manifest formats retain their original wording. On X, shorten optional CTA and headline suffix before dropping any mandatory asset introduction, feature line or link.
- Weekly Top Gainers format 5 separates its CTA, link and hashtags across platforms. Preserve previous manifest format handling.

## Hashtag policy and future templates (owner instruction)

- All existing and future campaign templates must follow the clean section spacing rules above. Facebook, Instagram, Telegram and LinkedIn use four to five relevant hashtags from 13 December 2026 onward; fewer are allowed only when there are fewer valid ranked assets or no safe relevant tags. Use the featured asset ticker plus its relevant use case or technology tags. Never mix unrelated or competing asset hashtags (for example #XLM with #ETH). For multi-asset daily market coverage use general market hashtags rather than mixing asset tags. For single-asset market coverage use only that asset's tags.
- Weekly Top Gainers is the sole exception: use up to five hashtags for the actual ranked assets; no unrelated coins. All other future campaigns must use only one featured asset's tags or general topical tags. Require dated, platform-specific usage evidence for optional asset-specific topic tags. Recurring broad Daily Prices posts use the controlled broad-only exception below. The candidate list is not a popularity ranking. Use the featured ticker and three curated asset-specific project/technology tags; an optional fifth requires relevance and verified usage. Never add unrelated popular tags.
- X: use asset cashtags such as $XLM, $BTC and $KAS; at most one hashtag (typically #CoinoSwap), or none if needed for the character limit. The related Why Swap URL remains unlabeled.
- Preserve the social footer on Telegram and tracked destinations on all platforms. Do not use a new template without these constraints and equivalent regression tests.

## Evidence-based hashtag selection

For asset-specific posts, the existing selector ranks only asset-relevant candidates with dated public or native-platform post samples. Minimum three distinct non-spam relevant accounts, at least two relevant posts in the past seven days, and at least 80% relevant non-spam samples over 30 days. Normalize duplicate posts; require direct source URLs. Optional comparable own-post engagement is a tie-break, not causal attribution. No competitor tags or arbitrary trend padding.

Evidence snapshots: docs/hashtag-evidence/YYYY-MM-DD.json, schema 1, effective_from matching filename and observed_on strictly earlier. Immutable append-only snapshots; no backdating or rewriting historical selections. The selector rejects evidence older than 14 days. Each record uses platform, campaign (why-swap or daily-rates), asset (ticker or empty string for general market), tag, method (native_search_sample or public_post_sample), and posts containing url, account, published_on, relevant and spam. Optional performance samples include URL, source GitHub evidence URL, campaign, metric (views or reach), exposure, interactions, age_hours, published_on and group (with or without). Require at least three comparable posts per group at 20–28 hours. No inferred or fabricated observations.

Market search evidence: a daily independent no-post workflow collects CoinGecko `/search/trending` and Google's free Trending Now RSS feeds for US, GB, CA, AU, ZA, IN, NG, KE, DE, FR, BR and SG. CoinGecko snapshots remain under `docs/hashtag-market/`; Google Trends snapshots are append-only under `docs/hashtag-google-trends/`. Only prior-day market snapshots up to two days old are eligible. Google RSS items must match a tracked crypto asset or an explicit crypto technology/topic; unrelated queries are discarded. Google Trends contributes a search-only score using the RSS result's rank within each market and the number of markets reporting that topic. For asset-specific posts, search evidence can add at most five percentage points per source, and only to an already socially evidenced candidate. Neither source measures hashtag usage. For recurring broad Daily Prices only, allowlist-based search-interest suggestions can qualify as optional tags; they are not verified social popularity. Trend collection has no dependency on publishing and makes no publishing-time HTTP calls; partial or unavailable public feeds are nonblocking. No paid API or scheduled ChatGPT task is added.

Asset-specific scoring: 35% independent-account usage, 30% recent activity, 20% sample quality, 15% comparable owned-post engagement when available (renormalized if absent). Search interest from CoinGecko and Google Trends contributes up to 5% each after the social score is normalized; when owned-post performance is unavailable, the social components are renormalized before the two small search-interest weights are added. Weekly gainers use actual ranked tickers only, at most five. X retains 0–1 hashtag and cashtags. No unsourced trend claims.

### Where the social evidence comes from

The daily evidence workflow runs `social-publisher/hashtag_social_refresh.py` offline. It combines reviewed public or native post samples with already recorded CoinoSwap measurements. It never searches social networks, spends API credits or posts. For a dated review, use [the first LinkedIn sample](hashtag-reviews/2026-12-12.json) as the input format under `docs/hashtag-reviews/YYYY-MM-DD.json`. Record the actual observation date. Check the original post, hashtag, account, publication date, asset and relevance. Include irrelevant and spam results with their flags. Use direct canonical links without tracking parameters. Never import private text or credentials. A review is a limited sample, not a platform-wide popularity estimate. Fresh reviews require a permitted source or another review. Existing samples age out even if the daily job keeps running.

Each output is effective the following SAST day. Duplicate links count once. Owned posts cannot establish independent usage. The job matches published receipts to the same platform, campaign, post ID, public URL and publication time. It chooses the closest valid measurement to 24 hours in the 20–28-hour window. The engagement comparison uses likes per reach on Instagram, reactions per reach on LinkedIn, and reactions per view on Telegram and Facebook. Missing values stay unknown. The snapshot lists measured owned posts separately for audit. For broad-only learning, only verified broad three-asset Daily Prices captions on the same platform, with the fixed four-tag baseline alone or with exactly the optional tag under test, join the with/without comparison; focused posts and Why Swap do not contribute. Historical mixed-scope rows are not used for broad experiments. Three distinct posts in each group are still required. Weekly gainers and X have no dependency on these samples.

## Cross-platform final rendering

LinkedIn uses the same evidence-gated hashtag selector, with LinkedIn-specific post evidence only. Telegram uses native clickable text for mapped campaign URLs: `Swap for TICKER` for Why Swap and `https://coinoswap.com` for other campaigns; preserve the tracked target and the existing social footer. Plain-text platforms cannot conceal arbitrary URLs; existing tracker destinations remain in use pending the owner-deferred branded cutover. Instagram continues to identify its bio link and copyable campaign URL without promising a clickable caption URL. All five platforms preserve their independent publication paths, artwork, analytics and scheduling.

Why Swap format 7 adds a plain `Swap for TICKER:` label next to the actual mapped URL on Facebook and LinkedIn; X uses the same label within its length guard, and Instagram uses a plain asset CTA plus its existing bio/copy instruction. Historical caption formats remain supported. Telegram alone uses native hidden anchor targets. The branded URL change remains deferred.

## Recurring broad-market hashtag intelligence (effective 13 December 2026)

Owner-approved scope: recurring general Daily Prices on Facebook, Instagram, Telegram and LinkedIn only. Keep #CryptoMarket #Cryptocurrency #DigitalAssets #CryptoSwap as the fixed four-tag baseline, and at most one optional broad tag from #Crypto, #CryptoPrices or #MarketUpdate. No additional experimentation for one-off posts, Why Swap, single-asset Daily Prices, Weekly Top Gainers or X. Existing asset-specific evidence requirements and X cashtag/hashtag rules remain unchanged.

Each platform uses a deterministic four-day cycle: one baseline-only day, one rotating contextual trial day, and two evidence-ranked suggestion days. The trial rotates untested candidates while preserving the four contextual tags. When no supporting evidence exists on a suggestion day, use the baseline only. This avoids gratuitous tags and preserves a comparison group. One optional tag at a time; no arbitrary padding. A candidate with weaker measured association is withheld. The ranking weights owned comparable engagement association (35%), reviewed social usage (30%), Google search interest (20%) and CoinGecko market interest (15%); unknown sources provide no evidence. CoinGecko may suggest #Crypto when a verified trending asset is one of the three assets actually covered; explicit broad Google query matches may suggest relevant allowlisted tags. Coin-specific and unrelated trending categories cannot enter the broad pool. Prior-day snapshots, existing age limits and the no-network publishing path remain mandatory.

Each broad trial measures association, not causation. Require three comparable baseline and three comparable test posts with the same measured exposure and action metric, 20–28 hours after publication, within 30 days. No new social API calls, no new schedules, and no paid services. Log the candidate and evidence basis in the daily offline workflow. No third-party popularity claim is made from contextual trials or market/search interest. Social hashtag popularity discovery remains optional and limited to actual reviewed observations.

### Expanded Google Trending Now coverage
The RSS reader examines every returned query up to a 500-entry safety ceiling per market (previously 20). Store at most 50 unique matching queries per market; retain total entries, examined, matched, rejected, duplicates and truncation flags. A valid nonempty feed with zero crypto matches is distinct from an empty or inaccessible feed. Four parallel readers use the same 12 markets and one request per market per scheduled collection, with a two-megabyte response ceiling. Crypto-specific multilingual phrases and covered-asset price searches can suggest broad tags without including unrelated asset hashtags. Generic price, market and wallet terms alone do not qualify. Search rank uses the actual examined count; legacy snapshots retain their original 20-entry interpretation. No existing dated snapshots are overwritten. Collector changes trigger an initial bounded main-branch RSS sample (no publishing); the daily CoinGecko and social-evidence schedule is unchanged. This remains Trending Now, not targeted Explore search history or social popularity.

### Two-hour RSS collection and revised hashtag counts
From 13 December 2026, Facebook, Instagram, Telegram and LinkedIn target four to five genuinely relevant hashtags. The broad Daily Prices baseline is #CryptoMarket #Cryptocurrency #DigitalAssets #CryptoSwap; only the fifth slot is experimentally selected from #Crypto, #CryptoPrices and #MarketUpdate. For asset-specific Daily Prices and Why Swap, use the ticker and three curated relevant project/technology tags, plus an optional evidenced fifth; do not run broad trials on asset-specific or one-off posts. Weekly gainers retain actual ranked asset tags only; X remains 0–1 hashtag. No contextual tag is described as verified popularity. Only comparable posts with the exact new four-tag baseline (or baseline plus the single candidate) enter the updated learning comparisons. Preserve old captions and receipts.
Google RSS sampling now runs at 00:23, 02:23, ... 22:23 SAST, with an immutable per-slot observation under docs/hashtag-google-trends/intraday/YYYY-MM-DD/HH.json. The publisher combines the latest valid prior day's samples, deduplicating repeated tag/market observations by retaining the strongest observed rank; repeated polls do not increase market breadth or double-count a query. If no valid sample exists, use the previous day within the existing two-day freshness bound. Legacy dated evidence remains readable and unchanged. CoinGecko and owned/social evidence still run once daily at 06:23 SAST. Maximum 144 scheduled public RSS requests/day, no additional paid API calls or publishing schedule changes. Actual feed contents and useful crypto matches are not guaranteed. GitHub Actions runtime/storage usage increases with the additional polls.
