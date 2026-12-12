# Public campaign link and Why Swap caption standard

Owner instruction, 12 December 2026.

## Campaign links

- Use recognizable official CoinoSwap branding in public links. The target format is https://www.coinoswap.com/ with campaign-specific parameters. Never expose workers.dev URLs after verified branded tracking cutover.
- Preserve independent click counting, platform/campaign/date/asset attribution, UTM parameters, and historical receipts. Do not silently bypass the tracker by replacing tracked links with direct UTM URLs. X does not support arbitrary hyperlink display text in ordinary captions. Where supported, display the official domain as hyperlink text with the verified tracking URL as target.
- Daily Rates and Weekly Top Gainers resolve to the homepage with UTMs. Example: https://www.coinoswap.com/?utm_source=x&utm_medium=social&utm_campaign=weekly_gainers&utm_content=weekly_gainers_20261211
- Why Swap must preserve the asset-specific mapping from social-publisher/campaign_urls.py, including target asset and network, USDT/TRON source, sell=500, amount=500, direction=direct, and ticker/date UTM content. Example: https://www.coinoswap.com/?to=kas&toNetwork=kas&from=usdt&fromNetwork=trx&sell=500&amount=500&direction=direct&utm_source=x&utm_medium=social&utm_campaign=why_swap&utm_content=kas_20261211
- Preserve special network mappings including GRAM/TON and USDC and USDT/Ethereum. Never generate ChatGPT attribution.
- Verify actual redirect destination, independent tracking event and rendering across platforms and campaigns before changing production routing. Existing tracker remains unchanged until a safe branded route is verified.

## X Why Swap caption

1. Why swap Full Asset Name ($TICKER) on CoinoSwap?
2. Four approved feature lines with check marks.
3. Rotating approved CTA.
4. Current asset's mapped campaign link.
5. #CoinoSwap where length permits.
6. Verified previous Why Swap X post URL alone, without the words "Previous Why Swap:" or another heading above the current artwork. Omit this URL when no eligible previous post exists.

The attached artwork is always the current asset's approved artwork. Do not introduce a caption label that implies it belongs to an earlier post. Preserve the verified related-post URL and the existing weighted-length guard. Regression tests must verify the label is absent and the related URL remains the final caption element.
