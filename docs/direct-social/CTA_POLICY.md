# CoinoSwap social CTA policy

Applies to Daily Prices, Why Swap and Weekly Top Gainers across Facebook,
Telegram, Instagram and X/Twitter templates. Use varied CTAs in a natural
CoinoSwap voice: compare providers, explore competitive offers, choose a swap
option, or swap without a CoinoSwap login/account. Avoid promising the best
rate in every case or claiming that every provider offers No-KYC.

The shared source is `social-publisher/cta.py`: twelve standard options and
six concise X options. Selection varies by the SAST date, platform and series.
Same-day retries preserve the selected text. Facebook, Telegram and Instagram
receive different CTA wording for the same date and series. Short X CTAs
reserve more space for the post's main content; the full post must still fit
the destination's character limit.

Configured Facebook and Telegram workflows use the shared selection. Instagram
and X templates can call the same helper; this change does not enable their
publishing routes or Metricool. Telegram has its own CTA even when its image
and body originate from a verified Facebook post.

New Why Swap and weekly source manifests record the exact CTA and caption
format version. Legacy manifests keep their original validation rules, so a
historical or already prepared source is not silently rewritten.

Examples:

- With CoinoSwap, compare multiple exchange providers, explore competitive offers and find the swap option that works for you.
- Compare multiple exchange offers. No account needed.
- No login. No account. Just swap.
- Your next swap starts with a comparison. Explore exchange offers on CoinoSwap.
- Your crypto. Your wallet. Your choice. Compare offers and swap with CoinoSwap.
- One place to compare. More ways to swap. Explore the available offers on CoinoSwap.

Preserve each platform's appropriate website link and the approved Telegram
social footer. Daily market analysis and the user's spaced bullet layout are
separate from the CTA rotation.
